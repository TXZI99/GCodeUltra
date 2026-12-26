"""Qt animation checks without a model, credentials, or a cloud session."""

from pathlib import Path
import sys, os, tempfile, time
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"] = tmp.name
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu.desktop import Window, QApplication, Qt, STYLE
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint, QEvent

app = QApplication([])
app.setStyleSheet(STYLE)
with patch.object(Window, "check"), patch("gcu.daemon.ensure_daemon", side_effect=RuntimeError):
    window = Window(Path(tmp.name))
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(990, 675)
    window.show()
    w = window.wave
    QTest.qWait(150)
    assert w.timer.isActive() and w.height() == 108
    first = w.grab().toImage()
    QTest.qWait(150)
    assert w.grab().toImage() != first
    from PySide6.QtGui import QMouseEvent

    center = w.rect().center().toPointF()
    app.sendEvent(
        w,
        QMouseEvent(
            QEvent.MouseMove, center, center, Qt.NoButton, Qt.NoButton, Qt.NoModifier
        ),
    )
    QTest.qWait(200)
    assert w.hover > 0.6, w.hover
    app.sendEvent(w, QEvent(QEvent.Leave))
    QTest.qWait(500)
    assert w.hover < 0.05
    window.switch(2)
    assert not w.timer.isActive()
    window.switch(0)
    window.showMinimized()
    QTest.qWait(80)
    assert not w.timer.isActive()
    window.showNormal()
    QTest.qWait(80)
    assert w.timer.isActive()
    window.line.setFocus()
    window.connected = "stub"
    with patch.object(window, "startproc"), patch.object(window.proc, "write"):
        for code in (0, 1, 130):
            assert window.run("Test")
            QTest.qWait(650)
            assert w.energy > 0.9 and w.height() == 36 and w.compact
            assert (
                w.geometry().bottom()
                < window.line.mapTo(w.parentWidget(), QPoint()).y()
            )
            window.finished(code)
            QTest.qWait(650)
            assert w.energy < 0.1 and not w.thinking
        window.run("/new")
        window.finished(0)
        QTest.qWait(600)
        assert w.height() == 108 and not w.compact
    window.resize(1100, 738)
    QTest.qWait(100)
    assert w.geometry().width() == w.anchors[0].width()
    begin = time.perf_counter()
    for i in range(60):
        w.advance(1 / 30)
        w.grab()
    print("Mean capture ms", round((time.perf_counter() - begin) * 1000 / 60, 2))
    window.close()
    assert not w.timer.isActive()
    print(
        "PASS: motion, hover, minimize, hidden tab, normal/error/cancel, new chat, resize"
    )
