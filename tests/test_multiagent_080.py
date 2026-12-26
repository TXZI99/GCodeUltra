import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gcu import agent, core, multiagent, service


class MultiAgent080Tests(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "OyunProjesi"
        self.root.mkdir()
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.tmp)))
        stack.enter_context(patch.object(core, "HOME", self.tmp))
        stack.enter_context(patch.object(agent, "ROOT", self.root))

    def test_three_way_merge_auto_and_conflict(self):
        base = "line1\nline2\nline3\nline4\nline5\n"
        ours = "USER1\nline2\nline3\nline4\nline5\n"
        theirs = "line1\nline2\nline3\nline4\nAGENT5\n"
        merged, conflicts = multiagent.merge_three_way(base, ours, theirs)
        self.assertEqual(conflicts, [])
        self.assertEqual(merged, "USER1\nline2\nline3\nline4\nAGENT5\n")

        # Same line edited differently -> conflict preserves both versions
        theirs_conflict = "AGENT1\nline2\nline3\nline4\nline5\n"
        merged_c, conflicts_c = multiagent.merge_three_way(base, ours, theirs_conflict)
        self.assertEqual(len(conflicts_c), 1)
        self.assertIn("<<<<<<< Kullanıcı", merged_c)
        self.assertIn("USER1", merged_c)
        self.assertIn("AGENT1", merged_c)
        self.assertIn(">>>>>>> Ajan", merged_c)

    def test_conflict_asks_user_even_in_handsfree_mode(self):
        f = self.root / "inv.py"
        base = "hp = 100\nmp = 50\n"
        f.write_text("hp = 120\nmp = 50\n", encoding="utf-8")  # user edited hp
        ui = Mock()
        ui.handsfree = True
        ui.get_input.return_value = "3"  # preserve both marked
        with redirect_stdout(io.StringIO()):
            res = multiagent.resolve_and_apply_merge(
                self.root, "inv.py", base, "hp = 200\nmp = 50\n", ui
            )
        ui.get_input.assert_called_once()
        self.assertEqual(res["status"], "marked_both")
        text = f.read_text(encoding="utf-8")
        self.assertIn("hp = 120", text)
        self.assertIn("hp = 200", text)

    def test_parallel_agents_same_file_user_conflict_and_single_gpu_queue(self):
        # Non-Git project with a secret file that must NOT leak into agent workspaces
        (self.root / ".env").write_text("SECRET=do_not_copy", encoding="utf-8")
        target = self.root / "app.py"
        target.write_text("a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n", encoding="utf-8")

        ui = Mock()
        ui.handsfree = True
        ui.get_input.return_value = "1"  # keep user's edit on conflicting line

        gpu_q = multiagent.GPUQueue(max_concurrent=1)
        seen_secrets = []
        progress_log = []
        coord = multiagent.MultiAgentCoordinator(
            self.root,
            ui,
            gpu_queue=gpu_q,
            max_workers=4,
            progress_cb=lambda sid, st, line: progress_log.append((sid, st)),
        )
        subtasks = [
            multiagent.Subtask("a1", "Arayüz", "Üst satır", "edit line 1"),
            multiagent.Subtask("a2", "Mantık", "Alt satır", "edit line 5"),
            multiagent.Subtask("a3", "Test", "Hata testi", "fail test"),
            multiagent.Subtask("a4", "İnceleme", "Salt okunur", "review", readonly=True),
        ]

        def worker(st, ws, q):
            if (ws.workdir / ".env").exists():
                seen_secrets.append(st.id)

            def fake_llm():
                time.sleep(0.03)
                return st.id

            q.run(fake_llm)
            if st.id == "a1":
                # Simulate user editing line 1 while agent 1 also edits line 1!
                target.write_text("a = 999\nb = 2\nc = 3\nd = 4\ne = 5\n", encoding="utf-8")
                (ws.workdir / "app.py").write_text(
                    "a = 10\nb = 2\nc = 3\nd = 4\ne = 5\n", encoding="utf-8"
                )
                return "a1 updated line 1"
            if st.id == "a2":
                (ws.workdir / "app.py").write_text(
                    "a = 1\nb = 2\nc = 3\nd = 4\ne = 50\n", encoding="utf-8"
                )
                return "a2 updated line 5"
            if st.id == "a3":
                raise RuntimeError("Simüle test hatası")
            return "İnceleme temiz"

        with redirect_stdout(io.StringIO()):
            out = coord.run_subtasks(subtasks, worker)

        self.assertEqual(seen_secrets, [])
        self.assertEqual(out["gpu_queue"]["max_seen_concurrent"], 1)
        self.assertEqual(out["gpu_queue"]["completed"], 4)
        # User's edit on line 1 preserved via conflict prompt, Agent 2's edit on line 5 merged cleanly!
        final_text = target.read_text(encoding="utf-8")
        self.assertIn("a = 999", final_text)
        self.assertIn("e = 50", final_text)
        ui.get_input.assert_called_once()
        statuses = {r.subtask.id: r.status for r in out["results"]}
        self.assertEqual(statuses, {"a1": "done", "a2": "done", "a3": "failed", "a4": "done"})
        self.assertTrue(any(st == "tamamlandı" for _, st in progress_log))

    def test_cli_team_command(self):
        (self.root / "hello.py").write_text("x = 1\n", encoding="utf-8")
        ui = service.Interface()
        def fake_turn(model, msgs, tools):
            sys_msg = msgs[0]["content"]
            if "'Geliştirme'" in sys_msg:
                return {"content": json.dumps({"summary": "Kod eklendi", "edits": [{"path": "hello.py", "content": "x = 2\n"}]})}
            if "'Test'" in sys_msg:
                return {"content": json.dumps({"summary": "Test eklendi", "edits": [{"path": "test_hello.py", "content": "assert True\n"}]})}
            return {"content": "Kod inceleme tamamlandı."}

        buf = io.StringIO()
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "request_turn", side_effect=fake_turn),
            redirect_stdout(buf),
        ):
            service.execute(self.root, "/team Envanter geliştir", ui)
        self.assertIn("Çok ajanlı görev raporu", buf.getvalue())
        self.assertEqual((self.root / "hello.py").read_text(encoding="utf-8"), "x = 2\n")
        self.assertEqual((self.root / "test_hello.py").read_text(encoding="utf-8"), "assert True\n")


if __name__ == "__main__":
    unittest.main()
