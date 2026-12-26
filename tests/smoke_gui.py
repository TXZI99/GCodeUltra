from pathlib import Path
import sys, os, tempfile

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "src"))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, QSettings
from gcu.desktop import Window, STYLE, logo

with tempfile.TemporaryDirectory() as tmp:
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tmp)
    folder = Path(tmp) / "Deneme Projesi"
    folder.mkdir()
    (folder / "merhaba.py").write_text("print(42)")
    app = QApplication([])
    app.setStyleSheet(STYLE)
    os.environ["LOCALAPPDATA"] = tmp
    w = Window(folder)
    w.pref = QSettings(str(folder / ".settings"), QSettings.IniFormat)
    from PySide6.QtCore import Qt

    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    if len(sys.argv) > 1:
        logo().save(sys.argv[1] + ".ico")

    def finish():
        if w.proc.state().value or w.probe.state().value:
            QTimer.singleShot(250, finish)
            return
        if len(sys.argv) > 1:
            w.grab().save(sys.argv[1] + ".png")
        print(w.out.toPlainText()[-220:])
        app.exit(0 if "1 dosya" in w.out.toPlainText() else 1)

    w.run("/scan")
    QTimer.singleShot(1000, finish)
    QTimer.singleShot(16000, lambda: app.exit(2))
    result = app.exec()
    w.close()
    sys.exit(result)
