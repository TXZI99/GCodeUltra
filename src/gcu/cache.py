"""Opt-in reusable model storage. No credentials are copied to the guest."""
from .i18n import tr

import math
import re
import shlex
import uuid
import json
import urllib.request
import urllib.error
from decimal import Decimal
from . import cloud, storage, fleet


def check_disk(api, entry):
    name = entry["resource_name"]
    if not re.fullmatch(r"gcu-cache-[0-9a-f]{16}", name):
        raise ValueError(tr('Tanımsız disk.'))
    disk = api.call("disks/" + name)
    if disk is not None and (
        disk.get("name") != name
        or disk.get("users")
        or disk.get("labels", {}).get("gcu-cache") != entry["uid"]
        or (entry.get("disk_id") and str(disk.get("id")) != entry["disk_id"])
    ):
        raise RuntimeError(tr('Disk kimliği uyuşmuyor veya disk kullanımda.'))
    return disk


def object_info(d, entry, generation=None):
    bucket = entry["bucket"]
    uid = entry["uid"]
    if not re.fullmatch("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket) or not re.fullmatch(
        "[a-f0-9]{32}", uid
    ):
        raise ValueError(tr('Geçersiz depolama yolu.'))
    url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/gcu-{uid}.gguf"
    if generation:
        url += "?ifGenerationMatch=" + str(int(generation))
    token = cloud.gc("auth", "print-access-token", "--account=" + d["user"], raw=True)
    req = urllib.request.Request(
        url,
        headers={"Authorization": "Bearer " + token},
        method="DELETE" if generation else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as res:
            return None if generation else json.load(res)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise RuntimeError(f"Cloud Storage HTTP {exc.code}") from None


def prepare(ui, args):
    from . import guard

    if len(args) not in (4, 5):
        raise ValueError(
            "/storage prepare pd GPU MODEL ZONE | /storage prepare gcs GPU MODEL BUCKET SIGNER"
        )
    mode, gpu, model, where = args[:4]
    d = cloud.config()
    cloud.verify(d)
    if guard.current():
        raise RuntimeError(tr('Önce aktif oturumu kapatın.'))
    d.update(gpu=gpu, model=model)
    engine, size, _, _ = fleet.model_engine_and_size(d)
    if engine not in ("maya", "llama.cpp") or (mode == "gcs" and engine != "llama.cpp"):
        raise ValueError(tr('PD için Maya veya GGUF, GCS için tek GGUF seçin.'))
    uid = uuid.uuid4().hex
    entry = dict(
        project=d["project"],
        uid=uid,
        mode=mode,
        model_key=model,
        managed=True,
        in_use=False,
        last_used=int(storage.time.time()),
        gpu=gpu,
    )
    if mode == "pd" and len(args) == 4:
        d["zone"] = cloud.valid_zone(where)
        name = "gcu-cache-" + uid[:16]
        entry.update(
            location=where,
            resource_name=name,
            size_gib=260 if engine == "maya" else max(10, math.ceil(size / 2**30) + 5),
        )
    elif mode == "gcs" and len(args) == 5:
        if not re.fullmatch(
            "[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", where
        ) or not re.fullmatch(
            r"[a-z0-9-]+@" + re.escape(d["project"]) + r"\.iam\.gserviceaccount\.com",
            args[4],
        ):
            raise ValueError(tr('Aynı projeden bir imzalayıcı ve geçerli kova gerekli.'))
        bucket = cloud.gc("storage", "buckets", "describe", "gs://" + where, "--raw")
        project = cloud.gc("projects", "describe", d["project"])
        if not project.get("projectNumber") or str(bucket.get("projectNumber")) != str(
            project["projectNumber"]
        ):
            raise ValueError(tr('Kovanın proje kimliği doğrulanamadı.'))
        entry.update(
            location=bucket["location"].lower(),
            bucket=where,
            signer=args[4],
            resource_name=f"gs://{where}/gcu-{uid}.gguf",
            size_gib=round(size / 2**30, 3),
        )
    else:
        raise ValueError(tr('Geçersiz depo seçimi.'))
    state = storage.load_state()
    if any(
        e.get("project") == d["project"]
        and e["model_key"] == model
        and e["location"] == entry["location"]
        and e["mode"] == mode
        for e in state["models"]
    ):
        raise ValueError(tr('Bu konumda zaten bir kayıt var.'))
    estimate = storage.monthly_cost_usd(entry)
    if storage.budget_status(state)["total_monthly_usd"] + estimate > Decimal(
        state["monthly_budget_usd"]
    ):
        raise ValueError(tr('Tahmini depo bütçesi aşılıyor. /storage budget USD'))
    cloud.confirm(
        ui,
        tr('{} {} {} {} GiB. Yaklaşık {} USD/ay, aktarım hariç. Depolama ücreti VM silinse de sürer. Disk şimdi, nesne ilk kullanımda oluşturulur.', f"{d['project']}", f'{where}', f'{model}', f"{entry['size_gib']}", f'{estimate}'),
        "DEPO",
    )
    entry["id"] = mode + ":" + uid
    state["models"].append(entry)
    state["mode"] = mode
    if mode == "pd":
        api = guard.Compute(d)
        kind = "hyperdisk-balanced" if gpu.startswith("g") else "pd-balanced"
        op = api.call(
            "disks?requestId=" + str(uuid.UUID(uid)),
            "POST",
            dict(
                name=name,
                labels={"gcu-cache": uid},
                sizeGb=str(entry["size_gib"]),
                type=f"zones/{where}/diskTypes/{kind}",
            ),
        )
        storage._atomic_save(state)
        guard.wait_insert(api, op)
        entry["disk_id"] = str(check_disk(api, entry)["id"])
    storage._atomic_save(state)
    print(tr('Depo hazır'), entry["resource_name"])


def bind(d):
    state = storage.load_state()
    mode = state["mode"]
    if mode == "ephemeral":
        return
    entries = [
        e
        for e in state["models"]
        if e.get("project") == d["project"]
        and e.get("mode") == mode
        and e["model_key"] == d.get("model", "maya")
        and e.get("managed")
        and not e.get("in_use")
    ]
    if not entries:
        raise ValueError(
            tr('Uygun depo yok. Önce /storage prepare veya /storage mode ephemeral kullanın.')
        )
    d["caches"] = entries
    if not any(
        e["location"] in (d["zone"], d["zone"].rsplit("-", 1)[0]) for e in entries
    ):
        print(tr('Hazır depolar:'), ", ".join(e["location"] for e in entries))


def attach(d):
    from . import guard

    if not d.get("caches"):
        return
    entry = next((e for e in d["caches"] if e["location"] == d["zone"]), None)
    if not entry:
        entry = next(
            (
                e
                for e in d["caches"]
                if e["mode"] == "gcs" and e["location"] == d["zone"].rsplit("-", 1)[0]
            ),
            None,
        )
    if not entry:
        if not d.get("fallback_ok"):
            raise RuntimeError(
                tr('Bu bölgede hazır model diski yok. Kayıtlı konumu seçin veya geçici modu kullanın.')
            )
        print(tr('Bu bölgede kayıtlı disk yok. Onaylanan geçici indirme kullanılacak.'))
        return
    if entry["mode"] == "pd":
        if not entry.get("disk_id") or not check_disk(guard.Compute(d), entry):
            raise RuntimeError(tr('Kayıtlı disk bulunamadı.'))
        d.update(storage_mode="pd", model_disk=entry["resource_name"])
    d["cache"] = entry


def signed(entry, verb):
    records = cloud.gc(
        "storage",
        "sign-url",
        entry["resource_name"],
        "--duration=1h",
        "--http-verb=" + verb,
        "--impersonate-service-account=" + entry["signer"],
        *(
            [
                "--headers=x-goog-if-generation-match=0,x-goog-meta-gcu-cache="
                + entry["uid"]
            ]
            if verb == "PUT"
            else []
        ),
    )
    row = records[0] if isinstance(records, list) else records
    url = row.get("signed_url") or row.get("signedUrl", "")
    if not url.startswith("https://storage.googleapis.com/") or "Signature=" not in url:
        raise ValueError(tr('Depo bağlantısı imzalanamadı.'))
    return shlex.quote(url)


def bootstrap(d, script):
    entry = d.get("cache")
    if not entry:
        return script
    if entry["mode"] == "pd":
        mount = r"""
dev=/dev/disk/by-id/google-gcu-models
for i in {1..45}; do [[ -b $dev ]] && break; sleep 2; done
[[ -b $dev ]] || exit 1
mkdir -p /opt/g4/models
if ! mountpoint -q /opt/g4/models; then
  if ! blkid "$dev" >/dev/null; then
    [[ -z "$(wipefs -n -o TYPE --noheadings "$dev")" ]] || exit 1
    mkfs.ext4 -m 0 -L gcu-models "$dev"
  fi
  [[ $(blkid -s LABEL -o value "$dev") == gcu-models ]] || exit 1
  mount -o nodev,nosuid,noexec "$dev" /opt/g4/models
fi
"""
        anchor = "cd /opt/g4\n"
        if anchor not in script:
            raise ValueError(tr('Model dizini bulunamadı.'))
        script = script.replace(anchor, anchor + mount, 1)
    if d.get("model", "maya") == "maya":
        return script
    info = fleet.library(d["gpu"])[d["model"]][3]
    digest = info[3]
    line = next(l for l in script.splitlines() if "-o models/model.gguf " in l)
    check = "echo '" + digest + "  models/model.gguf' | sha256sum -c -"
    if check not in script:
        raise ValueError(tr('Model doğrulama komutu bulunamadı.'))
    get = line
    put = ""
    if entry["mode"] == "gcs":
        obj = object_info(d, entry)
        if obj:
            get = "curl -fsS --retry 3 -o models/model.gguf " + signed(entry, "GET")
        else:
            put = (
                "\ncurl -fsS --retry 2 -H 'x-goog-if-generation-match: 0' -H 'x-goog-meta-gcu-cache: "
                + entry["uid"]
                + "' -T models/model.gguf "
                + signed(entry, "PUT")
            )
    script = script.replace(check, check + put, 1)
    return script.replace(
        line, "if ! " + check + " >/dev/null 2>&1; then\n" + get + "\nfi", 1
    )


def destroy(entry):
    from . import guard

    d = cloud.config()
    cloud.verify(d)
    if (
        guard.current()
        or d["project"] != entry["project"]
        or not entry["managed"]
        or entry["in_use"]
    ):
        raise RuntimeError(tr('Depo kullanımda veya proje uyuşmuyor.'))
    if entry["mode"] == "pd":
        d["zone"] = cloud.valid_zone(entry["location"])
        api = guard.Compute(d)
        if check_disk(api, entry):
            guard.wait_insert(
                api, api.call("disks/" + entry["resource_name"], "DELETE")
            )
            if check_disk(api, entry):
                raise RuntimeError(tr('Disk silinmesi doğrulanamadı.'))
    else:
        obj = object_info(d, entry)
        if obj:
            if obj.get("metadata", {}).get("gcu-cache") != entry["uid"]:
                raise RuntimeError(tr('Nesnenin sahiplik etiketi değişmiş.'))
            object_info(d, entry, obj["generation"])
            if object_info(d, entry):
                raise RuntimeError(tr('Nesne hâlâ mevcut.'))
