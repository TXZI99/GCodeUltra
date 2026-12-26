"""GCU desktop. Only the CLI worker mutates cloud resources."""

from .i18n import tr, language, set_language, reload_language, LANGUAGES
from .translations import EN

import os, json, sys, time, html
from pathlib import Path
from PySide6.QtCore import Qt, QProcess, QTimer, QSettings, QProcessEnvironment, QSize
from PySide6.QtGui import QIcon, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QLabel,
    QFrame,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QLineEdit,
    QPlainTextEdit,
    QFileDialog,
    QStackedWidget,
    QMessageBox,
    QInputDialog,
    QDoubleSpinBox,
    QSpinBox,
    QAbstractSpinBox,
    QTextEdit,
    QListWidget,
    QListWidgetItem,
)
from . import VERSION, fleet, cloud, guard, presence, daemon, storage
from .core import Store, MODES, HOME
from .theme import STYLE, Combo, icon, logo, Wave
from .models import repo


def label(text, style="", wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(style)
    w.setWordWrap(wrap)
    return w


def button(title, fn, style="", glyph=None):
    b = QPushButton(title)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    if glyph:
        b.setIcon(icon(glyph, "#103733" if style == "primary" else "#a8c0cb"))
        b.setIconSize(QSize(18, 18))
    b.clicked.connect(lambda: fn())
    return b


def box(parent, style="", horizontal=False, margin=0, stretch=0, gap=10):
    frame = QFrame()
    frame.setObjectName(style)
    inner = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    inner.setContentsMargins(margin, margin, margin, margin)
    inner.setSpacing(gap)
    parent.addWidget(frame, stretch)
    return inner


def row(parent, **kwargs):
    return box(parent, horizontal=True, **kwargs)


def field(layout, name, control, weight=1):
    col = box(layout, stretch=weight, gap=5)
    col.addWidget(label(name, "small"))
    col.addWidget(control)
    return control


def money(x):
    return (
        f"{float(x):,.2f}"
        if language() == "en"
        else f"{float(x):,.2f}".translate(str.maketrans(",.", ".,"))
    )


def span(minutes):
    h, m = divmod(int(minutes), 60)
    return tr("{} sa {} dk", f"{h}", f"{m:02}")


def stamp(t):
    return time.strftime("%d.%m  %H.%M", time.localtime(t))


def cache(name, cfg):
    try:
        x = json.loads((HOME / name).read_text(encoding="utf8"))
        if cfg and all(x[k] == cfg[k] for k in ("project", "billing")):
            return x
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


class Composer(QPlainTextEdit):
    def keyPressEvent(self, e):
        if (
            e.key() in (Qt.Key_Return, Qt.Key_Enter)
            and not e.modifiers() & Qt.ShiftModifier
        ):
            self.window().submit()
        else:
            super().keyPressEvent(e)


class ChatView(QTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setObjectName("chat")
        self.document().setMaximumBlockCount(3000)

    def appendPlainText(self, line):
        c = QTextCursor(self.document())
        c.movePosition(QTextCursor.End)
        if line.startswith("› "):
            c.insertHtml(
                tr(
                    '<p style="margin-top:18px;color:#78e3cd;font-weight:600">Sen</p><p style="margin-top:6px;margin-bottom:16px">'
                )
                + html.escape(line[2:]).replace("\n", "<br>")
                + '</p><p style="color:#92b4ef;font-weight:600">GCodeUltra</p>'
            )
        else:
            color = (
                "#efae92"
                if line.startswith(tr("Hata"))
                else "#97aebd"
                if line.startswith(("G4 ·", "  "))
                else "#dbe5ed"
            )
            c.insertHtml(
                '<br><span style="white-space:pre-wrap;color:'
                + color
                + '">'
                + html.escape(line)
                + "</span>"
            )
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())


class Window(QMainWindow):
    def __init__(self, root=None):
        super().__init__()
        self.language_code = reload_language()
        self.setWindowTitle("GCodeUltra  ·  " + VERSION)
        self.setWindowIcon(QIcon(logo()))
        self.resize(1160, 762)
        self.setMinimumSize(990, 675)
        self.pref = QSettings(
            str(Path(os.environ["LOCALAPPDATA"]) / "GCodeUltra" / "desktop.ini"),
            QSettings.IniFormat,
        )
        self.root = None
        self.buffer = b""
        self.target = None
        self.busy = False
        self.connected = ""
        self.index = 0
        self.lastcost = None
        self.statuses = [""] * 6
        self.active = None
        self.cfg = {}
        self.balance = {}
        self.preview = {}
        self.close_after_task = False
        self.client_id = presence.register_client("desktop")
        self.daemon_task_id = None
        self.daemon_seq = 0
        self.daemon_owner = None
        self.daemon_answered = set()
        self.daemonTimer = QTimer(self)
        self.daemonTimer.timeout.connect(self.poll_daemon)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.consume)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.failure)
        host = QWidget()
        host.setObjectName("main")
        self.setCentralWidget(host)
        outer = QHBoxLayout(host)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        side = box(outer, "side", margin=16, gap=6)
        side.parentWidget().setFixedWidth(223)
        brand = row(side)
        sym = label("")
        sym.setPixmap(
            logo().scaled(31, 31, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        brand.addWidget(sym)
        brand.addWidget(label("GCodeUltra", "brand"), 1)
        side.addSpacing(15)
        self.choose = button(tr("Proje seç"), self.pick, "", "folder")
        self.choose.setMinimumHeight(40)
        side.addWidget(self.choose)
        self.titles = [
            tr("Proje sohbeti"),
            tr("Oturumlar"),
            tr("Model kütüphanesi"),
            tr("Maliyet hesabı"),
            "Google Cloud",
            tr("GPU yönetimi"),
        ]
        self.nav = [None] * 6
        for i, key in [
            (0, "chat"),
            (1, "history"),
            (2, "cube"),
            (5, "gpu"),
            (3, "wallet"),
            (4, "cloud"),
        ]:
            if i in (0, 2):
                side.addSpacing(14)
                side.addWidget(
                    label(
                        "   " + (tr("Çalışma alanı") if i == 0 else tr("Altyapı")),
                        "tag",
                    )
                )
            b = button("  " + self.titles[i], lambda i=i: self.switch(i), "nav", key)
            b.setCheckable(True)
            side.addWidget(b)
            self.nav[i] = b
        side.addStretch()
        side.addWidget(label(tr("Ayarlar · Dil"), "tag"))
        self.languageCombo = Combo(list(LANGUAGES.values()))
        self.languageCombo.setAccessibleName(tr("Dil"))
        self.languageCombo.setCurrentIndex(list(LANGUAGES).index(self.language_code))
        self.languageCombo.currentIndexChanged.connect(self.choose_language)
        side.addWidget(self.languageCombo)
        credit = box(side, "credit", margin=13, gap=6)
        credit.addWidget(label("Welcome Credit", "mint"))
        self.credit = label(tr("Bağlanmadı"), "amount")
        credit.addWidget(self.credit)
        self.creditTime = label("Google Cloud", "small", True)
        credit.addWidget(self.creditTime)
        self.creditGo = button(
            tr("Bakiyeyi yenile"), self.check_credit, "ghost", "refresh"
        )
        credit.addWidget(self.creditGo)
        side.addSpacing(5)
        side.addWidget(label("   GCU   /   " + VERSION, "small"))
        body = box(outer, stretch=1, gap=0)
        header = row(body, style="head", margin=16)
        header.setContentsMargins(28, 16, 28, 16)
        self.title = label("", "hero")
        header.addWidget(self.title)
        header.addStretch()
        self.link = button(
            tr("Tünel kontrol ediliyor"), lambda: self.switch(5), "ghost", "link"
        )
        header.addWidget(self.link)
        self.machine = button(tr("GPU yönetimi"), lambda: self.switch(5), "", "gpu")
        header.addWidget(self.machine)
        main = box(body, margin=26, stretch=1, gap=6)
        main.setContentsMargins(28, 17, 28, 12)
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        self.status = label("", "small")
        main.addWidget(self.status)
        self.chat_page()
        self.sessions_page()
        self.models_page()
        self.cost_page()
        self.cloud_page()
        self.gpu_page()
        self.gpu.currentIndexChanged.connect(self.reset_models)
        self.model.currentIndexChanged.connect(self.selection)
        self.gpu2.activated.connect(self.gpu.setCurrentIndex)
        self.model2.activated.connect(self.model.setCurrentIndex)
        self.reset_models()
        self.probe = QProcess(self)
        self.probe.finished.connect(self.probed)
        self.probe.setProcessChannelMode(QProcess.MergedChannels)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2500)
        self.probeTimer = QTimer(self)
        self.probeTimer.timeout.connect(self.check)
        self.probeTimer.start(30000)
        self.bind_language()
        saved = root or self.pref.value("project", "")
        if saved and Path(saved).is_dir():
            self.open_project(saved)
        self.switch(0)
        self.refresh()
        self.check()

    def bind_language(self):
        # Capture only static UI properties before any user project is loaded.
        self.language_labels = []
        originals = {v.strip(): k.strip() for k, v in EN.items() if "\n" not in k}

        def bind(widget, prop):
            value = widget.property(prop)
            if not isinstance(value, str) or not value.strip():
                return
            key = value.strip() if language() == "tr" else originals.get(value.strip())
            if key in EN:
                self.language_labels.append(
                    (widget, prop, key, value[: len(value) - len(value.lstrip())])
                )

        for w in self.findChildren(QWidget):
            if isinstance(w, (QPushButton, QLabel)) and w is not self.choose:
                bind(w, "text")
            if isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)):
                bind(w, "placeholderText")
            if w not in (self.choose, self.pickModel):
                bind(w, "toolTip")
            bind(w, "accessibleName")
        self.language_choices = []
        for combo in self.findChildren(Combo):
            if combo in (
                self.languageCombo,
                self.model,
                self.model2,
                self.gpu,
                self.gpu2,
                self.mode,
            ):
                continue
            for i in range(combo.count()):
                item = combo.itemText(i)
                key = item if language() == "tr" else originals.get(item)
                if key in EN:
                    self.language_choices.append((combo, i, key))

    def choose_language(self, index):
        if index < 0 or list(LANGUAGES)[index] == self.language_code:
            return
        try:
            set_language(list(LANGUAGES)[index])
        except OSError as exc:
            self.languageCombo.setCurrentIndex(
                list(LANGUAGES).index(self.language_code)
            )
            QMessageBox.warning(self, "GCodeUltra", str(exc))
            return
        self.refresh()

    def update_language(self, code):
        self.language_code = code
        self.languageCombo.setCurrentIndex(list(LANGUAGES).index(code))
        for widget, prop, key, padding in self.language_labels:
            widget.setProperty(prop, padding + tr(key))
        for combo, i, key in self.language_choices:
            combo.setItemText(i, tr(key))
        self.titles = [nav.text().strip() for nav in self.nav]
        self.title.setText(self.titles[self.index])
        self.offlineMinutes.setSuffix(tr(" dk"))
        if not self.root:
            self.choose.setText(tr("Proje seç"))
            self.path.setText(tr("Proje seçilmedi"))
        self.link.setText(
            tr("Model bağlı") if self.connected else tr("Tünel çevrimdışı")
        )
        self.hint.setText(
            tr("Model hazır. Projen için bir görev yaz.")
            if self.connected
            else tr("Yerel tarama hazır. Ajan için GPU tünelini bağla.")
            if self.root
            else tr("Bir proje seç veya GPU oturumunu bağla.")
        )
        self.statuses = [""] * len(self.nav)
        if self.busy:
            self.statuses[self.owner] = tr("Çalışıyor…")
        self.status.setText(self.statuses[self.index])
        self.selection()
        self.recalc()

    def page(self):
        w = QWidget()
        self.stack.addWidget(w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        return layout

    def output(self, layout):
        w = QPlainTextEdit()
        w.setReadOnly(True)
        w.setMaximumBlockCount(2500)
        layout.addWidget(w, 1)
        return w

    def chat_page(self):
        page = self.page()
        self.chatStack = QStackedWidget()
        page.addWidget(self.chatStack, 1)
        landing = QWidget()
        self.chatStack.addWidget(landing)
        center = QVBoxLayout(landing)
        center.setSpacing(10)
        center.addStretch()
        welcome = QWidget()
        welcome.setFixedHeight(108)
        center.addWidget(welcome)
        self.greeting = label(tr("Bugün ne geliştirelim?"), "headline")
        center.addWidget(self.greeting, 0, Qt.AlignCenter)
        self.hint = label(tr("Bir proje seç veya GPU oturumunu bağla."), "small")
        center.addWidget(self.hint, 0, Qt.AlignCenter)
        center.addSpacing(10)
        shortcuts = row(center)
        shortcuts.addStretch()
        for text, cmd, key in [
            (tr("Projeyi tara"), "/scan", "folder"),
            (tr("Plan hazırla"), "/plan ", "plan"),
            (tr("Araştır"), "/web ", "search"),
        ]:
            shortcuts.addWidget(
                button(text, lambda cmd=cmd: self.shortcut(cmd), "", key)
            )
        shortcuts.addStretch()
        center.addStretch()
        self.out = ChatView()
        self.chatStack.addWidget(self.out)
        top = row(page)
        self.path = label(tr("Proje seçilmedi"), "small")
        top.addWidget(self.path, 1)
        self.takeoverBtn = button(
            tr("Görevi devral"), self.takeover_task, "primary", "link"
        )
        self.takeoverBtn.hide()
        top.addWidget(self.takeoverBtn)
        top.addWidget(
            button(tr("Devam et"), lambda: self.run("/continue"), "ghost", "history")
        )
        top.addWidget(
            button(tr("Yeni sohbet"), lambda: self.run("/new"), "ghost", "plus")
        )
        strip = QWidget()
        strip.setFixedHeight(36)
        page.addWidget(strip)
        self.wave = Wave(page.parentWidget(), welcome, strip)
        self.chatStack.currentChanged.connect(self.wave.set_page)
        composer = box(page, "panel", margin=12, gap=6)
        self.line = Composer()
        self.line.setObjectName("composer")
        self.line.setFixedHeight(64)
        self.line.setPlaceholderText(tr("Görevini yaz veya / ile bir komut gir…"))
        composer.addWidget(self.line)
        toolbar = row(composer, gap=6)
        self.pickModel = button(
            tr("Model seç"), lambda: self.switch(2), "ghost", "cube"
        )
        toolbar.addWidget(self.pickModel)
        toolbar.addStretch()
        self.mode = Combo(MODES)
        self.mode.setFixedWidth(127)
        self.mode.setToolTip(tr("Proje izinleri"))
        self.mode.activated.connect(lambda i: self.run("/" + MODES[i].lower()))
        toolbar.addWidget(self.mode)
        self.send = button(tr("Gönder"), self.submit, "primary", "send")
        toolbar.addWidget(self.send)

    def sessions_page(self):
        page = self.page()
        tools = row(page)
        tools.addWidget(label(tr("Proje geçmişi"), "metric"))
        tools.addStretch()
        for name, cmd in [
            (tr("Listele"), "/resume"),
            (tr("Geçmiş"), "/history"),
            ("Git", "/git status"),
            (tr("Görevler"), "/todo"),
            (tr("Hafıza"), "/memory"),
            ("MCP", "/mcp"),
            (tr("Yeni sohbet"), "/new"),
        ]:
            tools.addWidget(button(name, lambda cmd=cmd: self.run(cmd)))
        self.history = self.output(page)
        bottom = row(page)
        self.sid = QLineEdit()
        self.sid.setPlaceholderText(tr("Oturum numarası veya kimliği"))
        self.sid.returnPressed.connect(self.resume)
        bottom.addWidget(self.sid, 1)
        bottom.addWidget(button(tr("Sohbeti aç"), self.resume, "primary"))

    def models_page(self):
        page = self.page()
        config = box(page, "card", margin=17)
        config.addWidget(label(tr("Başlatma profili"), "metric"))
        bar = row(config)
        self.gpu = field(
            bar, tr("Ekran kartı"), Combo([x[0] for x in fleet.CARDS.values()]), 2
        )
        self.gpu.setCurrentIndex(max(0, self.gpu.findText(self.pref.value("gpu", ""))))
        self.model = field(bar, tr("Model ve sıkıştırma"), Combo(), 4)
        tune = row(config)
        self.ctxCombo = field(
            tune,
            tr("Bağlam uzunluğu"),
            Combo(
                [tr("Otomatik"), "4096", "8192", "16384", "32768", "65536", "131072"]
            ),
            2,
        )
        self.kvCombo = field(
            tune,
            tr("KV önbelleği"),
            Combo([tr("Otomatik"), "f16", "q8_0", "q4_0", "fp8"]),
            2,
        )
        self.specCombo = field(
            tune,
            "Speculative decoding",
            Combo([tr("Kapalı"), tr("N-gram taslak")]),
            2,
        )
        self.storageCombo = field(
            tune,
            tr("Model depolama"),
            Combo([tr("Geçici disk"), "Cloud Storage", "Persistent Disk"]),
            2,
        )
        saved_storage = storage.load_state()
        self.storageCombo.setCurrentIndex(storage.MODES.index(saved_storage["mode"]))
        self.storageCombo.currentIndexChanged.connect(self.save_storage_mode)
        for w in (self.ctxCombo, self.kvCombo, self.specCombo):
            w.currentIndexChanged.connect(self.selection)
        self.details = label("", "mint", True)
        config.addWidget(self.details)
        self.use = button(
            tr("GPU yönetimine geç"), lambda: self.switch(5), "primary", "gpu"
        )
        hr = row(page)
        hr.addWidget(label("Hugging Face", "metric"))
        hr.addStretch()
        hr.addWidget(self.use)
        self.repo = QLineEdit()
        self.repo.setPlaceholderText(tr("yayıncı/model veya https://huggingface.co/…"))
        self.repo.returnPressed.connect(self.lookup)
        finder = row(page)
        finder.addWidget(self.repo, 1)
        finder.addWidget(button(tr("İncele"), self.lookup, "", "search"))
        self.catalog = QListWidget()
        self.catalog.setAlternatingRowColors(False)
        page.addWidget(self.catalog, 1)
        self.catalog.itemDoubleClicked.connect(lambda _: self.add_model())
        self.catalog.itemSelectionChanged.connect(self.highlight)
        self.add = button(tr("Seçili modeli kullan"), self.add_model, "primary")
        self.add.setEnabled(False)
        self.catalogHint = label(
            tr(
                "GGUF (llama.cpp), EXL3 (ExLlamaV3) ve AWQ/GPTQ/Safetensors (vLLM) eklenebilir. Model yalnızca sunucuda indirilir."
            ),
            "small",
            True,
        )
        bottom = row(page)
        bottom.addWidget(self.catalogHint, 1)
        bottom.addWidget(self.add)
        self.metadata = QPlainTextEdit(self)
        self.metadata.hide()

    def cost_page(self):
        page = self.page()
        title = row(page)
        title.addWidget(label(tr("Oturum planlayıcı"), "metric"), 1)
        self.syncCost = button(tr("Son önizlemeyi al"), self.load_cost, "", "refresh")
        title.addWidget(self.syncCost)
        self.costCheck = button(
            tr("Canlı fiyatı getir"), self.do_preview, "primary", "cloud"
        )
        title.addWidget(self.costCheck)
        self.costSource = label("", "small", True)
        page.addWidget(self.costSource)
        panel = box(page, "card", margin=20, gap=16)
        controls = row(panel)
        self.cost = []
        for name in (tr("Kalan bakiye"), tr("Korunacak tutar"), tr("Saatlik tahmin")):
            spin = QDoubleSpinBox()
            spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
            spin.setRange(0, 99999999)
            spin.setDecimals(2)
            spin.valueChanged.connect(self.recalc)
            self.cost.append(field(controls, name, spin))
        self.result = label("", "headline", True)
        panel.addWidget(self.result)
        self.costInfo = label("", "small", True)
        panel.addWidget(self.costInfo)
        self.capInfo = label("", "mint", True)
        panel.addWidget(self.capInfo)
        page.addWidget(
            label(
                tr(
                    "Elle yapılan hesap otomatik kapatmayı değiştirmez. Başlatma için pozitif rezerv ve yeni doğrulama gerekir."
                ),
                "small",
                True,
            )
        )
        self.costLog = self.output(page)
        self.costLog.setPlaceholderText(
            tr("Fiyat sorgusu yapıldığında bölgelere göre tahminler burada görünür.")
        )

    def cloud_page(self):
        try:
            self.cfg = cloud.config()
        except Exception:
            self.cfg = {}
        page = self.page()
        connect = box(page, "card", margin=16)
        top = row(connect)
        self.account = label(tr("Google hesabı"), "metric")
        top.addWidget(self.account, 1)
        top.addWidget(
            button(tr("Google ile giriş"), lambda: self.run("cloud login"), "", "cloud")
        )
        top.addWidget(
            button(tr("Projeleri listele"), lambda: self.run("cloud projects"))
        )
        inputs = row(connect)
        self.project_id = field(
            inputs,
            tr("Google Cloud projesi"),
            QLineEdit(self.cfg.get("project", "")),
            3,
        )
        self.zone = field(
            inputs,
            tr("Varsayılan konum"),
            QLineEdit(self.cfg.get("zone", "us-central1-b")),
            2,
        )
        actions = row(connect)
        actions.addWidget(
            button(
                tr("Projeyi bağla"),
                lambda: self.setup_cloud("setup"),
                "primary",
                "link",
            )
        )
        actions.addWidget(button(tr("Yeni proje"), lambda: self.setup_cloud("create")))
        actions.addStretch()
        actions.addWidget(
            button(
                tr("Durumu doğrula"),
                lambda: self.run("cloud status " + self.profile()[0]),
            )
        )
        info = row(page, style="credit", margin=14)
        self.billingText = label("", "mint", True)
        info.addWidget(self.billingText, 1)
        info.addWidget(
            button(tr("Kredi ekranını bağla"), lambda: self.run("cloud credit"))
        )
        info.addWidget(button(tr("Yenile"), self.check_credit, "", "refresh"))
        self.cloud_out = self.output(page)
        self.cloud_out.setPlaceholderText(
            tr(
                "CLI hesabını ve proje bağlantısını doğrula. Kredi doğrulaması için ayrı bir Chrome profili kullanılır."
            )
        )

    def gpu_page(self):
        page = self.page()
        self.sessionText = label("", "metric", True)
        page.addWidget(self.sessionText)
        panel = box(page, "card", margin=15, gap=10)
        first = row(panel)
        self.gpu2 = field(first, "GPU", Combo([x[0] for x in fleet.CARDS.values()]), 2)
        self.model2 = field(first, "Model", Combo(), 4)
        self.scope = field(
            first,
            tr("Konum"),
            Combo([tr("En ucuz bölge"), tr("Bağlı konum"), tr("Elle fiyat")]),
            2,
        )
        second = row(panel)
        self.minutes = field(
            second,
            tr("Süre (dk)"),
            Combo(
                [
                    tr("Krediye göre"),
                    "15",
                    "30",
                    "60",
                    "120",
                    "240",
                    "480",
                    "720",
                    "1440",
                ]
            ),
            3,
        )
        self.currency = field(second, tr("Birim"), Combo(["TRY", "USD", "EUR"]), 2)
        self.rate = field(second, tr("Saatlik gider"), QLineEdit(), 3)
        self.reserve = field(second, tr("Rezerv"), QLineEdit("2000"), 3)
        saved_settings = presence.load_settings()
        self.offlineMinutes = QSpinBox()
        self.offlineMinutes.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.offlineMinutes.setRange(
            presence.MIN_OFFLINE_MINUTES, presence.MAX_OFFLINE_MINUTES
        )
        self.offlineMinutes.setSuffix(tr(" dk"))
        self.offlineMinutes.setValue(saved_settings["offline_minutes"])
        self.offlineMinutes.setToolTip(
            tr(
                "Bağlantı kesilirse sunucunun otomatik silinmeden önce bekleme süresi (1–1440 dk)."
            )
        )
        field(second, tr("Bağlantı (dk)"), self.offlineMinutes, 2)
        bottom = row(panel)
        self.policy = Combo(
            [
                tr("Doğrulama yoksa 10 dk bekle"),
                tr("Doğrulama yoksa hemen sil"),
                tr("Süre tahminiyle devam et"),
            ]
        )
        self.policy.setCurrentIndex(
            ["wait", "immediate", "estimate"].index(saved_settings["policy"])
        )
        bottom.addWidget(self.policy, 1)
        self.gpuCheck = button(tr("Fiyat ve süre"), self.do_preview, "", "wallet")
        bottom.addWidget(self.gpuCheck)
        self.launchBtn = button(
            tr("Korumalı başlat"), lambda: self.cloud_start(False), "primary"
        )
        bottom.addWidget(self.launchBtn)
        self.paidBtn = button(tr("Ücretli başlat"), lambda: self.cloud_start(True))
        bottom.addWidget(self.paidBtn)
        self.minutes.currentIndexChanged.connect(self.states)
        self.currency.currentTextChanged.connect(self.reset_currency)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.reserve.textChanged.connect(self.states)
        self.rate.textChanged.connect(self.states)
        self.rate.editingFinished.connect(self.refresh)
        self.reserve.editingFinished.connect(self.refresh)
        self.offlineMinutes.valueChanged.connect(self.save_safety_settings)
        self.policy.currentIndexChanged.connect(self.save_safety_settings)
        self.estimate = label("", "mint", True)
        page.addWidget(self.estimate)
        tools = row(page, gap=7)
        self.sessionBtn = button(
            tr("Durum"), lambda: self.run("cloud session"), "", "refresh"
        )
        self.ssh = button(
            tr("SSH bağlan"), lambda: self.run("cloud connect"), "", "link"
        )
        self.stopAfterBtn = button(tr("Görev bitince sil"), self.toggle_stop_after_task)
        self.stopAfterBtn.setCheckable(True)
        self.cancelBtn = button(tr("Aramayı durdur"), self.cancel_search)
        self.stopBtn = button(
            tr("VM ve diski sil"), lambda: self.run("cloud stop"), "danger"
        )
        for w in (
            self.sessionBtn,
            self.ssh,
            self.stopAfterBtn,
            self.cancelBtn,
            self.stopBtn,
        ):
            tools.addWidget(w)
        self.gpu_out = self.output(page)
        self.gpu_out.setPlaceholderText(
            tr(
                "Spot kapasitesi başlatırken belli olur. Ücretli başlatma için sabit süre seç. Pencereyi kapatmak sunucuyu silmez."
            )
        )
        page.addWidget(
            label(
                tr(
                    "Kredi koruması karttan çekimi garanti etmez. Spot fiyat tahminine %20 pay eklenir. Trafik ve vergi hariçtir."
                ),
                "warn",
                True,
            )
        )

    def profile(self):
        return list(fleet.CARDS)[self.gpu.currentIndex()], self.model.currentData()

    def reset_models(self, *_, select=None):
        gpu = list(fleet.CARDS)[self.gpu.currentIndex()]
        self.gpu2.setCurrentIndex(self.gpu.currentIndex())
        self.pref.setValue("gpu", self.gpu.currentText())
        self.model.blockSignals(True)
        self.model.clear()
        self.model2.clear()
        self.options = fleet.library(gpu)
        for k, v in self.options.items():
            self.model.addItem(v[0], k)
            self.model2.addItem(v[0], k)
        self.model.setCurrentIndex(
            max(0, self.model.findData(select or self.pref.value("model/" + gpu, "")))
        )
        self.model.blockSignals(False)
        self.scope.setCurrentIndex(2 if gpu in fleet.FRACTIONAL else 0)
        self.scope.setEnabled(gpu not in fleet.FRACTIONAL)
        self.rate.clear()
        self.scope_changed()
        self.selection()
        self.catalog.clear()
        self.presets()

    def presets(self):
        for k, (name, ctx, size, info) in self.options.items():
            item = QListWidgetItem(f"{name}     ·     {size}     ·     {ctx:,} token")
            item.setData(Qt.UserRole, k)
            self.catalog.addItem(item)
        self.catalogHint.setText(
            tr(
                "Hazır profiller ve kayıtlı modeller. Hugging Face bağlantısıyla yeni bir GGUF incele."
            )
        )

    def save_storage_mode(self, idx):
        mode = storage.MODES[idx]
        storage.set_mode(mode)
        if mode != "ephemeral":
            self.status.setText(
                tr(
                    "İlk kullanımda /storage prepare gerekli. Depo ücreti VM kapansa da sürer."
                )
            )
        else:
            self.status.setText(
                tr("Geçici disk seçildi. Oturum sonunda modeller silinir.")
            )
        self.selection()

    def selection(self, *_):
        gpu, key = self.profile()
        if not key:
            return
        self.model2.setCurrentIndex(self.model.currentIndex())
        self.pref.setValue("model/" + gpu, key)
        name, ctx, size, meta = self.options[key]
        self.pickModel.setText(self.short(self.pickModel, name, 245))
        self.pickModel.setToolTip(name)
        spec_d = self.tuning_dict(gpu, key)
        try:
            plan = fleet.plan_vram(spec_d)
            est = plan["estimate"]
            badge = (
                tr("Doğrulandı") if plan["support"] == "verified" else tr("Deneysel")
            )
            detail = tr(
                "{}   /   {} token   /   {} ({})   /   Tahmini VRAM {} / {} GiB",
                f"{size}",
                f"{plan['ctx']:,}",
                f"{plan['engine']}",
                f"{badge}",
                f"{est['total_vram_gib']}",
                f"{plan['gpu_vram_gib']}",
            )
            if not plan["fits"] and plan["suggestions"]:
                alt = " · ".join(s["label"] for s in plan["suggestions"][:2])
                detail += tr("\nVRAM aşıldı — Öneriler: {}", f"{alt}")
        except Exception:
            detail = f"{size}   /   {ctx:,} token   /   " + (
                "llama.cpp" if meta else "ExLlamaV3 + DFlash2"
            )
        self.details.setText(detail)
        self.details.setToolTip(meta[0] if meta else name)
        self.costLog.clear()
        if not self.active:
            self.gpu_out.clear()
        self.lastcost = None
        self.refresh()

    def highlight(self):
        item = self.catalog.currentItem()
        self.add.setEnabled(bool(item and item.data(Qt.UserRole)))

    def add_model(self):
        item = self.catalog.currentItem()
        if not item:
            return
        data = item.data(Qt.UserRole)
        if not data:
            return
        if isinstance(data, str):
            self.model.setCurrentIndex(self.model.findData(data))
        else:
            try:
                self.reset_models(select=fleet.register(data, self.profile()[0]))
            except Exception as e:
                self.catalogHint.setText(str(e))
                return
        self.switch(5)

    def lookup(self):
        try:
            name = repo(self.repo.text())
        except ValueError as e:
            self.catalogHint.setText(str(e))
            return
        if self.run("/hub-files " + name):
            self.catalogHint.setText(tr("Hugging Face dosya bilgileri alınıyor…"))

    def show_hub(self):
        self.catalog.clear()
        try:
            data = json.loads(self.metadata.toPlainText().splitlines()[-1])
            for path, engine, size, sha in data["files"]:
                info = (
                    [data["repo"], data["revision"], path, sha, size]
                    if engine == "llama.cpp"
                    else [data["repo"], data["revision"], path, sha, size, engine]
                )
                try:
                    fleet.custom(info, self.profile()[0])
                    ok = True
                except (ValueError, TypeError):
                    ok = False
                note = (
                    tr("Eklenebilir ({})", f"{engine}") if ok else tr("Yalnız inceleme")
                )
                item = QListWidgetItem(
                    f"{note}   ·   {size / 2**30:.2f} GiB   ·   {path}"
                    if size
                    else f"{note}   ·   {path}"
                )
                if ok:
                    item.setData(Qt.UserRole, info)
                item.setToolTip(path + " · " + engine)
                self.catalog.addItem(item)
            self.catalogHint.setText(
                tr(
                    "{} seçenek · Lisans {} · GGUF, EXL3, AWQ, GPTQ ve Safetensors desteklenir.",
                    f"{len(data['files'])}",
                    f"{data['license']}",
                )
            )
        except Exception:
            self.catalogHint.setText(self.metadata.toPlainText()[-220:])

    def short(self, w, text, width):
        return w.fontMetrics().elidedText(text, Qt.ElideMiddle, width)

    def scope_changed(self, *_):
        self.costLog.clear()
        if not self.active:
            self.gpu_out.clear()
        manual = self.scope.currentIndex() == 2
        self.rate.setEnabled(manual)
        self.rate.setPlaceholderText(tr("Tutar gir") if manual else "Google Spot")
        if not manual:
            self.rate.clear()
        self.refresh()

    def reset_currency(self, cur):
        self.rate.clear()
        self.reserve.setText("2000" if cur == "TRY" else "")
        self.costLog.clear()
        self.lastcost = None
        self.refresh()

    def states(self, *_):
        if not hasattr(self, "stopBtn"):
            return
        idle = not self.busy
        has = bool(self.active)
        can = idle and not has and bool(self.cfg)
        try:
            guard.amount(self.reserve.text())
            if self.scope.currentIndex() == 2:
                guard.amount(self.rate.text())
        except ValueError:
            can = False
        for w in (self.launchBtn, self.gpuCheck, self.costCheck):
            w.setEnabled(can)
        self.paidBtn.setEnabled(can and self.minutes.currentIndex() > 0)
        self.paidBtn.setToolTip(tr("Ücretli mod için sabit dakika seç."))
        self.cancelBtn.setEnabled(
            self.busy
            and self.command.startswith("cloud start ")
            and " auto " in self.command
        )
        self.ssh.setEnabled(idle and has and not self.connected)
        self.stopAfterBtn.setEnabled(has)
        self.stopBtn.setEnabled(idle and has)
        self.sessionBtn.setEnabled(idle)
        if self.connected:
            self.launchBtn.setEnabled(False)
            self.paidBtn.setEnabled(False)
        self.creditGo.setEnabled(idle and not has)
        for w in (
            self.model,
            self.model2,
            self.gpu,
            self.gpu2,
            self.minutes,
            self.currency,
            self.reserve,
            self.policy,
            self.scope,
            self.rate,
            self.add,
            self.use,
            self.project_id,
            self.zone,
        ):
            w.setEnabled(idle)
        self.scope.setEnabled(
            idle and self.profile()[0] not in fleet.FRACTIONAL and not has
        )
        if has:
            for w in (
                self.gpu2,
                self.model2,
                self.reserve,
                self.minutes,
                self.currency,
                self.policy,
            ):
                w.setEnabled(False)
        self.rate.setEnabled(idle and not has and self.scope.currentIndex() == 2)
        self.highlight() if idle else self.add.setEnabled(False)

    def setup_cloud(self, action):
        self.run(
            f"cloud {action} {self.project_id.text().strip()} {self.zone.text().strip()} {self.profile()[0]}"
        )

    def check_credit(self):
        self.switch(4)
        if self.cfg:
            self.run("cloud check")

    def do_preview(self):
        self.cloud_start(False, True)

    def tuning_dict(self, gpu, key):
        d = {"gpu": gpu, "model": key}
        if hasattr(self, "ctxCombo") and self.ctxCombo.currentIndex() > 0:
            d["ctx"] = int(self.ctxCombo.currentText())
        if hasattr(self, "kvCombo") and self.kvCombo.currentIndex() > 0:
            d["kv_cache"] = self.kvCombo.currentText()
        if hasattr(self, "specCombo") and self.specCombo.currentIndex() > 0:
            d["speculative"] = "ngram"
        return d

    def tuning_arg(self):
        parts = []
        if hasattr(self, "ctxCombo") and self.ctxCombo.currentIndex() > 0:
            parts.append("ctx:" + self.ctxCombo.currentText())
        if hasattr(self, "kvCombo") and self.kvCombo.currentIndex() > 0:
            parts.append("kv:" + self.kvCombo.currentText())
        if hasattr(self, "specCombo") and self.specCombo.currentIndex() > 0:
            parts.append("spec:ngram")
        return (" tune=" + ",".join(parts)) if parts else ""

    def cloud_start(self, paid, preview=False):
        try:
            d = cloud.config()
            if (self.project_id.text().strip(), self.zone.text().strip()) != (
                d["project"],
                d["zone"],
            ):
                raise ValueError(tr("Önce Google Cloud sayfasında yeni konumu bağla."))
            rate = ["auto", "local", None][self.scope.currentIndex()] or guard.amount(
                self.rate.text()
            )
            reserve = guard.amount(self.reserve.text())
        except Exception as e:
            self.status.setText(str(e))
            return
        mins = self.minutes.currentText() if self.minutes.currentIndex() else "0"
        if paid and mins == "0":
            return
        params = f"{mins} {self.currency.currentText()} {rate} {reserve}"
        profile = self.tuning_arg() + " profile=" + "/".join(self.profile())
        if preview:
            return self.run("cloud preview " + params + profile)
        policy = ["wait", "immediate", "estimate"][self.policy.currentIndex()]
        return self.run(
            f"cloud start {params} {policy}" + (" paid" if paid else "") + profile
        )

    def cancel_search(self):
        guard.cancel()
        self.gpu_out.appendPlainText(
            tr(
                "Yeni denemeler duracak. Gönderilen istek sonuçlanınca oturumu kontrol et."
            )
        )

    def save_safety_settings(self, *_):
        policy = ["wait", "immediate", "estimate"][self.policy.currentIndex()]
        saved = presence.save_settings(
            offline_minutes=self.offlineMinutes.value(), policy=policy
        )
        active = guard.current()
        if active and active.get("offline_minutes") != saved["offline_minutes"]:
            active["offline_minutes"] = saved["offline_minutes"]
            guard.write(active)

    def toggle_stop_after_task(self):
        if not guard.current():
            self.stopAfterBtn.setChecked(False)
            return
        armed = self.stopAfterBtn.isChecked()
        guard.arm_stop_after_task(armed)
        self.status.setText(
            tr("Görev tamamlanınca sunucu ve geçici disk otomatik silinecek.")
            if armed
            else tr("Görev sonrası otomatik silme iptal edildi.")
        )
        self.refresh()

    def recalc(self, *_):
        from decimal import Decimal

        amount, reserve, rate = [Decimal(str(s.value())) for s in self.cost]
        self.costInfo.setText(
            tr("Sıfır rezervle yalnızca hesaplama yapılabilir.")
            if not reserve
            else tr("Kullanılabilir tutar   ")
            + money(max(0, amount - reserve))
            + " "
            + self.currency.currentText()
        )
        if not rate or not amount:
            self.result.setText(tr("Bakiye ve saatlik tutarı gir"))
        elif amount <= reserve:
            self.result.setText(tr("Rezerv sonrası bakiye yok"))
        else:
            self.result.setText(span((amount - reserve) * 60 / rate))

    def load_cost(self):
        b = self.balance
        p = self.preview
        d = self.active or {}
        same = d.get("currency") == self.currency.currentText()
        for spin, val in zip(
            self.cost,
            [
                b.get("balance", 0),
                d["reserve"] if same else p.get("reserve", self.reserve.text()),
                d["rate"] if same else p.get("rate", 0),
            ],
        ):
            try:
                spin.setValue(float(str(val).replace(",", ".")))
            except ValueError:
                spin.setValue(0)
        self.recalc()

    def refresh(self):
        code = reload_language()
        if code != self.language_code:
            self.update_language(code)
        presence.touch_client(self.client_id, "desktop")
        if self.root and self.root.is_dir():
            store = Store(self.root)
            try:
                self.mode.setCurrentText(store.mode())
            finally:
                store.close()
        try:
            self.cfg = cloud.config()
        except Exception:
            self.cfg = {}
        try:
            self.active = guard.current()
        except Exception:
            self.active = {"name": tr("Kayıt okunamadı")}
        gpu, key = self.profile()
        if not key:
            return
        self.balance = b = cache("balance.json", self.cfg)
        p = cache(
            f"preview-{gpu}-{key}-{self.currency.currentText()}.json", self.cfg
        ) or cache("preview.json", self.cfg)
        if p and (p.get("gpu"), p.get("model"), p.get("currency")) != (
            gpu,
            key,
            self.currency.currentText(),
        ):
            p = {}
        source = ["auto", "local", self.rate.text().replace(",", ".")][
            self.scope.currentIndex()
        ]
        if p and (
            p.get("source") != source
            or p.get("reserve") != self.reserve.text().replace(",", ".")
            or (source != "auto" and p.get("location") != self.cfg.get("zone"))
        ):
            p = {}
        if p and not b:
            p = {}
        self.preview = p
        self.account.setText(
            self.short(
                self.account, self.cfg.get("user", tr("Google ile bağlantı kur")), 315
            )
        )
        self.account.setToolTip(self.cfg.get("user", ""))
        self.credit.setToolTip(
            tr("Son bilinen bakiye. Başlatma sırasında canlı kontrol edilir.")
        )
        self.credit.setText((money(b["balance"]) + " " + b["currency"]) if b else "—")
        self.creditTime.setText(
            (tr("Son okuma  ") + stamp(b["checked"])) if b else tr("Henüz okunmadı")
        )
        self.billingText.setText(
            (
                "Welcome Credit   ·   "
                + self.credit.text()
                + tr("\nBitiş   ")
                + time.strftime("%d.%m.%Y", time.gmtime(b["expires"]))
            )
            if b
            else tr("Welcome Credit doğrulaması")
        )
        self.creditGo.setText(tr("Bakiyeyi yenile") if self.cfg else tr("Hesabı bağla"))
        self.pickModel.setToolTip(self.model.currentText() + tr(" · Sonraki oturum"))
        self.machine.setText(
            self.gpu.currentText() + tr("   ·   Başlat")
            if not self.active
            else tr("GPU oturumu")
        )
        desc = self.gpu.currentText() + "   /   " + self.model.currentText()
        self.sessionText.setText(
            tr("Yeni Spot oturumu")
            if not self.active
            else tr("Oturum kaydı okunamadı. Durumu kontrol et.")
        )
        self.estimate.setText(
            tr("Önce Google Cloud hesabını bağla.")
            if not self.cfg
            else (
                tr("Paylaşımlı GPU için bağlı konumda saatlik tutarı elle gir.")
                if gpu in fleet.FRACTIONAL
                else tr("Güncel maliyeti görmek için Fiyat ve süre seç.")
            )
        )
        self.capInfo.setText(tr("Otomatik süre için canlı fiyatı getir."))
        if p:
            self.estimate.setText(
                tr(
                    "Son okuma   ·   {}   ·   {} {}/sa   ·   {}   ·   {}",
                    f"{p['location']}",
                    f"{money(p['rate'])}",
                    f"{p['currency']}",
                    f"{span(p['cap'])}",
                    f"{stamp(p['checked'])}",
                )
            )
            self.capInfo.setText(self.estimate.text())
        self.costSource.setText(
            self.short(self.costSource, desc, 560)
            + "   ·   "
            + self.currency.currentText()
        )
        if b and b["currency"] != self.currency.currentText():
            self.balance = {}
            self.estimate.setText(
                tr("Bakiye birimi ")
                + b["currency"]
                + tr(". GPU ekranından bu birimi seç.")
            )
            self.capInfo.setText(self.estimate.text())
        if p and not self.active and self.scope.currentIndex() != 2:
            self.rate.setPlaceholderText(money(p["rate"]))
        elif self.scope.currentIndex() != 2:
            self.rate.setPlaceholderText("Google Spot")
        if self.active and "end" in self.active:
            d = self.active
            guard.record_heartbeat(d["sid"])
            left = guard.duration(d, time.time())
            amount = max(0, time.time() - d["start"]) * float(d["rate"]) / 3600
            actual = fleet.card(d)[0] + " · " + d.get("model", "maya")
            try:
                monitor = json.loads((HOME / "monitor.json").read_text(encoding="utf8"))
                if monitor["sid"] != d["sid"] or time.time() - monitor["checked"] > 150:
                    monitor = {}
            except (OSError, KeyError, ValueError):
                monitor = {}
            phase = monitor.get("status", tr("Durum doğrulanmadı"))
            if monitor.get("missing"):
                phase += tr(" · fiyat veya kredi okunamadı")
            if d.get("background"):
                phase += tr(" · arka plan")
            armed = guard.stop_after_task_armed(d)
            if armed:
                phase += tr(" · görev bitince sil")
            self.stopAfterBtn.blockSignals(True)
            self.stopAfterBtn.setChecked(armed)
            self.stopAfterBtn.blockSignals(False)
            rate = monitor.get("rate", d["rate"])
            offline_m = d.get("offline_minutes", self.offlineMinutes.value())
            self.machine.setText(fleet.card(d)[0] + "   ·   " + span(left // 60))
            self.sessionText.setText(phase + "   /   " + actual + "   /   " + d["zone"])
            self.estimate.setText(
                tr(
                    "Kalan üst sınır  {}   ·   Bağlantı {} dk   ·   Tahmini gider  {} {}   ·   {} {}/sa",
                    f"{span(left // 60)}",
                    f"{offline_m}",
                    f"{money(amount)}",
                    f"{d['currency']}",
                    f"{rate}",
                    f"{d['currency']}",
                )
            )
            self.costSource.setText(self.sessionText.text())
            self.capInfo.setText(self.estimate.text())
            self.pickModel.setText(self.short(self.pickModel, actual, 235))
        else:
            self.stopAfterBtn.blockSignals(True)
            self.stopAfterBtn.setChecked(False)
            self.stopAfterBtn.blockSignals(False)
        if self.connected:
            self.pickModel.setText(self.short(self.pickModel, self.connected, 245))
        elif not self.active:
            self.pickModel.setText(
                self.short(self.pickModel, self.model.currentText(), 245)
            )
        signature = (
            gpu,
            key,
            b.get("checked"),
            p.get("checked"),
            self.currency.currentText(),
            (self.active or {}).get("name"),
        )
        if signature != self.lastcost:
            self.lastcost = signature
            self.load_cost()
        self.sync_daemon()
        self.states()

    def sync_daemon(self):
        if not self.root or self.daemon_task_id or self.busy:
            return
        d_client = daemon.connect_if_running()
        if not d_client:
            return
        try:
            active_task = d_client.active(self.root)
        except Exception:
            return
        if not active_task:
            self.takeoverBtn.hide()
            return
        self.daemon_task_id = active_task["id"]
        self.daemon_owner = active_task["owner_client"]
        self.daemon_seq = 0
        self.daemon_answered.clear()
        self.target = self.out
        self.owner = 0
        self.command = active_task["command"]
        self.chatStack.setCurrentIndex(1)
        self.out.appendPlainText(
            tr("G4 · Canlı görev izleniyor ({})", f"{active_task['command']}")
        )
        self.takeoverBtn.setVisible(self.daemon_owner != self.client_id)
        self.statuses[0] = tr("Canlı izleniyor…")
        if self.index == 0:
            self.status.setText(self.statuses[0])
        self.daemonTimer.start(200)

    def takeover_task(self):
        if not self.daemon_task_id:
            return
        d_client = daemon.connect_if_running()
        if not d_client:
            return
        res = d_client.takeover(self.daemon_task_id, self.client_id)
        if not res.get("ok"):
            self.status.setText(res.get("error", tr("Görev devralınamadı.")))
            return
        self.daemon_owner = self.client_id
        self.busy = True
        self.takeoverBtn.hide()
        self.statuses[0] = tr("Çalışıyor (devralındı)…")
        self.status.setText(self.statuses[0])
        self.out.appendPlainText(tr("G4 · Görev kontrolü masaüstüne devralındı."))
        self.states()

    def poll_daemon(self):
        if not self.daemon_task_id:
            self.daemonTimer.stop()
            return
        d_client = daemon.connect_if_running()
        if not d_client:
            self.daemonTimer.stop()
            self.daemon_task_id = None
            self.takeoverBtn.hide()
            if self.busy:
                self.finished(1)
            return
        try:
            resp = d_client.events(self.daemon_task_id, after_seq=self.daemon_seq)
        except Exception:
            return
        if not resp.get("ok"):
            return
        task = resp.get("task") or {}
        done_code = None
        for ev in resp.get("events", []):
            self.daemon_seq = max(self.daemon_seq, ev["seq"])
            kind = ev["kind"]
            payload = ev["payload"]
            if kind == "output":
                self.out.appendPlainText(payload.get("text", ""))
            elif kind == "owner":
                new_owner = payload.get("owner")
                self.daemon_owner = new_owner
                if new_owner != self.client_id:
                    self.takeoverBtn.show()
                    self.out.appendPlainText(
                        tr(
                            "G4 · Görev başka bir arayüz tarafından devralındı (salt okunur izleme)."
                        )
                    )
                    if self.busy:
                        self.busy = False
                        self.wave.thinking = False
                        for w in (self.choose, self.mode, self.send):
                            w.setEnabled(True)
                        self.statuses[0] = tr("Başka arayüzde çalışıyor (salt okunur)")
                        self.status.setText(self.statuses[self.index])
                        self.states()
                else:
                    self.takeoverBtn.hide()
            elif kind == "done":
                done_code = int(payload.get("exit_code", 0))
        pending = task.get("pending_prompt")
        if (
            pending
            and self.daemon_owner == self.client_id
            and pending["prompt_id"] not in self.daemon_answered
        ):
            self.daemonTimer.stop()
            reply, ok = QInputDialog.getText(
                self, tr("GCodeUltra · Onay"), str(pending["message"])
            )
            res = d_client.reply(
                self.daemon_task_id,
                self.client_id,
                pending["prompt_id"],
                reply if ok else "H",
            )
            if res.get("ok"):
                self.daemon_answered.add(pending["prompt_id"])
            if self.daemon_task_id:
                self.daemonTimer.start(200)
        if done_code is not None or task.get("status") in (
            "completed",
            "failed",
            "cancelled",
            "interrupted",
        ):
            code = (
                done_code if done_code is not None else int(task.get("exit_code") or 0)
            )
            self.daemonTimer.stop()
            self.daemon_task_id = None
            self.daemon_owner = None
            self.takeoverBtn.hide()
            if self.busy:
                self.finished(code)
            else:
                self.statuses[0] = (
                    tr("Tamamlandı") if code == 0 else tr("İşlem tamamlanamadı")
                )
                self.status.setText(self.statuses[self.index])
                self.refresh()

    def switch(self, index):
        self.index = index
        self.stack.setCurrentIndex(index)
        for i, b in enumerate(self.nav):
            b.setChecked(i == index)
        self.title.setText(self.titles[index])
        self.status.setText(self.statuses[index])
        if index == 1 and self.root and not self.busy:
            self.run("/resume")

    def pick(self):
        folder = QFileDialog.getExistingDirectory(
            self, tr("Proje klasörü seç"), str(self.root or Path.home())
        )
        if folder:
            self.open_project(folder)

    def open_project(self, folder):
        self.root = Path(folder).resolve()
        self.pref.setValue("project", str(self.root))
        self.choose.setText(self.short(self.choose, self.root.name, 126))
        self.choose.setToolTip(str(self.root))
        self.path.setText(self.short(self.path, str(self.root), 375))
        self.path.setToolTip(str(self.root))
        self.history.clear()
        self.sid.clear()
        self.out.clear()
        self.chatStack.setCurrentIndex(0)
        self.statuses[0] = self.statuses[1] = ""
        self.status.setText(self.statuses[self.index])
        self.hint.setText(tr("Bir görev yaz veya projeyi yerel olarak tara."))
        self.refresh()
        if self.index == 1:
            self.run("/resume")

    def shortcut(self, cmd):
        if cmd.endswith(" "):
            self.line.setPlainText(cmd)
            self.line.moveCursor(QTextCursor.End)
            self.line.setFocus()
        else:
            self.run(cmd)

    def resume(self):
        if self.sid.text().strip():
            self.run("/resume " + self.sid.text().strip())

    def submit(self):
        text = self.line.toPlainText().strip()
        if text and self.run(text):
            self.line.clear()

    def probed(self, *_):
        result = bytes(self.probe.readAllStandardOutput()).decode("utf8", "replace")
        self.connected = (
            result.replace("G4 aktif · ", "G4 active · ", 1)
            .partition("G4 active · ")[2]
            .strip()
        )
        self.link.setText(
            tr("Model bağlı") if self.connected else tr("Tünel çevrimdışı")
        )
        self.link.setToolTip(
            self.connected or tr("GPU yönetiminden SSH bağlantısı kur")
        )
        if self.connected:
            self.pickModel.setText(self.short(self.pickModel, self.connected, 248))
            self.hint.setText(tr("Model hazır. Projen için bir görev yaz."))
        elif self.root:
            self.hint.setText(tr("Yerel tarama hazır. Ajan için GPU tünelini bağla."))
        self.states()

    def run(self, cmd):
        if self.busy:
            self.status.setText(tr("Önce çalışan komutun bitmesini bekle."))
            return False
        if not self.root and not cmd.startswith(("/model ", "/hub-files ", "cloud ")):
            self.pick()
            if not self.root:
                return False
        if (
            self.index == 0
            and not self.connected
            and not cmd.startswith(
                (
                    "/scan",
                    "/language",
                    "/help",
                    "/new",
                    "/resume",
                    "/history",
                    "/auto",
                    "/manual",
                    "/handsfree",
                    "/undo",
                    "/model",
                    "/vram",
                    "/matrix",
                    "/storage",
                    "/memory",
                    "/cmd",
                    "/todo",
                    "/git",
                    "/mcp",
                    "/cloud",
                    "/status",
                    "cloud ",
                )
            )
        ):
            self.status.setText(
                tr(
                    "Model bağlı değil. Taslağın burada kalacak. GPU yönetiminden SSH bağlantısı kur."
                )
            )
            return False
        self.command = cmd
        self.busy = True
        self.owner = self.index
        self.target = [
            self.out,
            self.history,
            self.metadata,
            self.costLog,
            self.cloud_out,
            self.gpu_out,
        ][self.owner]
        if self.target == self.out:
            self.chatStack.setCurrentIndex(1)
            command = cmd.split(maxsplit=1)[0]
            self.wave.thinking = command in (
                "/agent",
                "/go",
                "/plan",
                "/review",
                "/grill-me",
                "/chat",
                "/web",
                "/continue",
            ) or (
                not command.startswith("/")
                and command not in ("scan", "status", "cloud")
            )
        else:
            self.target.clear()
        if self.target == self.out:
            self.target.appendPlainText("› " + cmd)
        self.draft = cmd
        self.buffer = b""
        self.statuses[self.owner] = tr("Çalışıyor…")
        self.status.setText(tr("Çalışıyor…"))
        for w in (self.choose, self.mode, self.send):
            w.setEnabled(False)
        self.states()
        first = cmd.split(maxsplit=1)[0]
        use_daemon = (
            sys.argv[1:] != ["--self-test"]
            and self.owner == 0
            and self.root is not None
            and first
            not in (
                "/language",
                "/scan",
                "scan",
                "/help",
                "help",
                "/new",
                "/resume",
                "/history",
                "/auto",
                "/manual",
                "/handsfree",
                "/status",
                "status",
                "/cloud",
                "cloud",
                "/model",
                "/hub-files",
            )
        )
        if use_daemon:
            try:
                d_client = daemon.ensure_daemon()
                res = d_client.submit(self.root, cmd, self.client_id)
                if not res.get("ok"):
                    self.target.appendPlainText(
                        tr("Hata: ") + res.get("error", tr("Görev başlatılamadı."))
                    )
                    self.finished(1)
                    return False
                self.daemon_task_id = res["task"]["id"]
                self.daemon_owner = self.client_id
                self.daemon_seq = 0
                self.daemon_answered.clear()
                self.takeoverBtn.hide()
                self.daemonTimer.start(200)
                return True
            except Exception:
                pass
        import secrets

        self.marker = "GCU_INPUT_" + secrets.token_hex(16) + " "
        self.startproc(self.proc, ["--worker", str(self.root or Path.home())])
        self.proc.write((json.dumps([self.marker, cmd]) + "\n").encode())
        return True

    def finished(self, code, *_):
        if not self.busy:
            return
        self.consume()
        if self.buffer:
            self.target.appendPlainText(self.buffer.decode("utf8", "replace"))
        self.busy = False
        self.wave.thinking = False
        self.statuses[self.owner] = (
            tr("Tamamlandı") if code == 0 else tr("İşlem tamamlanamadı")
        )
        self.status.setText(self.statuses[self.index])
        for w in (self.choose, self.mode, self.send):
            w.setEnabled(True)
        if self.command.startswith("/hub-files "):
            self.show_hub()
        if self.owner == 0 and code and not self.line.toPlainText():
            self.line.setPlainText(self.draft)
        if self.command.startswith("cloud preview"):
            self.lastcost = None
        self.refresh()
        if self.command in ("cloud connect", "cloud stop"):
            self.check()
        if not code and self.command == "cloud connect":
            self.switch(0)
        if not code and self.command == "/new":
            self.out.clear()
            self.chatStack.setCurrentIndex(0)
            self.switch(0)
        if not code and self.owner == 1 and self.command.startswith("/resume "):
            self.switch(0)
            self.out.clear()
            self.run("/history")
        if self.close_after_task:
            if not guard.current():
                self.close_after_task = False
                self.close()
            elif guard.stop_after_task_armed() and self.command != "cloud stop-auto":
                self.switch(5)
                self.run("cloud stop-auto")

    def startproc(self, proc, args):
        frozen = getattr(sys, "frozen", False)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        proc.setProcessEnvironment(env)
        if frozen:
            proc.start(str(Path(sys.executable).with_name("gcu.exe")), args)
        else:
            proc.start(
                sys.executable,
                [
                    "-u",
                    "-X",
                    "utf8",
                    str(Path(__file__).resolve().parents[2] / "cli_entry.py"),
                    *args,
                ],
            )

    def check(self):
        if self.probe.state() == QProcess.NotRunning:
            self.startproc(self.probe, ["status"])

    def consume(self):
        self.buffer += bytes(self.proc.readAllStandardOutput())
        while b"\n" in self.buffer:
            raw, self.buffer = self.buffer.split(b"\n", 1)
            line = raw.decode("utf8", "replace").rstrip("\r")
            if line.startswith(self.marker):
                try:
                    msg = json.loads(line[len(self.marker) :])
                except ValueError:
                    continue
                reply, ok = QInputDialog.getText(
                    self, tr("GCodeUltra · Onay"), str(msg)
                )
                self.proc.write(((reply if ok else "H") + "\n").encode("utf8"))
            else:
                self.target.appendPlainText(line)

    def failure(self, error):
        if error == QProcess.FailedToStart:
            self.target.appendPlainText(tr("gcu çalıştırılamadı."))
            self.finished(1)

    def closeEvent(self, event):
        running = self.proc.state() != QProcess.NotRunning
        from .core import HOME

        has_session = sys.argv[1:] != ["--self-test"] and (HOME / "active.bin").exists()
        last_window = presence.is_last_client(self.client_id)
        if has_session and last_window:
            dialog = QMessageBox(self)
            dialog.setWindowTitle(tr("GCodeUltra · Bulut oturumu"))
            dialog.setText(
                tr(
                    "Açık GPU oturumu var ve bu son GCU penceresi. Ne yapmak istersiniz?"
                )
            )
            stop = dialog.addButton(tr("Sunucuyu hemen kapat"), QMessageBox.AcceptRole)
            after = dialog.addButton(tr("Görev bitince kapat"), QMessageBox.ActionRole)
            keep = dialog.addButton(
                tr("Arka planda bırak"), QMessageBox.DestructiveRole
            )
            dialog.addButton(tr("İptal"), QMessageBox.RejectRole)
            dialog.setDefaultButton(stop)
            dialog.exec()
            clicked = dialog.clickedButton()
            if clicked == stop:
                event.ignore()
                if running:
                    QMessageBox.information(
                        self,
                        "GCodeUltra",
                        tr(
                            "Önce çalışan komutun bitmesini bekleyin veya 'Görev bitince kapat' seçin."
                        ),
                    )
                    return
                self.switch(5)
                self.run("cloud stop")
                return
            if clicked == after:
                guard.arm_stop_after_task(True)
                self.refresh()
                if running:
                    self.close_after_task = True
                    self.status.setText(
                        tr("Görev tamamlanınca sunucu silinip pencere kapatılacak.")
                    )
                    event.ignore()
                    return
            elif clicked == keep:
                if running:
                    QMessageBox.information(
                        self,
                        "GCodeUltra",
                        tr("Önce çalışan komutun tamamlanmasını bekleyin."),
                    )
                    event.ignore()
                    return
                try:
                    guard.set_background(True)
                except RuntimeError:
                    pass
            else:
                event.ignore()
                return
        elif running:
            QMessageBox.information(
                self, "GCodeUltra", tr("Önce çalışan komutun tamamlanmasını bekleyin.")
            )
            event.ignore()
            return
        self.daemonTimer.stop()
        presence.unregister_client(self.client_id)
        if self.probe.state() != QProcess.NotRunning:
            self.probe.kill()
            self.probe.waitForFinished(1200)
        event.accept()


def launch():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    if sys.argv[1:] == ["--self-test"]:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            os.environ["LOCALAPPDATA"] = tmp
            root = Path(tmp) / "Deneme"
            root.mkdir()
            (root / "demo.py").write_text("print(1)")
            w = Window(root)
            w.setAttribute(Qt.WA_DontShowOnScreen)
            w.show()

            def check_scan(code, *_):
                ok = code == 0 and any(
                    v in w.out.toPlainText() for v in ("1 dosya", "1 file")
                )
                QTimer.singleShot(0, lambda: app.exit(0 if ok else 1))

            w.proc.finished.connect(check_scan)
            QTimer.singleShot(20000, lambda: app.exit(2))
            w.run("/scan")
            result = app.exec()
            if w.proc.state() != QProcess.NotRunning:
                w.proc.kill()
                w.proc.waitForFinished(1000)
            w.close()
            return result
    window = Window(
        sys.argv[1] if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir() else None
    )
    window.show()
    return app.exec()
