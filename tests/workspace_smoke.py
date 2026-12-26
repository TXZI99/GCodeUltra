"""Isolated Qt workflow test. No real accounts, no VM requests."""

import tempfile, os, sys, time
from pathlib import Path
from unittest.mock import Mock

tmp = tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"] = tmp.name
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu.desktop import Window, STYLE, QApplication, Qt, cloud, HOME, fleet
from PySide6.QtTest import QTest

root = Path(tmp.name) / "Örnek proje"
root.mkdir()
(root / "sample.py").write_text("print(1)")
cfg = dict(
    user="demo@example.com",
    billing="AAAAAA-BBBBBB-CCCCCC",
    project="example-demo",
    zone="us-central1-b",
)
cloud.save(cloud.STATE, cfg)
cloud.save(
    HOME / "balance.json",
    dict(
        **cfg,
        balance="13500.00",
        currency="TRY",
        checked=int(time.time()),
        expires=int(time.time()) + 86400 * 40,
    ),
)
cloud.save(
    HOME / "preview.json",
    dict(
        **cfg,
        model="maya",
        gpu="g96",
        source="auto",
        currency="TRY",
        rate="115.00",
        reserve="2000",
        cap=6000,
        location="us-west1-a",
        checked=int(time.time()),
    ),
)
app = QApplication([])
app.setStyleSheet(STYLE)
w = Window(root)
w.setAttribute(Qt.WA_DontShowOnScreen)
w.resize(1100, 738)
w.show()


def wait(worker):
    for _ in range(320):
        app.processEvents()
        if not worker.state().value:
            return
        QTest.qWait(50)
    raise TimeoutError("worker")


wait(w.probe)
w.path.setText("Örnek proje")
w.connected = ""
w.link.setText("Tünel çevrimdışı")
w.hint.setText("Yerel tarama hazır. Ajan için GPU tünelini bağla.")
assert not w.paidBtn.isEnabled()
assert w.cost[0].value() == 13500 and w.cost[2].value() == 115
for i in (0, 1, 2, 3, 4, 5):
    w.switch(i)
    wait(w.proc)
    app.processEvents()
    assert w.stack.currentWidget().minimumSizeHint().width() <= w.stack.width()
    if i == 2:
        assert w.status.text() == ""
    if len(sys.argv) > 1:
        w.grab().save(str(Path(sys.argv[1]) / f"view-{i}.png"))
w.switch(0)
w.line.setPlainText("Taslak")
w.submit()
assert w.line.toPlainText() == "Taslak"
w.line.setPlainText("/scan")
w.submit()
wait(w.proc)
assert "1 dosya" in w.out.toPlainText()
w.switch(3)
w.cost[1].setValue(0)
assert w.result.text().startswith("117 sa")
w.switch(5)
w.minutes.setCurrentIndex(1)
assert w.paidBtn.isEnabled()
w.minutes.setCurrentIndex(0)
w.run = Mock()
for i, key in enumerate(fleet.CARDS):
    w.gpu.setCurrentIndex(i)
    assert (
        w.gpu2.currentIndex() == i and w.model.currentText() == w.model2.currentText()
    )
    if key in fleet.FRACTIONAL:
        assert not w.launchBtn.isEnabled()
        w.rate.setText("80")
    assert w.launchBtn.isEnabled()
    w.cloud_start(False)
    assert w.run.call_args.args[0].endswith(
        "profile=" + key + "/" + w.model.currentData()
    )
w.gpu2.activated.emit(0)
w.model2.activated.emit(1)
assert w.profile() == ("g96", "q3-q6_k")
assert w.cost[2].value() == 0
w.resize(990, 675)
for i in range(6):
    w.switch(i)
    app.processEvents()
    assert w.stack.width() >= w.stack.currentWidget().minimumSizeHint().width()
w.close()
print("PASS: 6 pages, 9 GPU profiles, offline draft, cost, local scan, permissions")
