import json, os, sys, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gcu import agent, i18n
from gcu.translations import EN


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(setattr, i18n, "_current", i18n.language())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.home)))
        i18n.reload_language()

    def run_cli(self, *args, code=0):
        r = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "cli_entry.py"), *args],
            cwd=self.home,
            capture_output=True,
            encoding="utf8",
            timeout=15,
        )
        self.assertEqual(r.returncode, code, r.stderr)
        return r.stdout

    def test_default_and_persistence(self):
        self.assertIn("Scan local project files", self.run_cli("--help"))
        self.assertIn("Türkçe", self.run_cli("language", "tr"))
        self.assertIn("Yerel dosya", self.run_cli("/help"))
        self.run_cli("/language en")
        self.assertIn("Local scan only", self.run_cli("scan"))

    def test_invalid_setting_does_not_change_language(self):
        i18n.set_language("tr")
        self.run_cli("language", "xx", code=1)
        self.assertEqual(i18n.reload_language(), "tr")
        i18n.location().write_text("invalid")
        self.assertEqual(i18n.reload_language(), "en")

    def test_placeholders_and_model_language(self):
        for key, value in EN.items():
            self.assertEqual(key.count("{}"), value.count("{}"), key)
        self.assertIn("English", agent.instructions("agent"))
        self.assertNotIn("Türkçe", agent.instructions("web"))
        self.assertEqual(i18n.tr("Hata: {}", "Kullanıcı {}"), "Error: Kullanıcı {}")
        i18n.set_language("tr")
        self.assertIn("Türkçe", agent.instructions("agent"))
        self.assertEqual(i18n.tr("Hata: {}", "User {}"), "Hata: User {}")

    def test_preferences_do_not_modify_safety_settings(self):
        f = i18n.location().with_name("settings.json")
        f.parent.mkdir(parents=True, exist_ok=True)
        settings = json.dumps({"offline_minutes": 7, "policy": "immediate"})
        f.write_text(settings)
        i18n.set_language("tr")
        self.assertEqual(f.read_text(), settings)
