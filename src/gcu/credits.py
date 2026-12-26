"""Read only the matching credit in a dedicated Google Cloud Console profile."""
from .i18n import tr

from datetime import datetime, timezone
from decimal import Decimal
import os, re, time
from pathlib import Path
from urllib.parse import urlsplit
from .core import Credit, HOME


class CreditError(RuntimeError):
    pass


def account(value):
    if not re.fullmatch(r"[A-Z0-9]{6}(?:-[A-Z0-9]{6}){2}", value):
        raise CreditError(tr('Faturalandırma kimliği geçersiz.'))
    return value


def url(billing):
    return f"https://console.cloud.google.com/billing/{account(billing)}/credits/all?hl=en&organizationId=0"


def money(text):
    s = re.sub(r"\s+", "", text)
    m = re.fullmatch(r"(₺|TRY|US\$|USD|€|EUR)(\d{1,3}(?:,\d{3})*|\d+)\.(\d\d)", s)
    if not m:
        raise CreditError(
            tr('Para birimi veya sayı biçimi belirsiz. İngilizce konsol gerekli.')
        )
    cur = {"₺": "TRY", "US$": "USD", "€": "EUR"}.get(m[1], m[1])
    return cur, Decimal(m[2].replace(",", "") + "." + m[3])


def day(value):
    months = "January February March April May June July August September October November December".split()
    m = re.fullmatch(r"([A-Za-z]+) (\d{1,2}), (\d{4})", value)
    if not m or m[1] not in months:
        raise CreditError(tr('Kredi tarihi okunamadı.'))
    return int(
        datetime(
            int(m[3]), months.index(m[1]) + 1, int(m[2]), tzinfo=timezone.utc
        ).timestamp()
    )


def parse_rows(page_url, rows, billing, project, now, eligible=False):
    if urlsplit(page_url)[:3] != urlsplit(url(billing))[:3]:
        raise CreditError(tr('Konsol hesabı veya sayfa farklı.'))
    matches = [
        r
        for r in rows
        if len(r) >= 10
        and r[0] == "Welcome credit"
        and r[6] == "Starter:Credit-" + billing
    ]
    if len(matches) != 1:
        raise CreditError(tr('Tek bir eşleşen Welcome credit bulunamadı.'))
    row = matches[0]
    if row[1] != "Available":
        raise CreditError(tr('Welcome credit kullanıma açık değil.'))
    currency, remaining = money(row[3])
    cur, original = money(row[4])
    if currency != cur or remaining > original or original <= 0:
        raise CreditError(tr('Kredi tutarları tutarsız.'))
    # Stop a day before the printed date to avoid relying on billing time zone.
    expiry = day(row[9]) - 86400
    if not day(row[8]) <= now < expiry:
        raise CreditError(tr('Kredi tarih aralığı veya son gün tamponu uygun değil.'))
    return Credit(billing, project, currency, remaining, now, expiry, eligible, True)


def chrome():
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(key):
            p = Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe"
            if p.is_file():
                return p
    raise CreditError(tr('Google Chrome bulunamadı.'))


def read(billing, project, interactive=False, eligible=False):
    from playwright.sync_api import sync_playwright

    dest = url(billing)
    profile = HOME / "billing-browser"
    profile.mkdir(parents=True, exist_ok=True)
    if interactive:
        import subprocess

        print(
            tr('GCU için açılan ayrı Chrome penceresinde hesabı doğrulayın. Krediler görününce yalnızca bu pencereyi kapatın.'),
            flush=True,
        )
        process = subprocess.Popen(
            [
                str(chrome()),
                "--user-data-dir=" + str(profile),
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-sync",
                "--disable-extensions",
                dest,
            ],
            cwd=HOME,
        )
        try:
            process.wait(timeout=300)
        except subprocess.TimeoutExpired:
            raise CreditError(
                tr('Chrome penceresini kapatıp Bakiyeyi yenile seçeneğini kullanın.')
            ) from None
    elif not (profile / "Default").exists():
        raise CreditError(tr('Önce gcu cloud credit ile Google kredi ekranını bağlayın.'))
    try:
        with sync_playwright() as engine:
            ctx = engine.chromium.launch_persistent_context(
                str(profile),
                executable_path=str(chrome()),
                headless=True,
                chromium_sandbox=True,
                accept_downloads=False,
                locale="en-US",
                args=["--disable-sync", "--disable-extensions"],
            )
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(dest, wait_until="domcontentloaded", timeout=30000)
                page.get_by_text("Welcome credit", exact=True).first.wait_for(
                    timeout=25000
                )
                rows = page.locator("tr").evaluate_all(
                    """rs=>rs.map(r=>Array.from(r.cells,c=>c.innerText.trim())).filter(r=>r[0]==='Welcome credit')"""
                )
                credit = parse_rows(
                    page.url, rows, billing, project, int(time.time()), eligible
                )
                from .cloud import save

                try:
                    save(
                        HOME / "balance.json",
                        dict(
                            billing=billing,
                            project=project,
                            balance=str(credit.balance),
                            currency=credit.currency,
                            checked=credit.checked_at,
                            expires=credit.expires + 86400,
                        ),
                    )
                except OSError:
                    pass
                return credit
            finally:
                ctx.close()
    except CreditError:
        raise
    except Exception:
        raise CreditError(
            tr('Kredi doğrulanamadı. Ayrı GCU Chrome oturumunda Google girişini tamamlayın. Erişim yoksa korumalı başlatma kapalıdır.')
        ) from None
