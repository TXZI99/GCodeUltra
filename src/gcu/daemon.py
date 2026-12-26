"""Shared local background daemon for desktop + CLI task sync and takeover.

Security model:
- Binds strictly to 127.0.0.1 on an ephemeral port.
- Connection info (port + 256-bit random token) is stored in HOME/daemon.bin
  encrypted with Windows DPAPI (via agent.encode/decode), so only the same
  Windows user account can read the token and authenticate requests.
- Enforces single active task per project and single active owner per task.
- Deduplicates repeated submissions by request_id.
"""
from .i18n import tr, reload_language

import json
import os
import secrets
import socket
import sqlite3
import subprocess as sp
import sys
import threading
import time
import uuid
from pathlib import Path

from . import agent, core, presence

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    request_id TEXT UNIQUE,
    project_key TEXT NOT NULL,
    root TEXT NOT NULL,
    command TEXT NOT NULL,
    owner_client TEXT NOT NULL,
    status TEXT NOT NULL,
    exit_code INTEGER,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_task_seq ON events(task_id, seq);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_key, updated_at DESC);
"""


def info_path() -> Path:
    return core.HOME / "daemon.bin"


def db_path() -> Path:
    return core.HOME / "tasks.db"


def read_info() -> dict | None:
    path = info_path()
    if not path.is_file():
        return None
    try:
        data = agent.decode(path.read_bytes())
        if (
            isinstance(data, dict)
            and data.get("host") == "127.0.0.1"
            and isinstance(data.get("port"), int)
            and isinstance(data.get("token"), str)
        ):
            return data
    except Exception:
        pass
    return None


def write_info(data: dict):
    core.HOME.mkdir(parents=True, exist_ok=True)
    path = info_path()
    tmp = path.with_suffix("." + uuid.uuid4().hex)
    tmp.write_bytes(agent.encode(data))
    os.replace(tmp, path)


def _worker_cmd(root: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name("gcu.exe")), "--worker", str(root)]
    return [
        sys.executable,
        "-u",
        "-X",
        "utf8",
        str(Path(__file__).resolve().parents[2] / "cli_entry.py"),
        "--worker",
        str(root),
    ]


class _LiveTask:
    def __init__(self, task_id: str, project_key: str, owner_client: str):
        self.task_id = task_id
        self.project_key = project_key
        self.owner_client = owner_client
        self.proc: sp.Popen | None = None
        self.pending_prompt_id: str | None = None
        self.pending_prompt_msg: str | None = None
        self.reply_event = threading.Event()
        self.reply_value: str | None = None
        self.cancelled = False


class DaemonServer:
    def __init__(self, worker_factory=None):
        self.token = secrets.token_hex(32)
        self.worker_factory = worker_factory or self._default_worker_factory
        self._lock = threading.RLock()
        self._live: dict[str, _LiveTask] = {}
        self._by_project: dict[str, str] = {}
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self.port: int = 0
        self._thread: threading.Thread | None = None

        core.HOME.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(db_path(), check_same_thread=False, timeout=5)
        with self._db:
            self._db.executescript(SCHEMA)
            self._db.execute("PRAGMA secure_delete=ON")
            # Upgrade legacy TEXT records in the same transaction as recovery.
            for table, column in (("tasks", "command"), ("events", "payload")):
                sql = (
                    f"SELECT rowid,{column} FROM {table} WHERE typeof({column})='text'"
                )
                for rid, raw in self._db.execute(sql):
                    data = json.loads(raw) if column == "payload" else raw
                    self._db.execute(
                        f"UPDATE {table} SET {column}=? WHERE rowid=?",
                        (agent.encode(data), rid),
                    )
            # Any previously running tasks from a dead daemon are marked interrupted.
            self._db.execute(
                "UPDATE tasks SET status='interrupted', updated_at=? WHERE status IN ('running', 'waiting_input')",
                (time.time(),),
            )

    @staticmethod
    def _default_worker_factory(root: Path, marker: str, command: str):
        env = dict(os.environ, PYTHONUTF8="1")
        if getattr(sys, "frozen", False):
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        proc = sp.Popen(
            _worker_cmd(root),
            cwd=root,
            env=env,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            creationflags=sp.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert proc.stdin is not None
        proc.stdin.write((json.dumps([marker, command]) + "\n").encode("utf8"))
        proc.stdin.flush()
        return proc

    def start(self, publish: bool = True):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(32)
        sock.settimeout(0.5)
        self._sock = sock
        self.port = sock.getsockname()[1]
        if publish:
            write_info(
                {
                    "host": "127.0.0.1",
                    "port": self.port,
                    "token": self.token,
                    "pid": os.getpid(),
                }
            )
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self.port

    def serve_forever(self):
        self.start(publish=True)
        try:
            while not self._stop.is_set():
                time.sleep(0.5)
        finally:
            self.stop()

    def stop(self):
        self._stop.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        with self._lock:
            for live in list(self._live.values()):
                live.cancelled = True
                live.reply_value = "H"
                live.reply_event.set()
                if live.proc and live.proc.poll() is None:
                    try:
                        live.proc.terminate()
                    except OSError:
                        pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        try:
            current = read_info()
            if current and current.get("token") == self.token:
                info_path().unlink(missing_ok=True)
        except OSError:
            pass
        try:
            self._db.close()
        except Exception:
            pass

    def _accept_loop(self):
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_conn, args=(conn,), daemon=True
            ).start()

    def _handle_conn(self, conn: socket.socket):
        reload_language()
        try:
            conn.settimeout(10)
            data = b""
            while b"\n" not in data and len(data) < 1048576:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            line = data.split(b"\n", 1)[0]
            if not line:
                return
            req = json.loads(line.decode("utf8"))
            if not isinstance(req, dict) or not secrets.compare_digest(
                str(req.get("token", "")), self.token
            ):
                resp = {"ok": False, "error": tr('Yetkisiz istek.')}
            else:
                resp = self._dispatch(req)
            conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf8"))
        except Exception as e:
            try:
                conn.sendall(
                    (
                        json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
                        + "\n"
                    ).encode("utf8")
                )
            except OSError:
                pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _emit(self, task_id: str, kind: str, payload: dict) -> int:
        ts = time.time()
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO events(task_id, kind, payload, ts) VALUES(?, ?, ?, ?)",
                (task_id, kind, agent.encode(payload), ts),
            )
            return int(cur.lastrowid)

    def _update_task(self, task_id: str, **fields):
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._db:
            self._db.execute(
                f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), task_id)
            )

    def _task_row(self, task_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT id, request_id, project_key, root, command, owner_client, status, exit_code, created_at, updated_at "
                "FROM tasks WHERE id=?",
                (task_id,),
            ).fetchone()
        if not row:
            return None
        info = {
            "id": row[0],
            "request_id": row[1],
            "project_key": row[2],
            "root": row[3],
            "command": agent.decode(row[4]),
            "owner_client": row[5],
            "status": row[6],
            "exit_code": row[7],
            "created_at": row[8],
            "updated_at": row[9],
        }
        live = self._live.get(task_id)
        if live and live.pending_prompt_id:
            info["pending_prompt"] = {
                "prompt_id": live.pending_prompt_id,
                "message": live.pending_prompt_msg,
            }
        return info

    def _dispatch(self, req: dict) -> dict:
        op = req.get("op")
        if op == "ping":
            return {"ok": True, "pid": os.getpid(), "port": self.port}
        if op == "shutdown":
            threading.Timer(0.05, self.stop).start()
            return {"ok": True}
        if op == "submit":
            return self._op_submit(req)
        if op == "active":
            return self._op_active(req)
        if op == "task":
            t = self._task_row(str(req.get("task_id", "")))
            return {"ok": True, "task": t}
        if op == "events":
            return self._op_events(req)
        if op == "takeover":
            return self._op_takeover(req)
        if op == "reply":
            return self._op_reply(req)
        if op == "cancel":
            return self._op_cancel(req)
        if op == "list_tasks":
            return self._op_list_tasks(req)
        return {"ok": False, "error": tr('Bilinmeyen işlem: {}', f'{op}')}

    def _op_submit(self, req: dict) -> dict:
        root = Path(req["root"]).resolve(strict=True)
        command = str(req["command"]).strip()
        if not command:
            return {"ok": False, "error": tr('Komut boş olamaz.')}
        client_id = str(req.get("client_id") or "anonymous")
        request_id = str(req.get("request_id") or uuid.uuid4().hex)
        project_key = core.identity(root)

        with self._lock:
            existing = self._db.execute(
                "SELECT id FROM tasks WHERE request_id=?", (request_id,)
            ).fetchone()
            if existing:
                return {
                    "ok": True,
                    "task": self._task_row(existing[0]),
                    "deduplicated": True,
                }
            active_id = self._by_project.get(project_key)
            if active_id and active_id in self._live:
                return {
                    "ok": False,
                    "error": tr('Bu projede zaten çalışan bir görev var. /attach veya /takeover kullanın.'),
                    "active_task": self._task_row(active_id),
                }
            task_id = "task-" + uuid.uuid4().hex[:12]
            now = time.time()
            with self._db:
                self._db.execute(
                    "INSERT INTO tasks(id, request_id, project_key, root, command, owner_client, status, exit_code, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, 'running', NULL, ?, ?)",
                    (
                        task_id,
                        request_id,
                        project_key,
                        str(root),
                        agent.encode(command),
                        client_id,
                        now,
                        now,
                    ),
                )
            live = _LiveTask(task_id, project_key, client_id)
            self._live[task_id] = live
            self._by_project[project_key] = task_id

        self._emit(task_id, "status", {"status": "running", "owner": client_id})
        threading.Thread(
            target=self._run_worker,
            args=(live, root, command),
            daemon=True,
        ).start()
        return {"ok": True, "task": self._task_row(task_id), "deduplicated": False}

    def _run_worker(self, live: _LiveTask, root: Path, command: str):
        marker = "GCU_INPUT_" + secrets.token_hex(16) + " "
        exit_code = 1
        try:
            proc = self.worker_factory(root, marker, command)
            live.proc = proc
            assert proc.stdout is not None
            while True:
                raw = proc.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf8", "replace").rstrip("\r\n")
                if line.startswith(marker):
                    try:
                        msg = str(json.loads(line[len(marker) :]))
                    except ValueError:
                        msg = line[len(marker) :]
                    prompt_id = uuid.uuid4().hex[:10]
                    with self._lock:
                        live.pending_prompt_id = prompt_id
                        live.pending_prompt_msg = msg
                        live.reply_value = None
                        live.reply_event.clear()
                    self._update_task(live.task_id, status="waiting_input")
                    self._emit(
                        live.task_id,
                        "prompt",
                        {
                            "prompt_id": prompt_id,
                            "message": msg,
                            "owner": live.owner_client,
                        },
                    )
                    live.reply_event.wait()
                    answer = live.reply_value if live.reply_value is not None else "H"
                    with self._lock:
                        live.pending_prompt_id = None
                        live.pending_prompt_msg = None
                    if not live.cancelled:
                        self._update_task(live.task_id, status="running")
                        self._emit(
                            live.task_id,
                            "status",
                            {"status": "running", "owner": live.owner_client},
                        )
                    if proc.stdin and proc.poll() is None:
                        try:
                            proc.stdin.write((answer + "\n").encode("utf8"))
                            proc.stdin.flush()
                        except OSError:
                            pass
                else:
                    self._emit(live.task_id, "output", {"text": line})
            exit_code = proc.wait()
        except Exception as e:
            self._emit(live.task_id, "output", {"text": tr('Hata: ') + str(e)})
            exit_code = 1
        finally:
            status = (
                "cancelled"
                if live.cancelled
                else ("completed" if exit_code == 0 else "failed")
            )
            with self._lock:
                self._live.pop(live.task_id, None)
                if self._by_project.get(live.project_key) == live.task_id:
                    self._by_project.pop(live.project_key, None)
            self._update_task(live.task_id, status=status, exit_code=exit_code)
            self._emit(
                live.task_id,
                "done",
                {"status": status, "exit_code": exit_code},
            )

    def _op_active(self, req: dict) -> dict:
        root = Path(req["root"]).resolve()
        project_key = core.identity(root)
        with self._lock:
            task_id = self._by_project.get(project_key)
            task = self._task_row(task_id) if task_id else None
        return {"ok": True, "task": task}

    def _op_events(self, req: dict) -> dict:
        task_id = str(req["task_id"])
        after_seq = int(req.get("after_seq", 0))
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, kind, payload, ts FROM events WHERE task_id=? AND seq>? ORDER BY seq ASC LIMIT 500",
                (task_id, after_seq),
            ).fetchall()
            task = self._task_row(task_id)
        events = [
            {
                "seq": r[0],
                "kind": r[1],
                "payload": agent.decode(r[2]),
                "ts": r[3],
            }
            for r in rows
        ]
        return {"ok": True, "task": task, "events": events}

    def _op_takeover(self, req: dict) -> dict:
        task_id = str(req["task_id"])
        client_id = str(req["client_id"])
        with self._lock:
            live = self._live.get(task_id)
            if not live:
                return {"ok": False, "error": tr('Görev artık çalışmıyor.')}
            previous = live.owner_client
            live.owner_client = client_id
            self._update_task(task_id, owner_client=client_id)
        self._emit(
            task_id,
            "owner",
            {"owner": client_id, "previous": previous},
        )
        return {"ok": True, "task": self._task_row(task_id)}

    def _op_reply(self, req: dict) -> dict:
        task_id = str(req["task_id"])
        client_id = str(req["client_id"])
        prompt_id = str(req["prompt_id"])
        answer = str(req.get("answer", ""))
        with self._lock:
            live = self._live.get(task_id)
            if not live:
                return {"ok": False, "error": tr('Görev artık çalışmıyor.')}
            if live.owner_client != client_id:
                return {
                    "ok": False,
                    "error": tr('Bu görevin kontrolü başka bir arayüzde. Önce devralın.'),
                }
            if live.pending_prompt_id != prompt_id:
                return {"ok": False, "error": tr('Bekleyen onay isteği değişti.')}
            live.reply_value = answer
            live.reply_event.set()
        return {"ok": True}

    def _op_cancel(self, req: dict) -> dict:
        task_id = str(req["task_id"])
        client_id = str(req["client_id"])
        with self._lock:
            live = self._live.get(task_id)
            if not live:
                return {"ok": False, "error": tr('Görev artık çalışmıyor.')}
            if live.owner_client != client_id:
                return {
                    "ok": False,
                    "error": tr('Yalnız görevi yöneten arayüz iptal edebilir.'),
                }
            live.cancelled = True
            live.reply_value = "H"
            live.reply_event.set()
            if live.proc and live.proc.poll() is None:
                try:
                    live.proc.terminate()
                except OSError:
                    pass
        return {"ok": True}

    def _op_list_tasks(self, req: dict) -> dict:
        root = Path(req["root"]).resolve()
        project_key = core.identity(root)
        limit = max(1, min(50, int(req.get("limit", 10))))
        with self._lock:
            rows = self._db.execute(
                "SELECT id, command, owner_client, status, exit_code, created_at, updated_at "
                "FROM tasks WHERE project_key=? ORDER BY updated_at DESC LIMIT ?",
                (project_key, limit),
            ).fetchall()
        return {
            "ok": True,
            "tasks": [
                {
                    "id": r[0],
                    "command": agent.decode(r[1]),
                    "owner_client": r[2],
                    "status": r[3],
                    "exit_code": r[4],
                    "created_at": r[5],
                    "updated_at": r[6],
                }
                for r in rows
            ],
        }


class DaemonClient:
    def __init__(self, host: str, port: int, token: str):
        self.host = host
        self.port = port
        self.token = token

    def call(self, op: str, timeout: float = 5.0, **params) -> dict:
        payload = {"op": op, "token": self.token, **params}
        with socket.create_connection((self.host, self.port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf8"))
            data = b""
            while b"\n" not in data:
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
        if not data:
            raise RuntimeError(tr('Arka plan servisi yanıt vermedi.'))
        return json.loads(data.split(b"\n", 1)[0].decode("utf8"))

    def ping(self) -> bool:
        try:
            return bool(self.call("ping", timeout=1.5).get("ok"))
        except Exception:
            return False

    def submit(
        self, root: Path, command: str, client_id: str, request_id: str | None = None
    ) -> dict:
        return self.call(
            "submit",
            root=str(Path(root).resolve()),
            command=command,
            client_id=client_id,
            request_id=request_id or uuid.uuid4().hex,
        )

    def active(self, root: Path) -> dict | None:
        resp = self.call("active", root=str(Path(root).resolve()))
        return resp.get("task") if resp.get("ok") else None

    def events(self, task_id: str, after_seq: int = 0) -> dict:
        return self.call("events", task_id=task_id, after_seq=after_seq)

    def takeover(self, task_id: str, client_id: str) -> dict:
        return self.call("takeover", task_id=task_id, client_id=client_id)

    def reply(self, task_id: str, client_id: str, prompt_id: str, answer: str) -> dict:
        return self.call(
            "reply",
            task_id=task_id,
            client_id=client_id,
            prompt_id=prompt_id,
            answer=answer,
        )

    def cancel(self, task_id: str, client_id: str) -> dict:
        return self.call("cancel", task_id=task_id, client_id=client_id)

    def list_tasks(self, root: Path, limit: int = 10) -> list[dict]:
        resp = self.call("list_tasks", root=str(Path(root).resolve()), limit=limit)
        return resp.get("tasks", []) if resp.get("ok") else []


def connect_if_running() -> DaemonClient | None:
    info = read_info()
    if not info:
        return None
    pid = info.get("pid")
    if isinstance(pid, int) and not presence.pid_alive(pid):
        return None
    client = DaemonClient(info["host"], info["port"], info["token"])
    return client if client.ping() else None


def ensure_daemon(timeout: float = 5.0) -> DaemonClient:
    client = connect_if_running()
    if client:
        return client
    core.HOME.mkdir(parents=True, exist_ok=True)
    if getattr(sys, "frozen", False):
        cmd = [str(Path(sys.executable).with_name("gcu.exe")), "--daemon"]
    else:
        cmd = [
            sys.executable,
            "-u",
            "-X",
            "utf8",
            str(Path(__file__).resolve().parents[2] / "cli_entry.py"),
            "--daemon",
        ]
    env = dict(os.environ, PYTHONUTF8="1")
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    sp.Popen(
        cmd,
        cwd=core.HOME,
        env=env,
        stdin=sp.DEVNULL,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        creationflags=sp.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        client = connect_if_running()
        if client:
            return client
        time.sleep(0.1)
    raise RuntimeError(tr('Ortak arka plan servisi başlatılamadı.'))
