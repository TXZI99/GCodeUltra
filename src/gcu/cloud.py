"""Windows Cloud SDK onboarding and explicit, project-bound provisioning."""
from .i18n import tr

import os, re, json, subprocess as sp, tempfile, urllib.request
from pathlib import Path
from . import credits
from .core import HOME

STATE = HOME / "google.json"
SSH = Path(os.environ["SystemRoot"]) / "System32/OpenSSH"
ZONE = "us-central1-b"


def valid_project(value):
    if not re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", value):
        raise ValueError(tr('Proje kimliği 6–30 küçük harf, rakam ve tire içermeli.'))
    return value


def valid_zone(value):
    if not re.fullmatch("[a-z]+-[a-z]+[0-9]+-[a-z]", value):
        raise ValueError(tr('Örnek konum: us-central1-b'))
    return value


def save(path, value):
    HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, dir=HOME, encoding="utf8"
    ) as f:
        json.dump(value, f)
    os.replace(f.name, path)


def config():
    if not STATE.is_file():
        raise RuntimeError(tr('Önce gcu cloud setup PROJE KONUM çalıştırın.'))
    d = json.loads(STATE.read_text(encoding="utf8"))
    valid_project(d["project"])
    valid_zone(d["zone"])
    credits.account(d["billing"])
    return d


def sdk():
    for key in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles"):
        if not os.environ.get(key):
            continue
        exe = Path(os.environ[key]) / "Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
        if exe.is_file():
            return exe
    raise FileNotFoundError(tr('Google Cloud CLI bulunamadı. gcu cloud login ile kurun.'))


def gc(*args, raw=False, timeout=90):
    if any(not re.fullmatch(r"[-A-Za-z0-9_./:@=+,]+", a) for a in args):
        raise ValueError(tr('Geçersiz SDK bağımsız değişkeni.'))
    exe = sdk()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            ("PYTHON", "CLOUDSDK_", "GOOGLE_APPLICATION_CREDENTIALS")
        )
    }
    env.update(
        CLOUDSDK_CORE_DISABLE_PROMPTS="1",
        CLOUDSDK_CORE_DISABLE_USAGE_REPORTING="1",
        CLOUDSDK_COMPONENT_MANAGER_DISABLE_UPDATE_CHECK="1",
        PYTHONIOENCODING="utf-8",
    )
    proc = sp.run(
        [str(exe), *args, "--quiet", *([] if raw else ["--format=json"])],
        env=env,
        cwd=exe.parent,
        stdin=sp.DEVNULL,
        capture_output=True,
        timeout=timeout,
        creationflags=sp.CREATE_NO_WINDOW,
    )
    if proc.returncode:
        err = proc.stderr.decode("utf8", "replace")
        codes = re.findall(
            r"\b(?:PERMISSION_DENIED|NOT_FOUND|SERVICE_DISABLED|ALREADY_EXISTS|UNAUTHENTICATED|RESOURCE_EXHAUSTED|INVALID_ARGUMENT)\b",
            err,
        )
        raise RuntimeError(
            tr('Google Cloud işlemi başarısız: ')
            + " ".join(args[:2])
            + " · "
            + (codes[0] if codes else tr('Girişi ve izinleri kontrol edin.'))
        )
    text = proc.stdout.decode("utf8", "replace").strip()
    return text if raw else (json.loads(text) if text else {})


def install_sdk(ui):
    try:
        return sdk()
    except FileNotFoundError:
        pass
    confirm(
        ui,
        tr('Google Cloud CLI indirilecek. Google imzası doğrulandıktan sonra Windows kurulum sihirbazı açılacak.'),
        "KUR",
    )
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "GoogleCloudSDKInstaller.exe"
        urllib.request.urlretrieve(
            "https://dl.google.com/dl/cloudsdk/channels/rapid/GoogleCloudSDKInstaller.exe",
            file,
        )
        ps = (
            Path(os.environ["SystemRoot"])
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        cmd = "$s=Get-AuthenticodeSignature -LiteralPath $env:GCU_SETUP; if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch '(^|, )O=Google LLC(,|$)'){exit 1}"
        sp.run(
            [str(ps), "-NoProfile", "-NonInteractive", "-Command", cmd],
            env=dict(os.environ, GCU_SETUP=str(file)),
            check=True,
            creationflags=sp.CREATE_NO_WINDOW,
        )
        sp.run([str(file)], check=True)
    return sdk()


def confirm(ui, message, word):
    if ui.get_input(message + tr(' Devam etmek için ') + word + tr(' yazın.')) != word:
        raise RuntimeError(tr('İptal edildi.'))


def active():
    people = gc("auth", "list", "--filter=status:ACTIVE")
    if len(people) != 1:
        raise RuntimeError(tr('Google hesabınıza giriş yapın.'))
    return people[0]["account"]


def billing(project):
    info = gc("billing", "projects", "describe", valid_project(project))
    if not info.get("billingEnabled"):
        return ""
    return credits.account(info["billingAccountName"].removeprefix("billingAccounts/"))


def verify(d):
    if active() != d["user"] or billing(d["project"]) != d["billing"]:
        raise RuntimeError(
            tr('Kullanıcı veya fatura hesabı değişti. Kurulumu yeniden yapın.')
        )


def inspect_zone(project, zone, kind="g4-standard-48"):
    flag = "--project=" + valid_project(project)
    valid_zone(zone)
    machine = gc("compute", "machine-types", "describe", kind, "--zone=" + zone, flag)
    if machine.get("name") != kind:
        raise RuntimeError(tr('Bu konumda makine tipi doğrulanamadı.'))
    region = gc("compute", "regions", "describe", zone.rsplit("-", 1)[0], flag)
    quotas = [
        q
        for q in region.get("quotas", [])
        if kind == "g4-standard-48"
        and "6000" in q["metric"]
        and "PREEMPTIBLE" in q["metric"]
    ]
    print(kind + " · " + zone + tr(' · Makine tipi doğrulandı. Anlık stok garantisi yok.'))
    if not quotas:
        print(tr('Spot GPU kotası bölge yanıtında bulunamadı. Kota doğrulanmadı.'))
    for q in quotas:
        print(q["metric"], q["usage"], "/", q["limit"])
        if q["limit"] - q["usage"] < 1:
            raise RuntimeError(tr('Spot GPU kotası yetersiz.'))
    if not all((SSH / f).is_file() for f in ("ssh.exe", "ssh-keygen.exe")):
        raise RuntimeError(tr('Windows OpenSSH Client gerekli.'))


def setup(ui, project, zone, create=False, kind="g4-standard-48"):
    valid_zone(zone)
    valid_project(project)
    user = active()
    print(tr('Etkin hesap:'), user, tr("· Proje:"), project)
    if create:
        confirm(ui, tr('Yeni proje oluşturulacak: ') + project, "OLUSTUR")
        gc("projects", "create", project, timeout=180)
    detail = gc("projects", "describe", project)
    if (
        detail.get("projectId") != project
        or detail.get("lifecycleState", detail.get("state")) != "ACTIVE"
    ):
        raise RuntimeError(tr('Proje etkin değil.'))
    bill = billing(project)
    if not bill:
        available = [r for r in gc("billing", "accounts", "list") if r.get("open")]
        if not available:
            raise RuntimeError(
                tr('Açık fatura hesabı bulunamadı. Google Cloud Console üzerinden hesap doğrulaması gerekli.')
            )
        for i, r in enumerate(available, 1):
            print(i, r["displayName"], r["name"])
        n = ui.get_input(tr('Fatura hesabının sıra numarası'))
        if not n.isdigit() or not 1 <= int(n) <= len(available):
            raise ValueError(tr('Geçersiz seçim.'))
        bill = credits.account(
            available[int(n) - 1]["name"].removeprefix("billingAccounts/")
        )
        confirm(
            ui,
            tr('{} projesi {} hesabına bağlanacak. Mevcut kaynaklar ücret oluşturabilir.', f'{project}', f'{bill}'),
            "BAGLA",
        )
        gc("billing", "projects", "link", project, "--billing-account=" + bill)
        if billing(project) != bill:
            raise RuntimeError(tr('Fatura bağlantısı doğrulanamadı.'))
    flag = "--project=" + project

    def enabled():
        return any(
            r.get("config", {}).get("name") == "compute.googleapis.com"
            or r.get("name", "").endswith("/compute.googleapis.com")
            for r in gc("services", "list", "--enabled", flag)
        )

    if not enabled():
        confirm(ui, tr('Compute Engine API etkinleştirilecek: ') + project, "ETKINLESTIR")
        gc("services", "enable", "compute.googleapis.com", flag, timeout=240)
        if not enabled():
            raise RuntimeError(tr('API henüz etkin görünmüyor. Kurulumu tekrar deneyin.'))
    inspect_zone(project, zone, kind)
    d = dict(user=user, project=project, billing=bill, zone=zone)
    verify(d)
    save(STATE, d)
    print(
        tr('Proje, fatura ve API doğrulandı. Kaynak açılmadı. Sonraki adım: gcu cloud credit')
    )
    return d


def command(ui, task):
    args = task.split()
    action = args.pop(0) if args else "status"
    if action == "login":
        install_sdk(ui)
        print(tr('Tarayıcıda Google girişini tamamlayın.'), flush=True)
        gc("auth", "login", raw=True, timeout=360)
        action = "projects"
    if action == "projects":
        print(tr('Google hesabı:'), active())
        for r in gc("projects", "list"):
            print(r["projectId"], r.get("name", ""))
        return
    from .fleet import CARDS

    kind = "g4-standard-48"
    if (action in ("setup", "create") and len(args) == 3) or (
        action == "status" and args
    ):
        kind = CARDS[args.pop()][1]
    if action in ("setup", "create"):
        if not 1 <= len(args) <= 2:
            raise ValueError(tr('gcu cloud setup PROJE us-central1-b'))
        return setup(
            ui, args[0], args[1] if len(args) > 1 else ZONE, action == "create", kind
        )
    if action in (
        "cancel",
        "preview",
        "start",
        "stop",
        "stop-auto",
        "stop-after-task",
        "background",
        "settings",
        "watch",
        "session",
        "connect",
    ):
        from . import guard

        return guard.command(ui, action, args)
    d = config()
    print(d["project"], "·", d["zone"], "·", d["billing"])
    verify(d)
    if action in ("credit", "check"):
        print(
            tr('Yalnız Welcome credit okunacak. Gerekirse ayrı Chrome penceresinde oturum açın.'),
            flush=True,
        )
        from . import guard

        with guard.lock():
            if guard.current():
                raise RuntimeError(
                    tr('İzleme açıkken son kontrol için gcu cloud session kullanın.')
                )
            c = credits.read(d["billing"], d["project"], interactive=action == "credit")
        print(
            "Welcome credit:",
            c.balance,
            c.currency,
            tr('· Kapsam ve ücret riski ayrıca değerlendirilmelidir.'),
        )
    elif action == "status":
        inspect_zone(d["project"], d["zone"], kind)
    else:
        raise ValueError(
            "cloud login | projects | setup | create | status | credit | check | preview | start | cancel | session | connect | stop | stop-after-task | background | settings"
        )
