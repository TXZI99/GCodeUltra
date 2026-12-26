import sys
import threading
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from gcu.i18n import tr, reload_language
from gcu.service import execute, Interface, help_text
from gcu.core import Store
from gcu import VERSION, daemon, guard, presence


def stream_task(client, task_id, client_id, ui, control=True):
    import time

    seq = 0
    answered = set()
    try:
        while True:
            resp = client.events(task_id, after_seq=seq)
            if not resp.get("ok"):
                print(tr("Hata:"), resp.get("error", tr("Görev okunamadı.")))
                return 1
            task = resp.get("task") or {}
            for ev in resp.get("events", []):
                seq = max(seq, ev["seq"])
                kind = ev["kind"]
                payload = ev["payload"]
                if kind == "output":
                    print(payload.get("text", ""), flush=True)
                elif kind == "owner":
                    new_owner = payload.get("owner")
                    if new_owner != client_id and control:
                        control = False
                        print(
                            tr(
                                "Görev başka bir arayüz tarafından devralındı (salt okunur izleme)."
                            ),
                            flush=True,
                        )
                    elif new_owner == client_id:
                        control = True
                elif kind == "done":
                    return int(payload.get("exit_code", 0))
            pending = task.get("pending_prompt")
            if (
                pending
                and control
                and task.get("owner_client") == client_id
                and pending["prompt_id"] not in answered
            ):
                ans = ui.get_input(pending["message"])
                res = client.reply(task_id, client_id, pending["prompt_id"], ans)
                if res.get("ok"):
                    answered.add(pending["prompt_id"])
                else:
                    print(
                        tr("Uyarı:"),
                        res.get("error", tr("Yanıt iletilemedi.")),
                        flush=True,
                    )
            if task.get("status") in (
                "completed",
                "failed",
                "cancelled",
                "interrupted",
            ):
                return int(task.get("exit_code") or 0)
            time.sleep(0.12)
    except KeyboardInterrupt:
        print(
            tr(
                "\nGörev arka planda çalışmaya devam ediyor. /attach veya /takeover ile dönebilirsiniz."
            )
            if control
            else tr("\nCanlı izleme kapatıldı.")
        )
        return 0


def handle_cli_exit(root, ui, client_id):
    active = guard.current()
    if not active or not presence.is_last_client(client_id):
        return True
    print(
        tr(
            "\nAçık GPU oturumu var ({} · {}). Bu son GCU penceresi.",
            f"{active['name']}",
            f"{active['zone']}",
        )
    )
    print(
        tr(
            "  1) Sunucuyu hemen kapat (VM ve geçici diski sil)\n  2) Görev bitince kapat\n  3) Arka planda bırak\n  4) İptal (terminalde kal)"
        )
    )
    choice = ui.get_input(tr("Seçim [1/2/3/4]")).lower()
    if choice in ("1", "kapat", "sil"):
        execute(root, "cloud stop", ui)
        return guard.current() is None
    if choice in ("2", "gorev", "görev"):
        guard.arm_stop_after_task(True)
        print(tr("Görev tamamlanınca sunucu otomatik silinecek."))
        return True
    if choice in ("3", "arka", "birak", "bırak"):
        guard.set_background(True)
        print(tr("Sunucu arka planda bırakıldı. Üst süre ve kredi koruması sürer."))
        return True
    print(tr("Çıkış iptal edildi."))
    return False


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    args = sys.argv[1:]
    if args == ["--daemon"]:
        daemon.DaemonServer().serve_forever()
        return 0
    pipe = args[:1] == ["--worker"]
    if pipe:
        for f in [sys.stdin, sys.stdout, sys.stderr]:
            f.reconfigure(encoding="utf-8", errors="replace")
        root = Path(args[1])
        import json

        pipe, command = json.loads(input())
        args = [command]
    else:
        root = Path.cwd()
    if args == ["--version"]:
        print("GCodeUltra", VERSION)
        return
    if args == ["--help"]:
        print(help_text())
        return
    ui = Interface(pipe)
    interactive = not args and not pipe
    client_id = presence.register_client("cli") if interactive else None
    stopped = threading.Event()
    if client_id:

        def pulse():
            while not stopped.wait(15):
                try:
                    presence.touch_client(client_id, "cli")
                    guard.record_heartbeat()
                except Exception as exc:
                    print(tr("Bağlantı sinyali gönderilemedi:"), exc)

        ticker = threading.Thread(target=pulse, daemon=True)
        ticker.start()
    if interactive:
        print(
            "GCodeUltra  /  "
            + VERSION
            + "\n"
            + str(root)
            + tr(
                "\n/scan yerel · /help komutlar · Görev içeriği bağlı G4 modeline gönderilir."
            )
        )
        d_client = daemon.connect_if_running()
        if d_client:
            running_task = d_client.active(root)
            if running_task:
                print(
                    tr(
                        "Aktif görev var ({} · {}). Canlı izlemek için /attach, devralmak için /takeover yazın.",
                        f"{running_task['command']}",
                        f"{running_task['status']}",
                    )
                )
    try:
        while True:
            try:
                if args:
                    line = " ".join(args)
                else:
                    from prompt_toolkit import prompt

                    presence.touch_client(client_id, "cli")
                    if guard.current():
                        guard.record_heartbeat()
                    store = Store(root)
                    mode = store.mode()
                    store.close()
                    line = prompt("gcu · " + mode + " › ")
                reload_language()
                stripped = line.strip()
                if stripped in ("/exit", "/quit"):
                    if interactive and not handle_cli_exit(root, ui, client_id):
                        continue
                    break
                if stripped in ("/attach", "/watch"):
                    d_client = daemon.connect_if_running()
                    active_task = d_client.active(root) if d_client else None
                    if not active_task:
                        print(tr("Bu projede çalışan görev yok."))
                    else:
                        print(
                            tr(
                                "Canlı izleme · {} · {}",
                                f"{active_task['id']}",
                                f"{active_task['command']}",
                            )
                        )
                        stream_task(
                            d_client,
                            active_task["id"],
                            client_id or "cli-attach",
                            ui,
                            control=False,
                        )
                    if args:
                        break
                    continue
                if stripped in ("/takeover", "/devral"):
                    d_client = daemon.connect_if_running()
                    active_task = d_client.active(root) if d_client else None
                    if not active_task:
                        print(tr("Bu projede devralınacak aktif görev yok."))
                    else:
                        cid = client_id or presence.register_client("cli")
                        res = d_client.takeover(active_task["id"], cid)
                        if not res.get("ok"):
                            print(tr("Hata:"), res.get("error", tr("Devralınamadı.")))
                        else:
                            print(
                                tr(
                                    "Görev devralındı · {} · {}",
                                    f"{active_task['id']}",
                                    f"{active_task['command']}",
                                )
                            )
                            stream_task(
                                d_client, active_task["id"], cid, ui, control=True
                            )
                    if args:
                        break
                    continue
                if stripped == "/tasks":
                    d_client = daemon.connect_if_running()
                    tasks = d_client.list_tasks(root) if d_client else []
                    if not tasks:
                        print(tr("Ortak görev kaydı yok."))
                    else:
                        for t in tasks:
                            print(
                                f"{t['id']}  ·  {t['status']}  ·  {t['owner_client']}  ·  {t['command']}"
                            )
                    if args:
                        break
                    continue
                if stripped:
                    first = stripped.partition(" ")[0]
                    if interactive and first not in (
                        "/language",
                        "language",
                        "--language",
                        "/help",
                        "help",
                        "/status",
                        "status",
                        "/cloud",
                        "cloud",
                    ):
                        d_client = daemon.ensure_daemon()
                        res = d_client.submit(root, stripped, client_id)
                        if not res.get("ok"):
                            print(
                                tr("Hata:"),
                                res.get("error", tr("Görev başlatılamadı.")),
                            )
                        else:
                            stream_task(
                                d_client,
                                res["task"]["id"],
                                client_id,
                                ui,
                                control=True,
                            )
                    else:
                        execute(root, stripped, ui)
            except (EOFError, KeyboardInterrupt):
                print(tr("Durduruldu."))
                return 130
            except Exception as e:
                print(tr("Hata:"), e)
                if args:
                    return 1
            if args:
                break
    finally:
        stopped.set()
        if client_id:
            ticker.join(timeout=2)
        presence.unregister_client(client_id)


if __name__ == "__main__":
    sys.exit(main())
