"""User safety settings and active UI client presence tracking."""
from .i18n import tr

import ctypes
import json
import os
import tempfile
import time
import uuid
from pathlib import Path

from . import core

DEFAULT_OFFLINE_MINUTES = 15
MIN_OFFLINE_MINUTES = 1
MAX_OFFLINE_MINUTES = 1440
DEFAULT_POLICY = "wait"
VALID_POLICIES = ("wait", "immediate", "estimate")
CLIENT_TTL_SECONDS = 90


def settings_path():
    return core.HOME / "settings.json"


def clients_dir():
    return core.HOME / "clients"


def _atomic_write(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, dir=path.parent, encoding="utf8"
    ) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, path)


def validate_offline_minutes(value) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        raise ValueError(tr('Bağlantı kesintisi süresi 1–1440 dakika arası tam sayı olmalı.')) from None
    if not MIN_OFFLINE_MINUTES <= minutes <= MAX_OFFLINE_MINUTES:
        raise ValueError(tr('Bağlantı kesintisi süresi 1–1440 dakika arası olmalı.'))
    return minutes


def validate_policy(value) -> str:
    if value not in VALID_POLICIES:
        raise ValueError(tr('Geçersiz kredi doğrulama politikası (wait|immediate|estimate).'))
    return value


def load_settings() -> dict:
    data = {
        "offline_minutes": DEFAULT_OFFLINE_MINUTES,
        "policy": DEFAULT_POLICY,
    }
    path = settings_path()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf8"))
            if isinstance(raw, dict):
                if "offline_minutes" in raw:
                    data["offline_minutes"] = validate_offline_minutes(raw["offline_minutes"])
                if "policy" in raw:
                    data["policy"] = validate_policy(raw["policy"])
        except (OSError, ValueError, TypeError):
            pass
    return data


def save_settings(**updates) -> dict:
    current = load_settings()
    if "offline_minutes" in updates and updates["offline_minutes"] is not None:
        current["offline_minutes"] = validate_offline_minutes(updates["offline_minutes"])
    if "policy" in updates and updates["policy"] is not None:
        current["policy"] = validate_policy(updates["policy"])
    _atomic_write(settings_path(), current)
    return current


def pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            return err == 5  # ACCESS_DENIED implies process exists
        try:
            code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def register_client(kind: str, client_id: str | None = None, now: float | None = None) -> str:
    cid = client_id or f"{kind}-{uuid.uuid4().hex[:12]}"
    ts = int(time.time() if now is None else now)
    path = clients_dir() / f"{cid}.json"
    _atomic_write(
        path,
        {
            "id": cid,
            "kind": kind,
            "pid": os.getpid(),
            "started": ts,
            "seen": ts,
        },
    )
    return cid


def touch_client(client_id: str, kind: str = "desktop", now: float | None = None):
    if not client_id:
        return
    path = clients_dir() / f"{client_id}.json"
    ts = int(time.time() if now is None else now)
    started = ts
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf8"))
            started = int(existing.get("started", ts))
            kind = existing.get("kind", kind)
        except (OSError, ValueError, TypeError):
            pass
    _atomic_write(
        path,
        {
            "id": client_id,
            "kind": kind,
            "pid": os.getpid(),
            "started": started,
            "seen": ts,
        },
    )


def unregister_client(client_id: str | None):
    if not client_id:
        return
    try:
        (clients_dir() / f"{client_id}.json").unlink(missing_ok=True)
    except OSError:
        pass


def active_clients(exclude_id: str | None = None, now: float | None = None) -> list[dict]:
    folder = clients_dir()
    if not folder.is_dir():
        return []
    ts = int(time.time() if now is None else now)
    live = []
    for path in folder.glob("*.json"):
        try:
            info = json.loads(path.read_text(encoding="utf8"))
            cid = info.get("id", path.stem)
            pid = int(info.get("pid", 0))
            seen = int(info.get("seen", 0))
        except (OSError, ValueError, TypeError):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        if ts - seen > CLIENT_TTL_SECONDS or not pid_alive(pid):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        if exclude_id and cid == exclude_id:
            continue
        live.append(info)
    return live


def is_last_client(client_id: str | None = None, now: float | None = None) -> bool:
    return len(active_clients(exclude_id=client_id, now=now)) == 0
