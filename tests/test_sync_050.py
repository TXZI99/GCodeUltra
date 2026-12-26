import io
import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cli_entry
from gcu import core, daemon


class _FakePipe:
    def __init__(self):
        self._q: queue.Queue[bytes | None] = queue.Queue()
        self._closed = False

    def push(self, line: str):
        self._q.put((line + "\n").encode("utf8"))

    def close_eof(self):
        self._closed = True
        self._q.put(None)

    def readline(self) -> bytes:
        item = self._q.get()
        return b"" if item is None else item


class _FakeStdin:
    def __init__(self):
        self.received: queue.Queue[str] = queue.Queue()

    def write(self, data: bytes):
        self.received.put(data.decode("utf8").rstrip("\r\n"))

    def flush(self):
        pass


class _FakeProc:
    def __init__(self, script_fn):
        self.stdout = _FakePipe()
        self.stdin = _FakeStdin()
        self._rc = None
        self._done = threading.Event()
        self._terminated = False

        def runner():
            try:
                rc = script_fn(self.stdout, self.stdin, self)
                self._rc = 0 if rc is None else int(rc)
            except Exception as e:
                self.stdout.push("Hata: " + str(e))
                self._rc = 1
            finally:
                self.stdout.close_eof()
                self._done.set()

        threading.Thread(target=runner, daemon=True).start()

    def poll(self):
        return self._rc

    def wait(self):
        self._done.wait()
        return self._rc

    def terminate(self):
        self._terminated = True
        self._rc = 130
        self.stdout.close_eof()
        self._done.set()


class Sync050Tests(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.proj_a = self.tmp / "ProjeA"
        self.proj_b = self.tmp / "ProjeB"
        self.proj_a.mkdir()
        self.proj_b.mkdir()
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.tmp)))
        stack.enter_context(patch.object(core, "HOME", self.tmp))
        self.server = None

    def tearDown(self):
        if self.server:
            self.server.stop()

    def start_server(self, worker_factory):
        self.server = daemon.DaemonServer(worker_factory=worker_factory)
        port = self.server.start(publish=True)
        return daemon.DaemonClient("127.0.0.1", port, self.server.token)

    def wait_until(self, pred, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            val = pred()
            if val:
                return val
            time.sleep(0.03)
        raise TimeoutError("Condition timed out")

    def test_auth_token_and_dpapi_info_file(self):
        client = self.start_server(
            lambda root, marker, cmd: _FakeProc(lambda out, inp, p: out.push("ok"))
        )
        self.assertTrue(client.ping())
        # daemon.bin must NOT contain the plaintext token
        raw = daemon.info_path().read_bytes()
        self.assertNotIn(self.server.token.encode("utf8"), raw)
        # Wrong token is rejected
        bad = daemon.DaemonClient("127.0.0.1", self.server.port, "wrong-token")
        self.assertFalse(bad.ping())
        self.assertFalse(bad.call("active", root=str(self.proj_a))["ok"])

    def test_idempotency_and_single_task_per_project(self):
        started = []
        gate = threading.Event()

        def factory(root, marker, cmd):
            started.append((root, cmd))

            def script(out, inp, p):
                out.push("running:" + cmd)
                gate.wait(timeout=3)
                out.push("done:" + cmd)
                return 0

            return _FakeProc(script)

        client = self.start_server(factory)
        r1 = client.submit(self.proj_a, "/agent gorev1", "desktop-1", request_id="req-1")
        self.assertTrue(r1["ok"])
        self.assertFalse(r1["deduplicated"])

        # Same request_id is deduplicated and does not spawn a second worker
        r2 = client.submit(self.proj_a, "/agent gorev1", "desktop-1", request_id="req-1")
        self.assertTrue(r2["ok"])
        self.assertTrue(r2["deduplicated"])
        self.assertEqual(r2["task"]["id"], r1["task"]["id"])
        self.assertEqual(len(started), 1)

        # Different request on same project is blocked while first is running
        r3 = client.submit(self.proj_a, "/agent gorev2", "cli-1", request_id="req-2")
        self.assertFalse(r3["ok"])
        self.assertEqual(r3["active_task"]["id"], r1["task"]["id"])

        # Different project B runs independently
        r_other = client.submit(self.proj_b, "/scan", "cli-1", request_id="req-b")
        self.assertTrue(r_other["ok"])
        self.assertEqual(len(started), 2)

        gate.set()
        self.wait_until(lambda: client.active(self.proj_a) is None)
        self.wait_until(lambda: client.active(self.proj_b) is None)

    def test_live_takeover_and_prompt_handoff_between_desktop_and_cli(self):
        def factory(root, marker, cmd):
            def script(out, inp, p):
                out.push("Adım 1 başladı")
                out.push(marker + json.dumps("Dosyayı güncelle? [e/H]"))
                ans = inp.received.get(timeout=4)
                out.push("Kullanıcı yanıtı: " + ans)
                return 0

            return _FakeProc(script)

        client = self.start_server(factory)
        sub = client.submit(self.proj_a, "/agent refactor", "desktop-1")
        task_id = sub["task"]["id"]

        # Wait until task pauses at confirmation prompt
        active = self.wait_until(
            lambda: (t := client.active(self.proj_a)) and t.get("pending_prompt") and t
        )
        prompt_id = active["pending_prompt"]["prompt_id"]
        self.assertEqual(active["owner_client"], "desktop-1")

        # CLI cannot answer before taking over
        denied = client.reply(task_id, "cli-1", prompt_id, "e")
        self.assertFalse(denied["ok"])

        # CLI takes over control
        took = client.takeover(task_id, "cli-1")
        self.assertTrue(took["ok"])
        self.assertEqual(took["task"]["owner_client"], "cli-1")

        # Old owner (desktop-1) can no longer answer
        denied_old = client.reply(task_id, "desktop-1", prompt_id, "H")
        self.assertFalse(denied_old["ok"])

        # CLI answers the pending prompt via stream_task!
        ui = Mock()
        ui.get_input.return_value = "e"
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_entry.stream_task(client, task_id, "cli-1", ui, control=True)

        self.assertEqual(rc, 0)
        ui.get_input.assert_called_once_with("Dosyayı güncelle? [e/H]")
        output = buf.getvalue()
        self.assertIn("Adım 1 başladı", output)
        self.assertIn("Kullanıcı yanıtı: e", output)

        # Verify ordered event log and task history
        ev_resp = client.events(task_id, after_seq=0)
        seqs = [e["seq"] for e in ev_resp["events"]]
        self.assertEqual(seqs, sorted(seqs))
        kinds = [e["kind"] for e in ev_resp["events"]]
        self.assertIn("owner", kinds)
        self.assertEqual(kinds[-1], "done")

        tasks = client.list_tasks(self.proj_a)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["status"], "completed")
        self.assertEqual(tasks[0]["owner_client"], "cli-1")

    def test_previous_owner_switches_to_readonly_observer_on_takeover(self):
        proceed = threading.Event()

        def factory(root, marker, cmd):
            def script(out, inp, p):
                out.push("başladı")
                proceed.wait(timeout=4)
                out.push("bitti")
                return 0

            return _FakeProc(script)

        client = self.start_server(factory)
        task_id = client.submit(self.proj_a, "/agent test", "cli-1")["task"]["id"]

        def do_takeover():
            time.sleep(0.15)
            client.takeover(task_id, "desktop-1")
            time.sleep(0.15)
            proceed.set()

        threading.Thread(target=do_takeover, daemon=True).start()
        ui = Mock()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_entry.stream_task(client, task_id, "cli-1", ui, control=True)

        self.assertEqual(rc, 0)
        text = buf.getvalue()
        self.assertIn("devralındı", text)
        self.assertIn("bitti", text)


if __name__ == "__main__":
    unittest.main()
