import io
import json
import sys
import tempfile
import unittest
import sqlite3
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu import agent, cache, core, daemon, fleet, guard, service, storage


class IntegrationFixes(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        folder = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        self.root = folder / "project"
        self.root.mkdir()
        ctx.enter_context(patch.object(core, "HOME", folder))
        ctx.enter_context(patch.object(agent, "ROOT", self.root))
        ctx.enter_context(
            patch("urllib.request.urlopen", side_effect=AssertionError("offline"))
        )
        ctx.enter_context(redirect_stdout(io.StringIO()))

    def test_manual_team_real_content_and_denial(self):
        f = self.root / "test_main.py"
        f.write_text("value=1\n")
        ui = service.Interface()
        ui.get_input = Mock(return_value="h")

        def respond(model, msgs, tools):
            data = json.loads(msgs[1]["content"])
            self.assertEqual(data["contents"][f.name], "value=1\n")
            edits = (
                [{"path": f.name, "content": "value=2\n"}]
                if "Geliştirme" in msgs[0]["content"]
                else []
            )
            return {"content": json.dumps(dict(edits=edits))}

        with (
            patch.object(agent, "request_turn", side_effect=respond),
            patch.object(agent, "model", return_value="mock"),
        ):
            service.execute(self.root, "/manual", ui)
            service.execute(self.root, "/team test", ui)
            ui.get_input.assert_called_once()
            self.assertEqual(f.read_text(), "value=1\n")
            ui.get_input.return_value = "e"
            service.execute(self.root, "/team test", ui)
            self.assertEqual(f.read_text(), "value=2\n")
            service.execute(self.root, "/undo", ui)
            self.assertEqual(f.read_text(), "value=1\n")

    def test_migrate_command_and_event(self):
        db = sqlite3.connect(daemon.db_path())
        db.executescript(daemon.SCHEMA)
        db.execute(
            "INSERT INTO tasks VALUES('a','b','c','d','sample-secret','x','done',0,0,0)"
        )
        db.execute(
            "INSERT INTO events VALUES(1,'a','output',?,0)",
            (json.dumps(dict(text="sample-secret")),),
        )
        db.commit()
        db.close()
        srv = daemon.DaemonServer()
        try:
            self.assertEqual(srv._task_row("a")["command"], "sample-secret")
            srv._emit("a", "output", dict(text="sample-secret"))
            vals = srv._db.execute(
                "SELECT payload FROM events UNION ALL SELECT command FROM tasks"
            ).fetchall()
            self.assertEqual(len(vals), 3)
            for (blob,) in vals:
                self.assertIsInstance(blob, bytes)
                self.assertNotIn(b"sample-secret", blob)
        finally:
            srv.stop()

    def test_pulse_preserves_metadata(self):
        api = Mock()
        api.call.return_value = {}
        vm = dict(
            id="1",
            metadata=dict(
                fingerprint="abc",
                items=[
                    dict(key="startup-script", value="script"),
                    dict(key="gcu-pulse", value="previous"),
                ],
            ),
        )
        with patch.object(guard, "validate_vm") as verify:
            guard.publish_pulse(api, dict(name="vm"), vm, 500, 14)
            verify.assert_called_once()
        self.assertEqual(
            api.call.call_args.args[2],
            dict(
                fingerprint="abc",
                items=[
                    dict(key="startup-script", value="script"),
                    dict(key="gcu-pulse", value="500:14"),
                ],
            ),
        )
        script = guard.watchdog_script("#!/bin/bash\necho start", 14)
        self.assertIn("exit 1\necho start", script)
        self.assertNotIn("G4LOG READY", script)

    def test_disk_boot_cache(self):
        for model in ("maya", "q2-q4_k_m"):
            d = dict(model=model, gpu="g96", cache=dict(mode="pd"))
            script = cache.bootstrap(d, fleet.recipe(d)[1])
            self.assertIn("google-gcu-models", script)
            if model != "maya":
                self.assertIn("if ! echo", script)

    def test_gcs_get_and_put(self):
        d = dict(model="q2-q4_k_m", gpu="g96", cache=dict(mode="gcs", uid="a" * 32))
        for present in (True, False):
            with (
                patch.object(
                    cache,
                    "object_info",
                    return_value={"generation": 1} if present else None,
                ),
                patch.object(cache, "signed", return_value="URL") as signer,
            ):
                script = cache.bootstrap(d, fleet.recipe(d)[1])
                signer.assert_called_once_with(d["cache"], "GET" if present else "PUT")
                if not present:
                    self.assertLess(
                        script.rindex("sha256sum"), script.index("-T models/model.gguf")
                    )
                else:
                    self.assertNotIn("huggingface.co/", script)

    def test_disk_in_use_blocks_deletion(self):
        api = Mock()
        api.call.return_value = {"users": ["vm"]}
        with self.assertRaises(RuntimeError):
            cache.check_disk(
                api, dict(resource_name="gcu-cache-" + "a" * 16, uid="a" * 32)
            )
        self.assertEqual(api.call.call_count, 1)
