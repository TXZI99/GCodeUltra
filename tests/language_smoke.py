"""Exercise both directions of live language switching without user data."""

from pathlib import Path
import os, sys, subprocess, tempfile
from unittest.mock import patch

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "src"))
with tempfile.TemporaryDirectory() as tmp:
    os.environ["LOCALAPPDATA"] = tmp
    from gcu.desktop import Window, QApplication, Qt, STYLE
    from PySide6.QtTest import QTest

    app = QApplication([])
    app.setStyleSheet(STYLE)
    with patch.object(Window, "check"):
        w = Window(Path(tmp))
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.resize(990, 675)
        w.show()
        w.line.setPlainText("draft 123")
        w.model.setCurrentIndex(2)
        model = w.profile()
        assert w.title.text() == "Project chat"
        w.languageCombo.setCurrentIndex(1)
        assert w.title.text() == "Proje sohbeti"
        assert w.policy.currentText() == "Doğrulama yoksa 10 dk bekle"
        cli = [sys.executable, "-X", "utf8", str(base / "cli_entry.py")]
        assert "Türkçe" in subprocess.check_output(cli + ["language"], encoding="utf8")
        w.switch(5)
        subprocess.check_call(cli + ["language", "en"])
        QTest.qWait(2900)
        assert w.title.text() == "GPU management"
        assert w.languageCombo.currentText() == "English"
        assert w.line.toPlainText() == "draft 123" and model == w.profile()
        assert w.policy.currentText() == "Wait 10 min if verification fails"
        w.close()
        print(
            "PASS: English default, desktop to CLI, CLI to desktop, draft and profile preserved"
        )
