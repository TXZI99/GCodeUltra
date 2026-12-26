"""Guard only VMs created by this installation. No discovery-based deletion."""

from .i18n import tr, reload_language

import json, os, time, sys, uuid, subprocess as sp, urllib.request, urllib.error, ipaddress
import re, socket, contextlib, msvcrt
from decimal import Decimal as D
from . import cloud as g, credits, pricing, presence, storage
from .core import HOME, protected_minutes, expired_reason
from .agent import encode, decode
from . import fleet, cache

ACTIVE = HOME / "active.bin"
LOG = HOME / "guard.log"
LEDGER = HOME / "holds.json"
HEARTBEAT = HOME / "heartbeat.json"
STOP_AFTER_TASK = HOME / "stop-after-task.json"
MAX = 120 * 24 * 60  # Compute Engine maxRunDuration, in minutes


def write(v):
    tmp = ACTIVE.with_suffix("." + uuid.uuid4().hex)
    tmp.write_bytes(encode(v))
    os.replace(tmp, ACTIVE)


def current():
    return decode(ACTIVE.read_bytes()) if ACTIVE.exists() else None


@contextlib.contextmanager
def lock():
    HOME.mkdir(parents=True, exist_ok=True)
    with (HOME / "cloud.lock").open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError(tr("Başka bir bulut işlemi sürüyor."))
        yield


def amount(text):
    if (
        not re.fullmatch(r"[0-9]{1,8}(?:[.,][0-9]{1,2})?", text)
        or D(text.replace(",", ".")) <= 0
    ):
        raise ValueError(tr("Pozitif tutar girin, binlik ayırıcı kullanmayın."))
    return D(text.replace(",", "."))


def holds(d, now):
    rows = json.loads(LEDGER.read_text()) if LEDGER.exists() else []
    return [r for r in rows if r["until"] > now]


def ceiling(d, c, now, rows):
    reserved = sum(
        D(r["cost"])
        for r in rows
        if r["bill"] == d["billing"]
        and r["currency"] == d["currency"]
        and r["until"] > now
        and r["name"] != d.get("name")
    )
    return min(
        MAX,
        protected_minutes(
            c,
            d["billing"],
            d["project"],
            d["currency"],
            D(d["reserve"]) + reserved,
            D(d["rate"]),
            now,
            max_age=300,
        ),
    )


def duration(d, now):
    return max(0, int(d["end"] - now))


def labels(d):
    return {
        "launcher": "gcodeultra-v2",
        "session": d["sid"],
        "guard": "credit" if d["protected"] else "paid",
    }


def watchdog_script(script, offline_minutes):
    minutes = presence.validate_offline_minutes(offline_minutes)
    snippet = (
        "mkdir -p /opt/g4\n"
        "mkdir -p /etc/ssh/sshd_config.d\n"
        "printf 'ClientAliveInterval 30\\nClientAliveCountMax 3\\n' >/etc/ssh/sshd_config.d/99-gcu.conf || true\n"
        "systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true\n"
        f"cat >/opt/g4/offline-watchdog.sh <<'GCU_WD'\n"
        "#!/bin/bash\n"
        f"OFFLINE_MINUTES={minutes}\n"
        "OFFLINE_SECS=$((OFFLINE_MINUTES * 60))\n"
        r"""
LAST_SEEN=$(date +%s)
PREVIOUS=""
while true; do
  sleep 5
  NOW=$(date +%s)
  PULSE=$(curl --noproxy '*' -fsS --max-time 3 -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/instance/attributes/gcu-pulse 2>/dev/null || true)
  if [[ "$PULSE" =~ ^([0-9]+):([0-9]{1,4})$ && "$PULSE" != "$PREVIOUS" ]]; then
    TTL=${BASH_REMATCH[2]}
    if (( TTL >= 1 && TTL <= 1440 )); then
      OFFLINE_MINUTES=$TTL
      OFFLINE_SECS=$((TTL * 60))
      LAST_SEEN=$NOW
      PREVIOUS=$PULSE
    fi
  fi
"""
        "  if (( NOW - LAST_SEEN >= OFFLINE_SECS )); then\n"
        '    printf "G4LOG OFFLINE TIMEOUT (%sm)\\n" "$OFFLINE_MINUTES" >/dev/ttyS0 2>/dev/null || true\n'
        "    systemctl poweroff --no-block 2>/dev/null || poweroff -f || true\n"
        "    sleep 10\n"
        "  fi\n"
        "done\n"
        "GCU_WD\n"
        "chmod +x /opt/g4/offline-watchdog.sh\n"
        "systemctl is-active --quiet gcu-watchdog.service || "
        "systemd-run --unit=gcu-watchdog --property=Restart=always /opt/g4/offline-watchdog.sh || exit 1\n"
    )
    if script.startswith("#!/bin/bash\n"):
        return "#!/bin/bash\n" + snippet + script[len("#!/bin/bash\n") :]
    return snippet + script


def payload(d, pub):
    n = d["name"]
    z = "zones/" + g.valid_zone(d["zone"])
    if not 1 <= d["minutes"] <= MAX:
        raise ValueError(tr("Süre sınırı zorunlu."))
    offline_minutes = presence.validate_offline_minutes(
        d.get("offline_minutes", presence.load_settings()["offline_minutes"])
    )
    _, script, disk = fleet.recipe(d)
    script = watchdog_script(cache.bootstrap(d, script), offline_minutes)
    gpu = d.get("gpu", "g96")
    fractional = gpu in fleet.FRACTIONAL
    disk_type = "hyperdisk-balanced" if gpu.startswith("g") else "pd-balanced"
    return dict(
        **(
            {
                "guestAccelerators": [
                    dict(
                        acceleratorType=z + "/acceleratorTypes/nvidia-tesla-t4",
                        acceleratorCount=1,
                    )
                ]
            }
            if gpu == "t4"
            else {}
        ),
        name=n,
        labels=labels(d),
        machineType=z + "/machineTypes/" + fleet.card(d)[1],
        serviceAccounts=[
            dict(
                email="default",
                scopes=["https://www.googleapis.com/auth/userinfo.email"],
            )
        ]
        if fractional
        else [],
        scheduling=dict(
            provisioningModel="SPOT",
            automaticRestart=False,
            onHostMaintenance="TERMINATE",
            instanceTerminationAction="DELETE",
            maxRunDuration={"seconds": str(d["minutes"] * 60)},
        ),
        disks=[
            dict(
                boot=True,
                autoDelete=True,
                type="PERSISTENT",
                initializeParams=dict(
                    diskName=n,
                    diskType=z + "/diskTypes/" + disk_type,
                    diskSizeGb=str(disk),
                    labels=labels(d),
                    sourceImage="projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64",
                ),
            ),
            *(
                [
                    dict(
                        boot=False,
                        autoDelete=False,
                        mode="READ_WRITE",
                        deviceName="gcu-models",
                        source=z + "/disks/" + d["model_disk"],
                    )
                ]
                if d.get("storage_mode") == "pd"
                and d.get("model_disk")
                and re.fullmatch(r"[a-z][a-z0-9-]{2,61}[a-z0-9]", d["model_disk"])
                else []
            ),
        ],
        networkInterfaces=[
            dict(
                network="global/networks/default",
                nicType="VIRTIO_NET" if gpu == "t4" else "GVNIC",
                accessConfigs=[dict(type="ONE_TO_ONE_NAT", name="External NAT")],
            )
        ],
        metadata=dict(
            items=[
                dict(key="block-project-ssh-keys", value="TRUE"),
                dict(key="ssh-keys", value="gcu:" + pub),
                dict(key="gcu-offline-minutes", value=str(offline_minutes)),
                dict(key="startup-script", value=script),
            ]
        ),
    )


class Compute:
    def __init__(self, d):
        self.d = d
        self.base = (
            "https://compute.googleapis.com/compute/v1/projects/"
            + g.valid_project(d["project"])
            + "/zones/"
            + g.valid_zone(d["zone"])
            + "/"
        )
        self.token = ""
        self.until = 0

    def call(self, path, method="GET", body=None):
        if self.until < time.time():
            self.token = g.gc(
                "auth", "print-access-token", "--account=" + self.d["user"], raw=True
            )
            self.until = time.time() + 2400
        req = urllib.request.Request(
            self.base + path,
            method=method,
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
            data=json.dumps(body).encode() if body else None,
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if method == "GET" and e.code == 404:
                return None
            if method == "POST" and e.code in (400, 403, 409, 429, 503):
                try:
                    codes = [x.get("reason") for x in json.load(e)["error"]["errors"]]
                except Exception:
                    codes = []
                if capacity(codes):
                    raise CapacityError(str(codes[0])) from None
            if e.code == 401:
                self.until = 0
            raise RuntimeError(
                tr("Compute HTTP {}. Kota, yetki ve konumu kontrol edin.", f"{e.code}")
            ) from None

    def vm(self):
        vm = self.call("instances/" + self.d["name"])
        if vm:
            validate_vm(self.d, vm)
        return vm


def validate_vm(d, vm):
    if (
        vm.get("name") != d["name"]
        or not re.fullmatch("gcu-[a-f0-9]{16}", d["name"])
        or (d.get("id") and vm.get("id") != d["id"])
        or not labels(d).items() <= vm.get("labels", {}).items()
    ):
        raise RuntimeError(tr("VM kimliği veya etiket uyuşmazlığı. İşlem durdu."))
    disks = vm.get("disks", [])
    model_disk = d.get("model_disk")
    expected_count = 2 if model_disk else 1
    if (
        len(disks) != expected_count
        or not disks[0].get("boot")
        or not disks[0].get("autoDelete")
        or not disks[0].get("source", "").endswith("/disks/" + d["name"])
    ):
        raise RuntimeError(tr("Disk düzeni değişmiş. Otomatik silme yapılmadı."))
    if model_disk and (
        disks[1].get("boot")
        or disks[1].get("autoDelete")
        or not disks[1].get("source", "").endswith("/disks/" + model_disk)
    ):
        raise RuntimeError(
            tr("Kalıcı model diski düzeni değişmiş. Otomatik silme yapılmadı.")
        )


def clear(d):
    if (current() or {}).get("sid") == d["sid"]:
        # Only settle once absence of both VM and disk has been confirmed.
        now = int(time.time())
        rows = holds(d, now)
        for r in rows:
            if (
                r["name"] == d["name"]
                and r["bill"] == d["billing"]
                and now >= d["start"]
            ):
                elapsed = max(1, (now - d["start"] + 59) // 60)
                r["cost"] = str(min(D(r["cost"]), D(d["rate"]) * elapsed / 60))
                r["until"] = min(r["until"], now + 48 * 3600)
        g.save(LEDGER, rows)
        if d.get("cache"):
            storage.touch_stored_model(d["cache"]["id"], False)
        ACTIVE.unlink()
        HEARTBEAT.unlink(missing_ok=True)
        STOP_AFTER_TASK.unlink(missing_ok=True)
        for suffix in ("", ".pub", ".hosts"):
            (HOME / (d["name"] + suffix)).unlink(missing_ok=True)


def record_heartbeat(sid=None, now=None):
    d = current()
    if not d:
        return False
    target_sid = sid or d["sid"]
    if target_sid != d["sid"]:
        return False
    ts = int(time.time() if now is None else now)
    g.save(HEARTBEAT, {"sid": target_sid, "at": ts})
    return True


def read_heartbeat(sid):
    if not HEARTBEAT.is_file():
        return None
    try:
        info = json.loads(HEARTBEAT.read_text(encoding="utf8"))
        if info.get("sid") == sid:
            return int(info["at"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def set_background(enabled=True):
    d = current()
    if not d:
        raise RuntimeError(tr("Aktif GPU oturumu yok."))
    d["background"] = bool(enabled)
    write(d)
    return d


def arm_stop_after_task(enabled=True):
    d = current()
    if not d:
        if not enabled:
            STOP_AFTER_TASK.unlink(missing_ok=True)
            return False
        raise RuntimeError(tr("Aktif GPU oturumu yok."))
    if enabled:
        g.save(STOP_AFTER_TASK, {"sid": d["sid"], "armed_at": int(time.time())})
        return True
    STOP_AFTER_TASK.unlink(missing_ok=True)
    return False


def stop_after_task_armed(d=None):
    session = d or current()
    if not session or not STOP_AFTER_TASK.is_file():
        return False
    try:
        info = json.loads(STOP_AFTER_TASK.read_text(encoding="utf8"))
        return info.get("sid") == session.get("sid")
    except (OSError, ValueError, TypeError):
        return False


def stop_after_task_if_armed():
    d = current()
    if not stop_after_task_armed(d):
        return False
    with lock():
        d = current()
        if not stop_after_task_armed(d):
            return False
        api = Compute(d)
        remove(d, api)
    return True


def remove(d, api):
    vm = api.vm()
    if vm:
        validate_vm(d, vm)
        api.call("instances/" + d["name"], "DELETE")
    elif time.time() - d["start"] < 240:
        raise RuntimeError(tr("Oluşturma henüz kesinleşmedi. Kayda dokunulmadı."))
    for _ in range(35):
        if not api.vm() and not api.call("disks/" + d["name"]):
            clear(d)
            print(tr("VM ve geçici disk artık görünmüyor."), flush=True)
            return
        time.sleep(3)
    raise RuntimeError(tr("Silme tamamlanmadı. gcu cloud session ile kontrol edin."))


def launch_watch(d):
    from pathlib import Path

    args = [sys.executable]
    if getattr(sys, "frozen", False):
        args = [str(Path(sys.executable).with_name("gcu.exe"))]
    else:
        args += [
            "-I",
            "-X",
            "utf8",
            str(Path(__file__).resolve().parents[2] / "cli_entry.py"),
        ]
    with LOG.open("wb") as out:
        return sp.Popen(
            args + ["cloud", "watch", d["sid"]],
            cwd=HOME,
            env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
            creationflags=sp.CREATE_NO_WINDOW,
            stdin=sp.DEVNULL,
            stdout=out,
            stderr=sp.STDOUT,
        )


def preview(args):
    from dataclasses import replace

    d = g.config()
    args = fleet.select(d, args)
    if len(args) != 4 or not 0 <= int(args[0]) <= MAX:
        raise ValueError(
            tr(
                "cloud preview DAKİKA PARA_BİRİMİ auto|SAATLİK REZERV (0 = krediye göre)"
            )
        )
    if current():
        raise RuntimeError(tr("Açık oturum için gcu cloud session kullanın."))
    minutes, currency = int(args[0]), args[1].upper()
    reserve = amount(args[3])
    g.verify(d)
    cache.bind(d)
    if args[2] == "auto":
        ranked = pricing.ranked(d, currency)
        preferred, _ = storage.prioritize_zones(
            ranked, d.get("model", "maya"), d.get("caches", [])
        )
        zone, rate = (preferred or ranked)[0]
        print(
            tr("Öncelikli konum"),
            zone,
            tr("· Stok başlatmada belli olur. Kalıcı depolama ve aktarım hariç."),
        )
    else:
        rate = pricing.quote(d, currency) if args[2] == "local" else amount(args[2])
    c = credits.read(d["billing"], d["project"])
    if c.currency != currency or currency not in ("TRY", "USD", "EUR"):
        raise ValueError(tr("Kredi para birimi farklı veya desteklenmiyor."))
    d.update(currency=currency, rate=str(rate), reserve=str(reserve))
    now = int(time.time())
    cap = ceiling(d, replace(c, eligible=True), now, holds(d, now))
    minutes = minutes or cap
    snapshot = dict(
        project=d["project"],
        billing=d["billing"],
        gpu=d.get("gpu", "g96"),
        model=d.get("model", "maya"),
        location=zone if args[2] == "auto" else d["zone"],
        rate=str(rate),
        currency=currency,
        reserve=str(reserve),
        cap=cap,
        checked=now,
        source=args[2],
    )
    g.save(g.HOME / "preview.json", snapshot)
    g.save(
        g.HOME / f"preview-{snapshot['gpu']}-{snapshot['model']}-{currency}.json",
        snapshot,
    )
    print(
        tr(
            "Welcome credit: {} {} · {} dk tahmini gider {} {}",
            f"{c.balance}",
            f"{currency}",
            f"{minutes}",
            f"{rate * minutes / 60:.2f}",
            f"{currency}",
        )
    )
    print(
        tr("Süre uygun") if 0 < minutes <= cap else tr("Başlatma engellenir"),
        tr(
            "· Korumalı sınır {} sa {} dk ({} dk) · Rezerv {} {}",
            f"{cap // 60}",
            f"{cap % 60}",
            f"{cap}",
            f"{reserve}",
            f"{currency}",
        ),
    )
    print(tr("Kapsam varsayıldı. Fiyat ve kredi kapsamı doğrulanmadı. VM açılmadı."))


def start(ui, args):
    d = g.config()
    args = fleet.select(d, args)
    if current():
        raise RuntimeError(tr("Önce gcu cloud session ile mevcut kaydı kontrol edin."))
    if len(args) not in (4, 5, 6):
        raise ValueError(
            tr(
                "cloud start DAKİKA PARA_BİRİMİ auto|SAATLİK REZERV [wait|immediate|estimate] [paid]"
            )
        )
    minutes = int(args[0])
    currency = args[1].upper()
    rate = None if args[2] in ("auto", "local") else amount(args[2])
    reserve = amount(args[3])
    settings = presence.load_settings()
    policy = args[4] if len(args) > 4 else settings["policy"]
    offline_minutes = settings["offline_minutes"]
    if (
        policy not in ("wait", "immediate", "estimate")
        or len(args) == 6
        and args[5] != "paid"
    ):
        raise ValueError(tr("Geçersiz koruma seçeneği."))
    if not 0 <= minutes <= MAX or currency not in ("TRY", "USD", "EUR"):
        raise ValueError(tr("0–172800 dakika ve TRY/USD/EUR gerekli."))
    if not minutes and len(args) == 6:
        raise ValueError(
            tr(
                "Krediye göre süre yalnız korumalı modda kullanılabilir. Ücretli kullanım için dakika seçin."
            )
        )
    if args[2] == "auto":
        CANCEL.unlink(missing_ok=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 18100))
    g.verify(d)
    cache.bind(d)
    if d.get("caches"):
        print(tr("Kalıcı depolama ve veri aktarımı süre hesabına dahil değildir."))
    if args[2] == "auto":
        if not all((g.SSH / f).is_file() for f in ("ssh.exe", "ssh-keygen.exe")):
            raise RuntimeError(tr("Windows OpenSSH Client gerekli."))
        candidates = pricing.ranked(d, currency)
        return search(
            ui, d, candidates, minutes, policy, len(args) != 6, currency, reserve
        )
    g.inspect_zone(d["project"], d["zone"], fleet.card(d)[1])
    if d.get("gpu") in fleet.FRACTIONAL:
        g.confirm(
            ui,
            tr(
                "Paylaşımlı GPU sürücüsü için varsayılan hizmet hesabı e-posta kapsamıyla bağlanacak."
            ),
            "VGPU",
        )
    d["auto_price"] = rate is None
    if rate is None:
        rate = pricing.quote(d, currency)
    d.update(
        currency=currency,
        rate=str(rate),
        reserve=str(reserve),
        policy=policy,
        offline_minutes=offline_minutes,
        background=False,
        protected=len(args) != 6,
        minutes=minutes,
    )
    now = int(time.time())
    rows = holds(d, now)

    if d["protected"]:
        c = credits.read(d["billing"], d["project"])
        print(tr("Kalan kredi"), c.balance, c.currency, flush=True)
        if c.currency != currency:
            raise RuntimeError(tr("Kredi para birimi farklı."))
        g.confirm(
            ui,
            tr(
                "Google promosyon kapsamını kontrol edin. GPU, disk ve ağ dahil bu kullanımın uygun olduğunu teyit ediyorsanız"
            ),
            "KAPSAM",
        )
        from dataclasses import replace

        c = replace(c, eligible=True)
        cap = ceiling(d, c, int(time.time()), rows)
        minutes = minutes or cap
        d["minutes"] = minutes
        if not 0 < minutes <= cap:
            raise RuntimeError(tr("Süre, rezerv veya bekleyen tüketim sınırı aşıldı."))
    else:
        g.confirm(
            ui,
            tr("KREDİ KORUMASI KAPALI. Bu tek oturum ücretli olarak çalışacak."),
            "UCRETLI",
        )
    cost = rate * D(minutes) / 60
    g.confirm(
        ui,
        tr(
            "{} · {} · {} · {} sa {} dk · {} {}/sa · {} {} tahmin. Fiyat daha yüksek olabilir ve karttan çekim yapılabilir.",
            f"{d['project']}",
            f"{d['zone']}",
            f"{fleet.description(d)}",
            f"{minutes // 60}",
            f"{minutes % 60}",
            f"{rate}",
            f"{currency}",
            f"{cost:.2f}",
            f"{currency}",
        ),
        "BASLAT",
    )
    g.verify(d)
    if d["protected"] and minutes > ceiling(d, c, int(time.time()), rows):
        raise RuntimeError(tr("Kredi kontrolü artık güncel değil."))
    return provision(d, rows, c if d["protected"] else None)


CANCEL = HOME / "cancel-search"


def cancel():
    HOME.mkdir(parents=True, exist_ok=True)
    CANCEL.touch()
    print(
        tr(
            "Arama durdurma isteği verildi. Gönderilmiş VM isteği sonuçlanırsa oturumu kontrol edin."
        )
    )


class CapacityError(RuntimeError):
    pass


def capacity(codes):
    return bool(codes) and all(
        code
        in {
            "ZONE_RESOURCE_POOL_EXHAUSTED",
            "ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS",
            "RESOURCE_POOL_EXHAUSTED",
            "ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS_AND_LOCATION",
            "QUOTA_EXCEEDED",
            "quotaExceeded",
            "ZONE_RESOURCE_POOL_EXHAUSTED_WITH_LOCATION",
        }
        for code in codes
    )


def wait_insert(api, op):
    end = time.monotonic() + 150
    while op and op.get("status") in ("PENDING", "RUNNING") and time.monotonic() < end:
        time.sleep(2)
        op = api.call("operations/" + op["name"])
    if not op or op.get("status") != "DONE":
        raise RuntimeError(
            tr(
                "VM isteği belirsiz. Yeni VM denenmedi. gcu cloud session ile kontrol edin."
            )
        )
    if op.get("error"):
        codes = [x.get("code") for x in op["error"].get("errors", [])]
        if capacity(codes):
            raise CapacityError(str(codes[0]))
        raise RuntimeError(tr("VM kurulamadı. Arama durdu: ") + str(codes[:2]))


def search(ui, d, candidates, requested, policy, protected, currency, reserve):
    from dataclasses import replace

    d.update(
        policy=policy,
        offline_minutes=presence.load_settings()["offline_minutes"],
        background=False,
        protected=protected,
        currency=currency,
        reserve=str(reserve),
        auto_price=True,
    )
    maximum = candidates[-1][1]
    priced_at = time.monotonic()

    def refresh():
        g.verify(d)
        if not protected:
            return None
        credit = credits.read(d["billing"], d["project"])
        if credit.currency != currency:
            raise RuntimeError(tr("Kredi para birimi farklı."))
        print(tr("Kalan kredi"), credit.balance, currency, flush=True)
        return replace(credit, eligible=True)

    def check():
        if CANCEL.exists():
            raise RuntimeError(tr("Arama durduruldu."))

    check()
    c = refresh()
    if protected:
        g.confirm(
            ui,
            tr(
                "GPU, disk ve ağ için promosyon kapsamını tüm aday bölgelerde doğruladıysanız"
            ),
            "KAPSAM",
        )
    else:
        g.confirm(ui, tr("Kredi koruması bu oturum için kapalı."), "UCRETLI")
    duration_text = (
        tr("{} dk", f"{requested}")
        if requested
        else tr("krediye göre, rezerv {} {}", f"{reserve}", f"{currency}")
    )
    g.confirm(
        ui,
        tr(
            "{} · {} · Tüm bölgeler, veri konumu değişir. {}–{} {}/sa (%20 paylı) · {}. İlk başarıya veya iptale kadar tekrarlar. Gerçek gider daha yüksek olabilir, karttan çekilebilir.",
            f"{d['project']}",
            f"{fleet.description(d)}",
            f"{candidates[0][1]}",
            f"{maximum}",
            f"{currency}",
            f"{duration_text}",
        ),
        "BASLAT",
    )
    g.verify(d)
    turn = 0
    fallback_approved = False
    while True:
        turn += 1
        tried = 0
        print(
            tr("Tur {} · Aramayı durdurmak için gcu cloud cancel", f"{turn}"),
            flush=True,
        )
        preferred, fallback = storage.prioritize_zones(
            candidates, d.get("model"), d.get("caches")
        )
        if preferred:
            ordered = preferred + (fallback if fallback_approved else [])
        else:
            ordered = list(candidates)
        visited = set()
        pending = iter(ordered)
        while True:
            check()
            if time.monotonic() - priced_at >= 300:
                candidates = pricing.ranked(d, currency)
                priced_at = time.monotonic()
                preferred, fallback = storage.prioritize_zones(
                    candidates, d.get("model"), d.get("caches")
                )
                ordered = (
                    preferred + (fallback if fallback_approved else [])
                    if preferred
                    else list(candidates)
                )
                pending = iter(ordered)
                c = refresh()
                check()
            candidate = next(pending, None)
            if candidate is None:
                if preferred and fallback and not fallback_approved:
                    alt_zone, alt_rate = fallback[0]
                    g.confirm(
                        ui,
                        tr(
                            "Kayıtlı modelin bulunduğu konumlarda GPU yok. Alternatif konum {} ({} {}/sa) modeli yeniden indirmeyi gerektirir.",
                            f"{alt_zone}",
                            f"{alt_rate}",
                            f"{currency}",
                        ),
                        "BOLGE",
                    )
                    fallback_approved = True
                    pending = iter(fallback)
                    continue
                break
            zone, rate = candidate
            if zone in visited:
                continue
            visited.add(zone)
            if rate > maximum:
                break
            attempt = dict(d, zone=zone, rate=str(rate), fallback_ok=fallback_approved)
            now = int(time.time())
            if protected and now - c.checked_at >= 240:
                c = refresh()
                now = int(time.time())
            rows = holds(attempt, now)
            cap = ceiling(attempt, c, now, rows) if protected else MAX
            minutes = requested or cap
            if not 0 < minutes <= cap:
                break
            attempt["minutes"] = minutes
            check()
            tried += 1
            print(
                tr(
                    "{} · {} {}/sa · {} dk deneniyor…",
                    f"{zone}",
                    f"{rate}",
                    f"{currency}",
                    f"{minutes}",
                ),
                flush=True,
            )
            if provision(attempt, rows, c, True):
                return
        if not tried:
            raise RuntimeError(
                tr("Onaylı fiyat, kredi veya süre sınırına uyan konum yok.")
            )
        print(
            tr(
                "Uygun konumlar dolu veya kota yetersiz. 60 saniye sonra fiyatlar yenilenecek."
            ),
            flush=True,
        )
        for _ in range(60):
            check()
            time.sleep(1)
        check()
        candidates = pricing.ranked(d, currency)
        priced_at = time.monotonic()
        check()
        c = refresh()


def provision(d, rows, c, searching=False):
    cache.attach(d)
    currency = d["currency"]
    minutes = d["minutes"]
    cost = D(d["rate"]) * minutes / 60
    sid = uuid.uuid4().hex
    name = "gcu-" + sid[:16]
    key = HOME / name
    sp.run(
        [
            str(g.SSH / "ssh-keygen.exe"),
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            "gcu",
            "-f",
            str(key),
        ],
        check=True,
        stdin=sp.DEVNULL,
        creationflags=sp.CREATE_NO_WINDOW,
    )
    pub = key.with_suffix(".pub").read_text().strip()
    now = int(time.time())
    d.update(
        sid=sid,
        name=name,
        start=now,
        end=now + minutes * 60,
        initial=str(c.balance) if d["protected"] else "",
    )
    rows.append(
        dict(
            name=name,
            bill=d["billing"],
            currency=currency,
            cost=str(cost),
            until=d["end"] + 48 * 3600,
        )
    )
    if searching and CANCEL.exists():
        key.unlink(missing_ok=True)
        key.with_suffix(".pub").unlink(missing_ok=True)
        raise RuntimeError(tr("Arama durduruldu."))
    try:
        request_body = payload(d, pub)
    except Exception:
        key.unlink(missing_ok=True)
        key.with_suffix(".pub").unlink(missing_ok=True)
        raise
    g.save(LEDGER, rows)
    api = Compute(d)
    write(d)
    record_heartbeat(sid)
    monitor = True
    try:
        try:
            operation = api.call(
                "instances?requestId=" + str(uuid.UUID(sid)), "POST", request_body
            )
            if operation.get("targetId"):
                d["id"] = str(operation["targetId"])
            d["operation"] = operation["name"]
            write(d)
            if d.get("cache"):
                storage.touch_stored_model(d["cache"]["id"], True)
            if searching:
                wait_insert(api, operation)
        except CapacityError as error:
            if not searching:
                raise
            if api.vm() or api.call("disks/" + name):
                raise RuntimeError(tr("VM veya disk görünüyor. İkinci VM denenmedi."))
            g.save(LEDGER, [r for r in rows if r["name"] != name])
            clear(d)
            monitor = False
            print(d["zone"], "·", error, tr("· sıradaki konuma geçiliyor."), flush=True)
            return False
    finally:
        if monitor:
            try:
                launch_watch(d)
            except Exception:
                remove(d, api)
                raise
    print(tr("Seçilen konum"), d["zone"], "·", d["rate"], d["currency"], tr("/sa"))
    print(
        name,
        tr("· Bulut süre sınırı"),
        minutes,
        tr(
            "dk. Durum: gcu cloud session · Tünel: gcu cloud connect · Sil: gcu cloud stop"
        ),
    )

    return True


def publish_pulse(api, d, vm, stamp, minutes):
    # Preserve the exact SSH keys, startup script and metadata fingerprint.
    meta = vm.get("metadata", {})
    if not meta.get("fingerprint") or not vm.get("id"):
        return False
    validate_vm(d, vm)
    items = [x for x in meta.get("items", []) if x["key"] != "gcu-pulse"]
    items.append(dict(key="gcu-pulse", value=f"{int(stamp)}:{minutes}"))
    op = api.call(
        "instances/" + d["name"] + "/setMetadata",
        "POST",
        {"fingerprint": meta["fingerprint"], "items": items},
    )
    if op.get("error"):
        raise RuntimeError(tr("VM bağlantı sinyalini kabul etmedi."))
    return True


def watch(d):
    api = Compute(d)
    missing = None
    disconnected = None
    next_read = 0
    deleting = False
    telemetry = {}
    last_publish = 0
    while (current() or {}).get("sid") == d["sid"]:
        reload_language()
        live_state = current() or d
        offline_minutes = presence.validate_offline_minutes(
            live_state.get(
                "offline_minutes", presence.load_settings()["offline_minutes"]
            )
        )
        background = bool(live_state.get("background", False))
        try:
            now = int(time.time())
            print(
                time.strftime("%H:%M:%S"),
                d["name"],
                tr("· kalan üst sınır"),
                duration(d, now),
                tr("sn"),
                flush=True,
            )
            if not duration(d, now):
                deleting = True
            if deleting:
                with lock():
                    remove(d, api)
                return
            vm = api.vm()
            if not vm:
                op = (
                    api.call("operations/" + d["operation"])
                    if d.get("operation")
                    else None
                )
                if (op and op.get("status") == "DONE" and op.get("error")) or (
                    now - d["start"] >= 240 and not (op and op.get("status") != "DONE")
                ):
                    if not api.call("disks/" + d["name"]):
                        with lock():
                            clear(d)
                        print(
                            tr("Oturum bitti veya başlatılamadı."),
                            str(
                                (op or {})
                                .get("error", {})
                                .get("errors", [{}])[0]
                                .get("code", "")
                            ),
                            flush=True,
                        )
                        return
                    raise RuntimeError(tr("VM yok ancak disk kontrol edilmeli."))
                time.sleep(8)
                continue

            if vm.get("status") == "TERMINATED":
                print(
                    tr("VM durdurulmuş görünüyor; güvenli silme başlatılıyor."),
                    flush=True,
                )
                deleting = True
                continue

            hb = read_heartbeat(d["sid"])
            # Background mode still requires the local credit monitor to be alive.
            seen = now if background else (hb if hb is not None else d["start"])
            disconnected = seen if now - seen >= 30 else None
            if disconnected is None and now - last_publish >= min(
                60, offline_minutes * 15
            ):
                try:
                    if publish_pulse(api, d, vm, now, offline_minutes):
                        last_publish = now
                except Exception as exc:
                    print(
                        tr("VM bağlantı sinyali yenilenemedi:"),
                        str(exc)[:140],
                        flush=True,
                    )

            def report(**extra):
                try:
                    g.save(
                        HOME / "monitor.json",
                        dict(
                            sid=d["sid"],
                            status=vm.get("status", ""),
                            checked=int(time.time()),
                            offline_minutes=offline_minutes,
                            background=background,
                            stop_after_task=stop_after_task_armed(d),
                            disconnected_since=disconnected,
                            **extra,
                        ),
                    )
                except OSError:
                    pass

            report(**telemetry)
            schedule = vm.get("scheduling", {})
            seconds = int(schedule.get("maxRunDuration", {}).get("seconds", 0))
            if not (
                schedule.get("instanceTerminationAction") == "DELETE"
                and 0 < seconds <= d["minutes"] * 60
            ):
                deleting = True
                continue
            if d["protected"] and now >= next_read:
                try:
                    if (
                        g.active() != d["user"]
                        or g.billing(d["project"]) != d["billing"]
                    ):
                        deleting = True
                        continue
                    c = credits.read(d["billing"], d["project"], eligible=True)
                    effective = d
                    if d.get("auto_price"):
                        live = pricing.quote(d, d["currency"])
                        effective = dict(d, rate=str(max(live, D(d["rate"]))))
                    cap = ceiling(effective, c, int(time.time()), holds(d, now))
                    telemetry = dict(rate=effective["rate"], price_time=now)
                    report(**telemetry)
                    print(
                        "Welcome credit:",
                        c.balance,
                        c.currency,
                        tr("· tahmini süre"),
                        cap,
                        flush=True,
                    )
                    if cap <= 0 or cap < duration(d, time.time()) // 60:
                        deleting = True
                        continue
                    missing = None
                    next_read = now + 300
                except Exception:
                    telemetry["missing"] = True
                    if missing is None:
                        missing = now
                    next_read = now + 60
                    print(
                        tr("Kredi veya fiyat okunamadı. Politika:"),
                        d["policy"],
                        flush=True,
                    )
            reason = expired_reason(
                (time.time() - disconnected) if disconnected is not None else None,
                (time.time() - missing) if missing is not None else None,
                offline_minutes=offline_minutes,
                policy=d["policy"],
            )
            if reason:
                print(
                    tr("Bağlantı kesintisi süresi doldu; siliniyor.")
                    if reason == "connection"
                    else tr("Kredi doğrulama süresi doldu; siliniyor."),
                    flush=True,
                )
                deleting = True
                continue
        except Exception as e:
            now = int(time.time())
            print(tr("Koruma uyarısı:"), str(e)[:180], flush=True)
            if disconnected is None:
                disconnected = now
            reason = expired_reason(
                time.time() - disconnected,
                (time.time() - missing) if missing is not None else None,
                offline_minutes=offline_minutes,
                policy=d["policy"],
            )
            if reason:
                print(
                    tr("Bağlantı kesintisi süresi doldu; silme deneniyor.")
                    if reason == "connection"
                    else tr("Kredi doğrulama süresi doldu; silme deneniyor."),
                    flush=True,
                )
                deleting = True
            if time.time() > d["end"] + 900:
                raise RuntimeError(tr("Bulut kaynaklarını doğrulayın."))
        time.sleep(15)


def connect(d, api):
    if not api.vm():
        raise RuntimeError(tr("VM henüz çalışmıyor."))
    logs = api.call("instances/" + d["name"] + "/serialPort?port=1&start=0").get(
        "contents", ""
    )
    keys = re.findall(r"G4LOG Host ssh-ed25519 ([A-Za-z0-9+/=]+)", logs)
    if not keys or "G4LOG READY" not in logs:
        raise RuntimeError(tr("Model hazır değil. gcu cloud session ile kontrol edin."))
    name = d["name"]
    hosts = HOME / (name + ".hosts")
    hosts.write_text(name + " ssh-ed25519 " + keys[-1] + "\n", encoding="ascii")
    ip = ipaddress.IPv4Address(
        api.vm()["networkInterfaces"][0]["accessConfigs"][0]["natIP"]
    )
    if not ip.is_global:
        raise ValueError(tr("Geçersiz adres."))
    cmd = [
        str(g.SSH / "ssh.exe"),
        "-F",
        "NUL",
        "-N",
        "-T",
        "-i",
        str(HOME / name),
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "HostKeyAlias=" + name,
        "-o",
        'UserKnownHostsFile="' + hosts.as_posix() + '"',
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-L",
        "127.0.0.1:18100:127.0.0.1:18100",
        "gcu@" + str(ip),
    ]
    p = sp.Popen(
        cmd,
        cwd=HOME,
        stdin=sp.DEVNULL,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        creationflags=sp.CREATE_NO_WINDOW,
    )
    for _ in range(20):
        if p.poll() != None:
            raise RuntimeError(tr("SSH bağlantısı kurulamadı."))
        try:
            from .agent import model

            record_heartbeat(d["sid"])
            print(tr("Tünel hazır:"), model())
            return
        except Exception:
            time.sleep(1)
    p.terminate()
    raise RuntimeError(tr("Model yanıt vermedi."))


def command(ui, action, args):
    if action == "cancel":
        return cancel()
    if action == "settings":
        if not args:
            s = presence.load_settings()
            print(
                tr(
                    "Bağlantı kesintisi süresi: {} dk · Kredi politikası: {}",
                    f"{s['offline_minutes']}",
                    f"{s['policy']}",
                )
            )
            return
        if len(args) == 2 and args[0] == "offline":
            s = presence.save_settings(offline_minutes=args[1])
            active = current()
            if active:
                active["offline_minutes"] = s["offline_minutes"]
                write(active)
            print(
                tr(
                    "Bağlantı kesintisi süresi {} dk olarak kaydedildi.",
                    f"{s['offline_minutes']}",
                )
            )
            return
        if len(args) == 2 and args[0] == "policy":
            s = presence.save_settings(policy=args[1])
            print(
                tr("Kredi doğrulama politikası {} olarak kaydedildi.", f"{s['policy']}")
            )
            return
        raise ValueError(
            tr("gcu cloud settings [offline DAKİKA | policy wait|immediate|estimate]")
        )
    if action == "watch":
        d = current()
        if d and args == [d["sid"]]:
            watch(d)
        return
    with lock():
        if action == "preview":
            return preview(args)
        if action == "start":
            return start(ui, args)
        d = current()
        if not d:
            print(tr("GCU oturumu yok."))
            if LOG.exists():
                print(LOG.read_text(encoding="utf8", errors="replace")[-240:])
            return
        if action == "background":
            enabled = not args or args[0].lower() not in ("off", "0", "false", "kapat")
            set_background(enabled)
            print(
                tr(
                    "Arka plan modu açık. Bağlantı kesintisi yerel silmeyi tetiklemez; kredi ve üst süre koruması sürer."
                )
                if enabled
                else tr("Arka plan modu kapatıldı.")
            )
            return
        if action == "stop-after-task":
            enabled = not args or args[0].lower() not in ("off", "0", "false", "kapat")
            arm_stop_after_task(enabled)
            print(
                tr("Görev tamamlanınca sunucu ve geçici disk otomatik silinecek.")
                if enabled
                else tr("Görev sonrası otomatik silme iptal edildi.")
            )
            return
        api = Compute(d)
        if action == "stop-auto":
            if not stop_after_task_armed(d):
                raise RuntimeError(tr("Görev sonrası otomatik silme etkin değil."))
            return remove(d, api)
        if action == "stop":
            g.confirm(
                ui, tr("Yalnız bu VM ve geçici diski silinecek: ") + d["name"], "SIL"
            )
            return remove(d, api)
        if action == "connect":
            with socket.socket() as local:
                local.bind(("127.0.0.1", 18100))
            return connect(d, api)
        offline_minutes = d.get(
            "offline_minutes", presence.load_settings()["offline_minutes"]
        )
        print(
            d["name"],
            d["zone"],
            "·",
            duration(d, time.time()),
            "sn ·",
            tr("Korumalı") if d["protected"] else tr("Ücretli"),
            tr("· Bağlantı süresi {} dk", f"{offline_minutes}"),
            tr("· Arka plan") if d.get("background") else "",
            tr("· Görev bitince kapat") if stop_after_task_armed(d) else "",
        )
        vm = api.vm()
        print(vm["status"] if vm else tr("VM henüz görünmüyor."))
        if LOG.exists():
            print(LOG.read_text(encoding="utf8", errors="replace")[-350:])
            if time.time() - LOG.stat().st_mtime > 150:
                print(
                    tr(
                        "UYARI: Yerel kontrol yanıt vermiyor. Bulut süresi dolmadan kontrol edin."
                    )
                )
