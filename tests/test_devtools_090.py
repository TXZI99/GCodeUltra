import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gcu import agent, core, devtools, mcp_client, service


MOCK_MCP_SERVER = r"""
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    mid = msg["id"]
    method = msg.get("method")
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05"}}
    elif method == "tools/list":
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"tools": [{"name": "echo", "description": "Echo tool"}]}}
    elif method == "tools/call":
        args = msg.get("params", {}).get("arguments", {})
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "ECHO:" + str(args.get("msg", ""))}]}}
    else:
        resp = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "not found"}}
    print(json.dumps(resp), flush=True)
"""


class DevTools090Tests(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "Proje1"
        self.other = self.tmp / "Proje2"
        self.root.mkdir()
        self.other.mkdir()
        (self.root / "main.py").write_text("print('hi')\n", encoding="utf-8")
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.tmp)))
        stack.enter_context(patch.object(core, "HOME", self.tmp))
        stack.enter_context(patch.object(agent, "ROOT", self.root))
        self.ui = service.Interface()
        self.ui.get_input = lambda msg: "EVET" if "EVET" in msg else "e"

    def run_cmd(self, line, root=None):
        buf = io.StringIO()
        with redirect_stdout(buf):
            service.execute(root or self.root, line, self.ui)
        return buf.getvalue()

    def test_project_memory_isolated_per_project(self):
        self.run_cmd("/memory add Unity 6 kullanılıyor")
        self.assertIn("Unity 6", self.run_cmd("/memory"))
        self.assertIn("boş", self.run_cmd("/memory", root=self.other))
        self.run_cmd("/memory remove 1")
        self.assertIn("boş", self.run_cmd("/memory"))

    def test_custom_commands_and_expansion(self):
        self.run_cmd("/cmd add tara /scan")
        self.assertIn("/!tara", self.run_cmd("/cmd"))
        self.assertIn("1 dosya", self.run_cmd("/!tara"))
        self.run_cmd("/cmd remove tara")
        self.assertIn("yok", self.run_cmd("/cmd"))

    def test_task_board_workflow(self):
        out = self.run_cmd("/todo add Envanter UI")
        item_id = out.split(": ", 1)[1].split(" · ", 1)[0].strip()
        self.assertIn("Yapılacaklar (1)", self.run_cmd("/todo"))
        self.run_cmd(f"/todo move {item_id} doing")
        self.assertIn("Devam Edenler (1)", self.run_cmd("/todo"))
        self.run_cmd(f"/todo move {item_id} done")
        self.assertIn("Tamamlananlar (1)", self.run_cmd("/todo"))
        self.run_cmd(f"/todo remove {item_id}")
        self.assertIn("boş", self.run_cmd("/todo"))

    def test_side_by_side_diff_and_git_commands(self):
        sbs = devtools.side_by_side_diff("a = 1\nb = 2\n", "a = 1\nb = 99\nc = 3\n")
        self.assertIn("b = 2", sbs)
        self.assertIn("b = 99", sbs)
        self.assertIn("c = 3", sbs)
        with patch.object(devtools, "_run_git", side_effect=["## main\n M main.py", "print('old')\n"]):
            self.assertIn("main.py", self.run_cmd("/git status"))
            side_out = self.run_cmd("/git side main.py")
            self.assertIn("print('old')", side_out)
            self.assertIn("print('hi')", side_out)

    def test_mcp_stdio_roundtrip_and_permission_gate(self):
        stub = self.tmp / "mock_mcp.py"
        stub.write_text(MOCK_MCP_SERVER, encoding="utf-8")
        self.run_cmd(f"/mcp add demo {sys.executable} {stub}")
        self.assertIn("demo", self.run_cmd("/mcp"))
        self.assertIn("echo", self.run_cmd("/mcp tools demo"))

        # In Auto/Manual mode, rejecting confirmation blocks MCP call
        self.ui.get_input = lambda _: "H"
        with self.assertRaises(PermissionError):
            self.run_cmd('/mcp call demo echo {"msg": "merhaba"}')

        # Accepting confirmation executes MCP tool and returns result
        self.ui.get_input = lambda _: "e"
        res_out = self.run_cmd('/mcp call demo echo {"msg": "merhaba"}')
        self.assertIn("ECHO:merhaba", res_out)

        # Handsfree mode invokes allowed MCP tool without prompting
        self.ui.get_input = lambda msg: "EVET" if "EVET" in msg else "H"
        self.run_cmd("/handsfree")
        res_hf = self.run_cmd('/mcp call demo echo {"msg": "otomatik"}')
        self.assertIn("ECHO:otomatik", res_hf)


if __name__ == "__main__":
    unittest.main()
