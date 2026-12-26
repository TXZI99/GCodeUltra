"""Shared desktop colors and vector controls."""

from PySide6.QtCore import Qt, QEvent, QTimer, QElapsedTimer, QPoint, QRect, QPointF
from PySide6.QtGui import (
    QBrush,
    QLinearGradient,
    QPolygonF,
    QColor,
    QPainter,
    QPixmap,
    QIcon,
    QPen,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QComboBox, QWidget
import math

STYLE = """
QWidget {color:#edf2f7; font: 10.5pt 'Segoe UI';}
QMainWindow,#main,QDialog,QMessageBox{background:#101419}
#side{background:#161b21;border-right:1px solid #293138}
#head{border-bottom:1px solid #252d34}
#brand{font:700 15pt 'Segoe UI';letter-spacing:-.6px}
#hero{font:600 15pt 'Segoe UI'}
#headline{font:600 24pt 'Segoe UI';letter-spacing:-1px}
#small{color:#a2b1bf;font-size:9.5pt}
#tag{color:#91a0ae;font:600 9pt 'Segoe UI'}
#amount{font:600 17pt 'Segoe UI';color:#effffb}
#metric{font:600 12pt 'Segoe UI'}
#mint{font:600 10pt 'Segoe UI';color:#65dfcb}
#warn{color:#efbb80;font:9.5pt 'Segoe UI'}
#card,#panel{background:#191f26;border:1px solid #2b343e;border-radius:14px}
#panel{background:#181f25;border:1px solid #394853;border-radius:16px}
#credit{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #163337,stop:1 #192529);border:1px solid #294344;border-radius:13px}
QPushButton{background:#222a33;color:#e2e8ee;border:1px solid #343f49;border-radius:9px;padding:8px 13px;font-weight:500;}
QPushButton:hover{background:#303d45;border-color:#587181}
QPushButton:pressed{background:#23383b}
QPushButton:focus,QComboBox:focus,QLineEdit:focus,QDoubleSpinBox:focus,QSpinBox:focus{border-color:#4ebbaa}
#primary{background:#65e1c9;color:#092921;border:1px solid #65e1c9;font-weight:600}
#primary:hover{background:#92eedc}
#danger{background:#332327;color:#ffaca5;border:1px solid #573336}
#danger:hover{background:#4b2c30}
#ghost,#nav{color:#b3c1cf;border:1px solid transparent;background:transparent;padding:8px 10px}
#nav{text-align:left;padding:11px 13px;font-weight:500}
#ghost:hover,#nav:hover{background:#252f37;color:white}
#nav:checked{background:#1d393b;color:#82edda;font-weight:600}
QPushButton:disabled,#primary:disabled,#danger:disabled,QLineEdit:disabled,QComboBox:disabled{background:#1b2027;color:#798590;border-color:#283039}
QLineEdit,QComboBox,QDoubleSpinBox,QSpinBox,QPlainTextEdit,QTextEdit,QListWidget{background:#11171d;color:#ebf3f8;border:1px solid #32404a;border-radius:8px;padding:9px;selection-background-color:#22675d}
QPlainTextEdit,QTextEdit{padding:12px;font:10.5pt 'Segoe UI'}
#chat,#composer{border:0;background:transparent;padding:3px;font:11.5pt 'Segoe UI'}
QComboBox{padding-right:25px}
QComboBox::drop-down{width:0;border:0}
QComboBox::down-arrow{image:none}
QComboBox QAbstractItemView,QMenu{background:#202830;color:#edf5fa;selection-background-color:#29524e;outline:none;padding:4px}
QListWidget{outline:0;padding:6px;}
QListWidget::item{padding:10px;border-radius:6px}
QListWidget::item:selected{background:#214341;color:#8fefda}
QListWidget::item:hover{background:#26333e}
QScrollBar:vertical{width:8px;background:transparent}
QScrollBar::handle:vertical{background:#43525f;border-radius:4px;min-height:24px}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QToolTip{color:white;background:#263442;border:1px solid #3b4d59;padding:5px}
"""
PATHS = {
    "chat": "M5 4h14q2 0 2 2v10q0 2-2 2H9l-6 4V6q0-2 2-2 M8 9h8 M8 13h5",
    "history": "M3 4v6h6 M3 10a9 9 0 1 1 2 8 M12 7v5l3 2",
    "cube": "M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10",
    "wallet": "M20 7V4H5q-2 0-2 2v12q0 2 2 2h15V8H5q-2 0-2-2 M21 12h-5a2 2 0 0 0 0 4h5z",
    "cloud": "M7 19h11a4 4 0 0 0 .6-8A7 7 0 0 0 5 9a5 5 0 0 0 2 10z",
    "gpu": "M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
    "folder": "M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z M3 10h18",
    "refresh": "M21 4v6h-6 M21 10a9 9 0 1 0-2 8",
    "send": "M12 20V4 M5 11l7-7 7 7",
    "search": "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l6 6",
    "plan": "M8 5h13M8 12h13M8 19h13 M3 5h.2M3 12h.2M3 19h.2",
    "plus": "M12 4v16M4 12h16",
    "link": "M8 12h8M9 7H7a5 5 0 0 0 0 10h2M15 7h2a5 5 0 0 1 0 10h-2",
    "next": "M8 5l7 7-7 7",
}


def icon(key, color="#9fb7c4"):
    pix = QPixmap(48, 48)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" fill="none" stroke="{color}" d="{PATHS[key]}"/></svg>'.encode()
    ).render(p)
    p.end()
    return QIcon(pix)


def logo():
    pix = QPixmap(128, 128)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><path fill="#66e5cd" d="M32 2 59 17 48 23 32 14 15 24V42L32 51 49 42V36H31V26H60V48L32 63 4 47V17Z"/><path fill="#329c9f" d="M4 17 15 24V42L32 51V63L4 47Z"/></svg>'
    ).render(p)
    p.end()
    return pix


class Combo(QComboBox):
    def __init__(self, values=()):
        super().__init__()
        self.addItems(values)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#9fb6c3"), 1.6, Qt.SolidLine, Qt.RoundCap))
        x, y = self.width() - 16, self.height() // 2
        p.drawLine(x - 4, y - 2, x, y + 2)
        p.drawLine(x, y + 2, x + 4, y - 2)
        p.end()


class Wave(QWidget):
    """A single clock and particle field shared by the two chat layouts."""

    def __init__(self, parent, welcome, strip):
        super().__init__(parent)
        self.anchors = (welcome, strip)
        self.compact = False
        self.phase = self.energy = self.hover = 0.0
        self.pointer = None
        self.thinking = False
        self.origin = None
        self.progress = 1.0
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)
        self.window().installEventFilter(self)
        self.samples = [(i / 110, math.sin(i * math.pi / 110) ** 2) for i in range(111)]
        self.colors = {}
        self.anchors[1].hide()

    @staticmethod
    def palette_for(energy, left, width):
        pens = []
        for j in range(25):
            t = j / 24
            cool = (0.2 + 0.19 * t, 0.65 + 0.28 * t, 0.95 - 0.21 * t)
            hot = (0.36 + 0.52 * t, 0.39 + 0.14 * t, 1 - 0.035 * t)
            rgb = [a + (b - a) * energy for a, b in zip(cool, hot)]
            gradient = QLinearGradient(left, 0, left + width, 0)

            for i in range(13):
                x = i / 12
                alpha = (0.18 + 0.78 * t) * math.sin(math.pi * x) ** 2
                gradient.setColorAt(x, QColor.fromRgbF(*rgb, alpha))
            pens.append(QPen(QBrush(gradient), 1.7, Qt.SolidLine, Qt.RoundCap))
        return pens

    def set_page(self, index):
        if self.compact == bool(index):
            return
        self.origin = self.geometry() if self.isVisible() else None
        self.progress = 0.0 if self.origin else 1.0
        self.compact = bool(index)
        self.anchors[1].setVisible(self.compact)
        self.pointer = None
        self.raise_()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def place(self):
        anchor = self.anchors[self.compact]
        target = QRect(anchor.mapTo(self.parentWidget(), QPoint()), anchor.size())
        if self.origin and self.progress < 1:
            t = self.progress**2 * (3 - 2 * self.progress)
            target = QRect(
                *(
                    round(a + (b - a) * t)
                    for a, b in zip(self.origin.getRect(), target.getRect())
                )
            )
        elif self.testAttribute(Qt.WA_TransparentForMouseEvents):
            self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        if self.geometry() != target:
            self.setGeometry(target)

    def sync(self):
        if self.isVisible() and not self.window().isMinimized():
            self.place()
            if not self.timer.isActive():
                self.clock.start()
                self.timer.start()
        else:
            self.timer.stop()
            self.pointer = None
            self.progress = 1.0

    def eventFilter(self, obj, event):
        if event.type() == QEvent.WindowStateChange:
            self.sync()
        return False

    def showEvent(self, event):
        self.sync()
        self.raise_()

    def hideEvent(self, event):
        self.timer.stop()
        self.progress = 1.0
        self.pointer = None
        self.hover = 0.0

    def mouseMoveEvent(self, event):
        self.pointer = event.position()

    def leaveEvent(self, event):
        self.pointer = None

    def tick(self):
        dt = min(0.1, self.clock.restart() / 1000)
        self.advance(dt)
        self.place()
        self.update()

    def advance(self, dt):
        self.progress = min(1.0, self.progress + dt / 0.46)
        self.energy += (float(self.thinking) - self.energy) * (1 - math.exp(-dt * 5))
        self.phase += dt * (0.95 + 2.15 * self.energy)
        if self.pointer is not None:
            self.last = self.pointer
        self.hover += (float(self.pointer is not None) - self.hover) * (
            1 - math.exp(-dt * 9)
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        compact = max(0.0, min(1.0, (108 - h) / 72))
        width = max(1, min(640 - 180 * compact, self.width() - 4))
        left = (self.width() - width) / 2
        phase = self.phase
        scale = max(0, (h / 2 - 3) / 62)
        level = round(24 * self.energy)
        key = (level, left, width)
        if key not in self.colors:
            if len(self.colors) >= 64:
                self.colors.clear()
            self.colors[key] = self.palette_for(level / 24, left, width)
        pens = self.colors[key]
        stride = 2 if compact > 0.85 else 1
        layers = range(0, 25, stride)
        hovering = self.hover > 0.005
        if hovering:
            mx, my = self.last.x(), self.last.y()
        for j in layers:
            t = j / 24
            points = []
            a = phase - 2.4 * t
            b = 3 * t - phase * 0.78
            for x, amp in self.samples:
                px = left + x * width
                y = (
                    32 * math.sin(x * 11 + a)
                    + 14 * math.cos(x * 17 + b)
                    + 32 * (t - 0.5)
                )
                py = h / 2 + y * amp * scale
                if hovering and abs(px - mx) < 96:
                    dx, dy = px - mx, py - my
                    force = 0.62 * self.hover * math.exp(-(dx * dx + dy * dy) / 1880)
                    px += dx * force
                    py += dy * force * min(1, scale * 2)
                    py = min(h - 2, max(2, py))
                points.append(QPointF(px, py))
            p.setPen(pens[j])
            p.drawPoints(QPolygonF(points))
        p.end()
