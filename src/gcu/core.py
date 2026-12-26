"""Per-project coordination. No cloud credentials or shell invocation."""

from .i18n import tr

import contextlib, hashlib, msvcrt, os, sqlite3, time
from pathlib import Path
from decimal import Decimal, ROUND_FLOOR
from dataclasses import dataclass

MODES = ("Auto", "Manual", "Handsfree")
HOME = Path(os.environ["LOCALAPPDATA"]) / "GCodeUltra"


def identity(root):
    return hashlib.sha256(
        os.path.normcase(str(Path(root).resolve())).encode()
    ).hexdigest()


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError(tr("Proje klasörü seçin."))
        HOME.mkdir(parents=True, exist_ok=True)
        self.key = identity(self.root)
        self.db = sqlite3.connect(HOME / "projects.db", timeout=4)
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, mode TEXT DEFAULT 'Auto', updated REAL, path TEXT)"
            )
            self.db.execute(
                "INSERT OR IGNORE INTO projects(id,path,updated) VALUES(?,?,?)",
                (self.key, str(self.root), time.time()),
            )

    @contextlib.contextmanager
    def exclusive(self):
        with (HOME / (self.key + ".lock")).open("a+b") as f:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise RuntimeError(
                    tr("Bu projede aktif görev var. Tamamlanınca tekrar deneyin.")
                ) from None
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def mode(self):
        return self.db.execute(
            "SELECT mode FROM projects WHERE id=?", (self.key,)
        ).fetchone()[0]

    def set_mode(self, value):
        if value not in MODES:
            raise ValueError(tr("Bilinmeyen izin modu."))
        with self.db:
            self.db.execute(
                "UPDATE projects SET mode=?,updated=? WHERE id=?",
                (value, time.time(), self.key),
            )

    def close(self):
        self.db.close()


@dataclass(frozen=True)
class Credit:
    account: str
    project: str
    currency: str
    balance: Decimal
    checked_at: int
    expires: int
    eligible: bool
    verified: bool


def protected_minutes(
    credit, account, project, currency, reserve, hourly, now, max_age=3600
):
    """Pure decision logic. Only a verified provider can supply a credit.
    A manual cost estimate must never substitute for the provider."""
    if not isinstance(credit, Credit) or not credit.verified or not credit.eligible:
        return 0
    if not all((account, project, currency)) or (account, project, currency) != (
        credit.account,
        credit.project,
        credit.currency,
    ):
        return 0
    if not 0 <= now - credit.checked_at < max_age or credit.expires <= now:
        return 0
    if not all(
        isinstance(x, Decimal) and x.is_finite() and x > 0
        for x in (reserve, hourly, credit.balance)
    ):
        return 0
    minutes = int(
        ((credit.balance - reserve) * 60 / hourly).to_integral_value(
            rounding=ROUND_FLOOR
        )
    )
    return max(0, min(minutes, int((credit.expires - now) // 60)))


def expired_reason(disconnected, unverified, offline_minutes=15, policy="wait"):
    if offline_minutes <= 0 or policy not in ("wait", "immediate", "estimate"):
        raise ValueError(tr("Geçersiz seçenek"))
    conn_limit = offline_minutes * 60
    conn_over = (
        disconnected - conn_limit
        if disconnected is not None and disconnected >= conn_limit
        else None
    )
    cred_over = None
    if unverified is not None:
        if policy == "immediate":
            cred_over = unverified
        elif policy == "wait" and unverified >= 600:
            cred_over = unverified - 600
    if conn_over is not None and cred_over is not None:
        return "connection" if conn_over >= cred_over else "credit"
    if conn_over is not None:
        return "connection"
    if cred_over is not None:
        return "credit"
    return None


def overview(root):
    from .agent import allowed
    from collections import Counter

    kinds = Counter()
    size = 0
    count = 0
    omitted = 0
    start = time.monotonic()
    for parent, dirs, files in os.walk(root, followlinks=False):
        parent = Path(parent)
        dirs[:] = [
            d
            for d in dirs
            if allowed(d)
            and not (parent / d).is_symlink()
            and not (parent / d).is_junction()
        ]
        for name in files:
            f = parent / name
            if not allowed(name) or f.is_symlink():
                continue
            try:
                stat = f.stat()
                if stat.st_nlink != 1:
                    continue
                size += stat.st_size
            except OSError:
                omitted += 1
                continue
            count += 1
            kinds[f.suffix.lower()[:18] or tr("uzantısız")] += 1
            if count >= 50000:
                break
        if count >= 50000 or time.monotonic() - start > 10:
            break
    else:
        return count, size, kinds, omitted, False
    return count, size, kinds, omitted, True


def scan(root):
    count, size, kinds, omitted, partial = overview(root)
    return "\n".join(
        [
            tr("{}  ·  1 dosya  ·  {} MiB", Path(root).name, f"{size / 1048576:.1f}")
            if count == 1 and not partial
            else tr(
                "{}  ·  {} dosya  ·  {} MiB",
                Path(root).name,
                count,
                f"{size / 1048576:.1f}",
            )
            + (tr("  (kısmi)") if partial else ""),
            tr("Dosya türleri"),
            *(f"  {ext:16} {n}" for ext, n in kinds.most_common(10)),
            tr(
                "Okunamayan: {}  ·  Gizli dosyalar ve derleme dizinleri hariç.",
                f"{omitted}",
            ),
            tr("Yalnızca yerel tarama yapıldı. Model kullanılmadı."),
        ]
    )
