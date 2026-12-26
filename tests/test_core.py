import sys, tempfile, unittest, os, json, io
from contextlib import redirect_stdout
from pathlib import Path
from decimal import Decimal as D
from unittest.mock import patch
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu import core, agent, service, models


class Checks(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name).resolve()
        self.root = self.dir / "Türkçe kod"
        self.root.mkdir()
        for p in (
            patch.dict(os.environ, LOCALAPPDATA=str(self.dir)),
            patch.object(core, "HOME", self.dir / "GCodeUltra"),
            patch.object(agent, "ROOT", self.root),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.ui = service.Interface()
        self.ui.get_input = lambda msg: "EVET" if "EVET" in msg else "e"

    def command(self, line):
        target = io.StringIO()
        with redirect_stdout(target):
            service.execute(self.root, line, self.ui)
        return target.getvalue()

    def test_per_project(self):
        self.command("/handsfree")
        store = core.Store(self.root)
        other = core.Store(self.dir)
        self.assertEqual(store.mode(), "Handsfree")
        self.assertEqual(other.mode(), "Auto")
        with store.exclusive(), self.assertRaises(RuntimeError):
            self.command("/manual")
        store.close()
        other.close()
        self.command("/auto")

    def test_exclusions(self):
        for name in (".env", "password.txt", "id_rsa", "secret.pem", "ok.py"):
            (self.root / name).write_text("example")
        self.assertIn("1 dosya", self.command("/scan"))
        for bad in ("../ok", "C:/Windows/test", ".env", "secrets/x", "a/.git/config"):
            with self.assertRaises(ValueError):
                agent.safe(bad)

    def test_credit(self):
        good = core.Credit("a", "p", "TRY", D("450"), 900, 19000, True, True)
        check = lambda c: core.protected_minutes(
            c, "a", "p", "TRY", D(50), D(100), 1000
        )
        self.assertEqual(check(good), 240)
        self.assertEqual(check(None), 0)
        for kw in [
            dict(account="b"),
            dict(project="q"),
            dict(currency="USD"),
            dict(verified=False),
            dict(eligible=False),
            dict(balance=D("NaN")),
            dict(balance=D("50")),
            dict(expires=899),
            dict(checked_at=-3000),
        ]:
            self.assertEqual(check(replace(good, **kw)), 0)
        self.assertEqual(check(replace(good, expires=1061)), 1)
        with self.assertRaises(RuntimeError):
            self.command("start")

    def test_timeouts(self):
        self.assertEqual(core.expired_reason(899, 600), "credit")
        self.assertEqual(core.expired_reason(900, None), "connection")
        self.assertEqual(core.expired_reason(None, 0, policy="immediate"), "credit")
        self.assertIsNone(core.expired_reason(899, 599))
        self.assertIsNone(core.expired_reason(None, 800, policy="estimate"))

    def test_hub(self):
        with self.assertRaises(ValueError):
            models.repo("https://example.com/x/y")
        self.assertEqual(models.repo("https://huggingface.co/foo/bar"), "foo/bar")
        parts = [dict(rfilename=f"m-{i:05d}-of-00002.gguf", size=50) for i in (1, 2)]
        self.assertEqual(
            models.catalog({"siblings": parts})["m.gguf"], ("llama.cpp", 100)
        )

    def test_mock_turn_restore(self):
        f = self.root / "demo.py"
        f.write_text("x = 1\n")

        def tool(n, **fields):
            return dict(
                content="",
                tool_calls=[
                    dict(
                        id=n,
                        type="function",
                        function={"name": n, "arguments": json.dumps(fields)},
                    )
                ],
            )

        turns = [
            tool("read", path=f.name, start=1),
            tool("edit", path=f.name, old="1", new="2"),
            ConnectionError("simulated"),
        ]
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "request_turn", side_effect=turns),
            self.assertRaises(ConnectionError),
        ):
            self.command("/agent PRIVATE_MARK")
        self.assertEqual(f.read_text(), "x = 2\n")
        self.assertIn("/continue", self.command("/agent another"))
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(
                agent, "request_turn", return_value=dict(content="done")
            ) as req,
        ):
            self.command("/continue")
            self.assertEqual(req.call_count, 1)
        self.assertIn("PRIVATE_MARK", self.command("/history"))
        db = next(self.dir.rglob("*.sqlite"))
        self.assertNotIn(b"PRIVATE_MARK", db.read_bytes())
        self.command("/undo")
        self.assertEqual(f.read_text(), "x = 1\n")

    def test_hold_user_changes(self):
        f = self.root / "x.txt"
        f.write_text("abc")
        p = agent.Project(self.ui, "mock")
        p.names = {"read", "edit"}
        p.seen = {}
        p.auto = True
        p.call("read", {"path": "x.txt", "start": 1})
        f.write_text("user")
        with self.assertRaises(ValueError):
            p.call("edit", {"path": "x.txt", "old": "abc", "new": "def"})
        self.assertEqual(f.read_text(), "user")

    def test_empty_retry(self):
        with (
            patch.object(
                agent,
                "raw_request",
                side_effect=[{}, dict(choices=[dict(message=dict(content="yes"))])],
            ),
            patch.object(agent, "empty_pause") as wait,
        ):
            self.assertEqual(agent.request_turn("test", [], [])["content"], "yes")
            wait.assert_called_once()

    def test_multiple_sessions(self):
        self.command("/new")
        self.command("/new")
        self.assertEqual(self.command("/resume").count("Yeni oturum"), 2)
        self.assertIn("Oturum", self.command("/resume 2"))
        self.assertIn("Yeni oturum", self.command("/history"))

    def test_review(self):
        f = self.root / "review.py"
        f.write_text("print(123)")
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(
                agent, "request_turn", return_value={"content": "REPORT"}
            ) as calls,
        ):
            self.assertIn("REPORT", self.command("/review review.py"))
            self.assertEqual(calls.call_count, 3)
            self.assertTrue(all(not entry.args[2] for entry in calls.call_args_list))
        self.assertEqual(f.read_text(), "print(123)")
        self.assertIn("REPORT", self.command("/history"))

    def test_failed_permission(self):
        self.ui.get_input = lambda _: "H"
        self.command("/handsfree")
        store = core.Store(self.root)
        self.assertEqual(store.mode(), "Auto")
        store.close()

    def test_manual_blocks(self):
        self.command("/manual")
        self.ui.get_input = lambda _: "H"
        proposal = dict(
            id="e",
            type="function",
            function=dict(
                name="edit", arguments=json.dumps(dict(path="x.py", old="", new="x=1"))
            ),
        )
        replies = [dict(tool_calls=[proposal]), dict(content="rejected")]
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "request_turn", side_effect=replies),
        ):
            self.command("/agent test")
        self.assertFalse((self.root / "x.py").exists())

    def test_web_context(self):
        (self.root / "Player.cs").write_text("Rigidbody2D body;")
        (self.root / ".env").write_text("SECRET=danger")

        def action(name, **args):
            return dict(
                tool_calls=[
                    dict(
                        id=name,
                        type="function",
                        function=dict(name=name, arguments=json.dumps(args)),
                    )
                ]
            )

        replies = [
            dict(content="Unity karakteri duvardan geçiyor"),
            action("read", path="Player.cs", start=1),
            action("web_research", query="ihtiyacın olan ne varsa araştır"),
            action("web_research", query="araştırma nasıl yapılır"),
            action(
                "web_research", query="Unity Rigidbody2D continuous collision detection"
            ),
            dict(content="Continuous mode [1]"),
            dict(content="Player.cs için öneri"),
        ]
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "request_turn", side_effect=replies) as calls,
            patch.object(
                agent,
                "web_sources",
                return_value=[dict(url="https://example.org/docs", text="public docs")],
            ) as web,
        ):
            self.command("/chat Duvar hatasını araştır")
            self.command("/web ihtiyacın olan ne varsa araştır")
            web.assert_called_once_with(
                "Unity Rigidbody2D continuous collision detection"
            )
            msgs, tools = calls.call_args_list[1].args[1:]
            self.assertIn("Duvar hatasını araştır", msgs[1]["content"])
            self.assertIn("Player.cs", msgs[1]["content"])
            self.assertNotIn(".env", msgs[1]["content"])
            self.assertEqual(
                {t["function"]["name"] for t in tools},
                {"files", "search", "read", "web_research"},
            )
            self.assertIn("Player.cs", self.command("/history"))
            self.assertEqual((self.root / "Player.cs").read_text(), "Rigidbody2D body;")

    def test_web_blank(self):
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "web_sources") as web,
        ):
            for request in ("/web", "/web ihtiyacın olan ne varsa araştır"):
                self.assertIn("odaklanayım", self.command(request))
            web.assert_not_called()

    def test_web_link(self):
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "research", return_value="{}") as research,
        ):
            self.command("/web https://example.org/docs detay")
            self.assertEqual(
                research.call_args.args[2], "https://example.org/docs detay"
            )

    def test_web_no_sources(self):
        (self.root / "app.py").write_text("print(1)")
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "web_sources") as web,
            patch.object(
                agent,
                "request_turn",
                side_effect=[
                    dict(content="Yeterli veri yok"),
                    dict(content="Hangi özellik?"),
                ],
            ),
        ):
            self.assertIn("Hangi özellik?", self.command("/web"))
            web.assert_not_called()

    @staticmethod
    def tool(n, **kwargs):
        return dict(
            tool_calls=[
                dict(
                    id=n,
                    type="function",
                    function=dict(name=n, arguments=json.dumps(kwargs)),
                )
            ]
        )

    def test_automatic_web_apply(self):
        f = self.root / "demo.py"
        f.write_text("result = old_api()")
        replies = [
            self.tool("read", path=f.name, start=1),
            self.tool("edit", path=f.name, old="old_api()", new="guess()"),
            self.tool("web_research", query="Python pathlib current API"),
            dict(content="Use Path.cwd [1]"),
            dict(content="Öneri hazır"),
            self.tool(
                "edit",
                path=f.name,
                old="old_api()",
                new="__import__('pathlib').Path.cwd()",
            ),
            self.tool("run", program="python", args=["-m", "py_compile", f.name]),
            dict(content="Doğrulandı"),
        ]
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "request_turn", side_effect=replies) as calls,
            patch.object(
                agent,
                "web_sources",
                return_value=[dict(url="https://example.org/api", text="Path.cwd")],
            ) as web,
        ):
            self.command("Güncel API ile düzelt")
            web.assert_called_once_with("Python pathlib current API")
            self.assertIn("Path.cwd", f.read_text())
            self.assertNotIn("guess", f.read_text())
            self.assertIn("Use Path.cwd", str(calls.call_args_list[4].args[1]))
            self.assertIn("Exit 0", str(calls.call_args.args[1]))
            self.assertIn("example.org", self.command("/history"))
            self.command("/undo")
            self.assertEqual(f.read_text(), "result = old_api()")

    def test_build_failure_lookup(self):
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(
                agent, "terminal", return_value="Exit 1\nModuleNotFoundError: example"
            ),
            patch.object(
                agent,
                "request_turn",
                side_effect=[
                    self.tool("run", program="python", args=["test.py"]),
                    dict(content="Bulamadım"),
                    self.tool("web_research", query="Python import resolution"),
                    dict(content="docs [1]"),
                    dict(content="Sonuç"),
                ],
            ),
            patch.object(
                agent,
                "web_sources",
                return_value=[dict(url="https://example.org", text="docs")],
            ) as web,
        ):
            self.command("Testleri çalıştır")
            web.assert_called_once_with("Python import resolution")

    def test_offline_denies_web(self):
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(
                agent,
                "request_turn",
                side_effect=[
                    self.tool("web_research", query="Python pathlib"),
                    dict(content="Bitti"),
                ],
            ) as calls,
            patch.object(agent, "web_sources") as web,
        ):
            self.command("İnternete çıkma, güncel API sürümünü projeden bul")
            web.assert_not_called()
            self.assertNotIn(
                "web_research", [x["function"]["name"] for x in calls.call_args.args[2]]
            )

    def test_repeat_errors(self):
        state = {}
        agent.autoweb.failure(state, "Exit 1\nfailed")
        self.assertIsNone(agent.autoweb.reason(state, "test", "", {}))
        agent.autoweb.failure(state, "Exit 1\nfailed")
        reason = agent.autoweb.reason(state, "test", "", {})
        self.assertTrue(reason)
        state["checked"] = [reason]
        self.assertIsNone(agent.autoweb.reason(state, "test", "", {}))
        agent.autoweb.failure(state, "Exit 0")
        self.assertNotIn("error", state)


if __name__ == "__main__":
    unittest.main()
