"""Model storage options (ephemeral, GCS, Persistent Disk), budgets, and cleanup."""
from .i18n import tr

import json
import os
import tempfile
import time
from decimal import Decimal as D
from pathlib import Path

from . import core

MODES = ("ephemeral", "gcs", "pd")
VALID_CLEANUP_DAYS = (0, 1, 3, 7, 14, 30)

# Approximate Google Cloud monthly storage rates (USD / GiB / month).
RATE_USD_PER_GIB_MONTH = {
    "ephemeral": D("0.00"),
    "gcs": D("0.020"),  # Cloud Storage Standard (regional)
    "pd": D("0.100"),   # Compute Engine pd-balanced
}


def state_path() -> Path:
    return core.HOME / "storage.json"


def _default_state() -> dict:
    return {
        "mode": "ephemeral",
        "monthly_budget_usd": "10.00",
        "cleanup_days": 14,
        "models": [],
    }


def _atomic_save(data: dict):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, dir=path.parent, encoding="utf8"
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, path)


def load_state() -> dict:
    state = _default_state()
    path = state_path()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf8"))
            if isinstance(raw, dict):
                if raw.get("mode") in MODES:
                    state["mode"] = raw["mode"]
                if raw.get("cleanup_days") in VALID_CLEANUP_DAYS:
                    state["cleanup_days"] = int(raw["cleanup_days"])
                if "monthly_budget_usd" in raw:
                    D(str(raw["monthly_budget_usd"]))
                    state["monthly_budget_usd"] = str(raw["monthly_budget_usd"])
                if isinstance(raw.get("models"), list):
                    state["models"] = raw["models"]
        except Exception:
            pass
    return state


def set_mode(mode: str) -> dict:
    if mode not in MODES:
        raise ValueError(tr('Geçersiz depolama modu (ephemeral|gcs|pd).'))
    state = load_state()
    state["mode"] = mode
    _atomic_save(state)
    return state


def set_budget(monthly_budget_usd) -> dict:
    val = D(str(monthly_budget_usd).replace(",", "."))
    if not val.is_finite() or val < 0:
        raise ValueError(tr('Aylık depolama bütçesi sıfır veya pozitif olmalı.'))
    state = load_state()
    state["monthly_budget_usd"] = f"{val:.2f}"
    _atomic_save(state)
    return state


def set_cleanup_days(days: int) -> dict:
    val = int(days)
    if val not in VALID_CLEANUP_DAYS:
        raise ValueError(tr('Otomatik temizlik süresi 0, 1, 3, 7, 14 veya 30 gün olmalı.'))
    state = load_state()
    state["cleanup_days"] = val
    _atomic_save(state)
    return state


def compare_options(size_gib: float) -> list[dict]:
    if size_gib <= 0:
        raise ValueError(tr('Model boyutu pozitif olmalı.'))
    sz = D(str(round(size_gib, 2)))
    disk_sz = max(D("50"), sz + D("15"))
    return [
        {
            "mode": "ephemeral",
            "label": tr('Geçici disk (Varsayılan)'),
            "monthly_usd": D("0.00"),
            "startup": tr('Her oturumda yeniden indirilir (~3–8 dk)'),
            "persists": False,
            "note": tr('Oturum kapanınca silinir; aylık depolama ücreti oluşmaz.'),
        },
        {
            "mode": "gcs",
            "label": tr('Ekonomik Cloud Storage'),
            "monthly_usd": (sz * RATE_USD_PER_GIB_MONTH["gcs"]).quantize(D("0.01")),
            "startup": tr('Bölge içi hızlı aktarım (~1–2 dk)'),
            "persists": True,
            "note": tr('Sunucu kapansa da ücret sürer. Model silindikçe fatura doğrudan düşer.'),
        },
        {
            "mode": "pd",
            "label": tr('Hızlı Persistent Disk'),
            "monthly_usd": (disk_sz * RATE_USD_PER_GIB_MONTH["pd"]).quantize(D("0.01")),
            "startup": tr('Anında bağlanır (~15–30 sn, indirme yok)'),
            "persists": True,
            "note": tr('Sunucu kapansa da sabit disk kapasitesi ücretlenir. Dosya silmek tek başına faturayı düşürmez; disk silinmelidir.'),
        },
    ]


def register_stored_model(
    model_key: str,
    mode: str,
    location: str,
    size_gib: float,
    resource_name: str,
    now: int | None = None,
    managed: bool = True,
) -> dict:
    if mode not in ("gcs", "pd"):
        raise ValueError(tr('Kalıcı depolama için gcs veya pd gerekli.'))
    ts = int(time.time() if now is None else now)
    state = load_state()
    entry = {
        "id": f"{mode}:{location}:{model_key}",
        "model_key": model_key,
        "mode": mode,
        "location": location,
        "size_gib": round(float(size_gib), 2),
        "resource_name": resource_name,
        "last_used": ts,
        "in_use": False,
        "managed": bool(managed),
    }
    state["models"] = [m for m in state["models"] if m["id"] != entry["id"]]
    state["models"].append(entry)
    _atomic_save(state)
    return entry


def touch_stored_model(entry_id: str, in_use: bool | None = None, now: int | None = None):
    state = load_state()
    ts = int(time.time() if now is None else now)
    for m in state["models"]:
        if m["id"] == entry_id:
            m["last_used"] = ts
            if in_use is not None:
                m["in_use"] = bool(in_use)
    _atomic_save(state)


def monthly_cost_usd(entry: dict) -> D:
    mode = entry.get("mode", "ephemeral")
    size = D(str(entry.get("size_gib", 0)))
    return (size * RATE_USD_PER_GIB_MONTH.get(mode, D("0"))).quantize(D("0.01"))


def budget_status(state: dict | None = None) -> dict:
    st = state or load_state()
    total = sum((monthly_cost_usd(m) for m in st["models"]), D("0.00"))
    budget = D(str(st["monthly_budget_usd"]))
    warning = None
    if budget > 0 and total > budget:
        warning = tr('Aylık depolama bütçesi aşıldı ({} / {} USD).', f'{total}', f'{budget}')
    elif budget > 0 and total >= budget * D("0.80"):
        warning = tr("Aylık depolama bütçesinin %80'ine ulaşıldı ({} / {} USD).", f'{total}', f'{budget}')
    return {
        "total_monthly_usd": total,
        "budget_usd": budget,
        "exceeded": budget > 0 and total > budget,
        "warning": warning,
        "count": len(st["models"]),
    }


def cleanup_preview(now: int | None = None, delete_disk: bool = False) -> dict:
    """List managed, unused models exceeding cleanup_days.
    Separately reports freed GiB and actual monthly bill savings."""
    st = load_state()
    days = st["cleanup_days"]
    if days == 0:
        return {
            "enabled": False,
            "candidates": [],
            "freed_gib": 0.0,
            "estimated_monthly_savings_usd": D("0.00"),
            "note": tr('Otomatik temizlik kapalı.'),
        }
    ts = int(time.time() if now is None else now)
    cutoff = ts - days * 86400
    candidates = [
        m
        for m in st["models"]
        if m.get("managed") and not m.get("in_use") and int(m.get("last_used", ts)) <= cutoff
    ]
    freed_gib = round(sum(float(m.get("size_gib", 0)) for m in candidates), 2)
    savings = D("0.00")
    has_pd_files_only = False
    for m in candidates:
        if m.get("mode") == "gcs" or (m.get("mode") == "pd" and delete_disk):
            savings += monthly_cost_usd(m)
        elif m.get("mode") == "pd":
            has_pd_files_only = True
    note = (
        tr("Sabit kapasiteli Persistent Disk'te dosya silmek boş alan açar ancak tek başına faturayı düşürmez; fatura tasarrufu için diskin kendisi silinmelidir.")
        if has_pd_files_only
        else tr('Silinen nesneler aylık depolama faturasını doğrudan düşürür.')
    )
    return {
        "enabled": True,
        "cleanup_days": days,
        "candidates": candidates,
        "freed_gib": freed_gib,
        "estimated_monthly_savings_usd": savings.quantize(D("0.01")),
        "note": note,
    }


def cleanup_execute(candidate_ids: list[str]) -> list[dict]:
    """Remove only managed, unused models explicitly confirmed by the user."""
    st = load_state()
    id_set = set(candidate_ids)
    removed = []
    kept = []
    for m in st["models"]:
        if m["id"] in id_set and m.get("managed") and not m.get("in_use"):
            if m.get("uid"):
                from . import cache
                cache.destroy(m)
            removed.append(m)
        else:
            kept.append(m)
    st["models"] = kept
    _atomic_save(st)
    return removed


def prioritize_zones(candidates: list[tuple], model_key: str | None, entries=None) -> tuple[list[tuple], list[tuple]]:
    """Split candidate (zone, rate) list into (preferred_with_stored_model, fallback_needs_redownload)."""
    if not model_key:
        return [], list(candidates)
    st = load_state()
    stored = [m for m in (st["models"] if entries is None else entries) if m.get("model_key") == model_key]
    if not stored:
        return [], list(candidates)
    pd_zones = {m["location"] for m in stored if m.get("mode") == "pd"}
    gcs_regions = {m["location"] for m in stored if m.get("mode") == "gcs"}
    preferred = []
    fallback = []
    for item in candidates:
        zone = item[0]
        region = zone.rsplit("-", 1)[0]
        if zone in pd_zones or region in gcs_regions:
            preferred.append(item)
        else:
            fallback.append(item)
    return preferred, fallback
