import io
import os
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack, redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cli_entry
from gcu import agent, cloud, core, credits, guard, presence, service

BILL = "ABCDEF-123456-ABCDEF"
D = dict(
    project="example-demo",
    zone="us-central1-b",
    billing=BILL,
    user="test@example.org",
)


def sample_session(**overrides):
    now = int(time.time())
    d = dict(
        **D,
        sid="b" * 32,
        name="gcu-" + "b" * 16,
        id="456",
        rate="300",
        reserve="2000",
        minutes=120,
        protected=True,
        policy="wait",
        offline_minutes=15,
        background=False,
        currency="TRY",
        start=now,
        end=now + 7200,
    )
    d.update(overrides)
    return d


def fake_vm(d, status="RUNNING"):
    return dict(
        name=d["name"],
        id=d["id"],
        status=status,
        labels=guard.labels(d),
        disks=[dict(autoDelete=True, boot=True, source="/disks/" + d["name"])],
        scheduling=guard.payload(d, "dummy")["scheduling"],
    )


def good_credit(now=1000, balance="5000"):
    return core.Credit(
        BILL, D["project"], "TRY", Decimal(balance), now, now + 86400, True, True
    )


class Safety040Tests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "Proje"
        self.root.mkdir()
        stack.enter_context(redirect_stdout(io.StringIO()))
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.tmp)))
        stack.enter_context(patch.object(core, "HOME", self.tmp))
        stack.enter_context(patch.object(agent, "ROOT", self.root))
        for lib, names in [
            (cloud, ("HOME", "STATE")),
            (guard, ("HOME", "ACTIVE", "LEDGER", "LOG", "HEARTBEAT", "STOP_AFTER_TASK")),
        ]:
            for n in names:
                stack.enter_context(
                    patch.object(lib, n, self.tmp if n == "HOME" else self.tmp / n)
                )
        stack.enter_context(
            patch("urllib.request.urlopen", side_effect=AssertionError("No network"))
        )
        stack.enter_context(
            patch.object(cloud, "gc", side_effect=AssertionError("No gcloud"))
        )

    def test_payload_injects_server_watchdog_and_metadata(self):
        presence.save_settings(offline_minutes=22)
        d = sample_session()
        d.pop("offline_minutes")
        p = guard.payload(d, "ssh-ed25519 AAAA")
        meta = {item["key"]: item["value"] for item in p["metadata"]["items"]}
        self.assertEqual(meta["gcu-offline-minutes"], "22")
        self.assertIn("OFFLINE_MINUTES=22", meta["startup-script"])
        self.assertIn("/opt/g4/offline-watchdog.sh", meta["startup-script"])
        self.assertIn("ClientAliveInterval 30", meta["startup-script"])
        self.assertIn("G4LOG OFFLINE TIMEOUT", meta["startup-script"])
        self.assertEqual(p["serviceAccounts"], [])

    def test_settings_command_persists_and_updates_active_session(self):
        d = sample_session(offline_minutes=15)
        guard.write(d)
        guard.command(None, "settings", ["offline", "7"])
        self.assertEqual(presence.load_settings()["offline_minutes"], 7)
        self.assertEqual(guard.current()["offline_minutes"], 7)

        guard.command(None, "settings", ["policy", "immediate"])
        self.assertEqual(presence.load_settings()["policy"], "immediate")

        with self.assertRaises(ValueError):
            guard.command(None, "settings", ["offline", "0"])
        with self.assertRaises(ValueError):
            guard.command(None, "settings", ["policy", "invalid"])

    def test_watch_disconnect_timeout_and_recovery_cancellation(self):
        # 1. Disconnect exceeds custom offline_minutes (5 min = 300s) -> deletes VM.
        d = sample_session(offline_minutes=5, protected=False)
        guard.write(d)
        now = d["start"]
        api = Mock()
        api.vm.side_effect = RuntimeError("Network unreachable")

        def advance(seconds):
            nonlocal now
            now += seconds
            if now > d["start"] + 400:
                raise SystemExit("watch did not trigger disconnect timeout")

        with (
            patch.object(guard, "Compute", return_value=api),
            patch.object(guard, "remove") as remove,
            patch("time.time", side_effect=lambda: now),
            patch("time.sleep", side_effect=advance),
        ):
            guard.watch(d)
            remove.assert_called_once()
            self.assertGreaterEqual(now - d["start"], 300)

        # 2. Connection recovers before 5 min -> timer resets, deletion cancelled!
        d2 = sample_session(offline_minutes=5, protected=False)
        guard.write(d2)
        now = d2["start"]
        calls = 0

        def flaky_vm():
            nonlocal calls
            calls += 1
            if calls <= 5:  # ~75s offline (< 300s)
                raise RuntimeError("Transient disconnect")
            if calls == 8:
                # Stop watch loop cleanly by clearing session externally
                guard.ACTIVE.unlink(missing_ok=True)
            return fake_vm(d2)

        api2 = Mock()
        api2.vm.side_effect = flaky_vm

        def advance2(seconds):
            nonlocal now
            now += seconds

        with (
            patch.object(guard, "Compute", return_value=api2),
            patch.object(guard, "remove") as remove2,
            patch("time.time", side_effect=lambda: now),
            patch("time.sleep", side_effect=advance2),
        ):
            guard.watch(d2)
            remove2.assert_not_called()

    def test_watch_stale_heartbeat_triggers_delete_unless_background(self):
        # Stale heartbeat (client vanished without background mode) -> deletes at offline_minutes
        d = sample_session(offline_minutes=2, protected=False, background=False)
        guard.write(d)
        now = d["start"]
        guard.record_heartbeat(d["sid"], now=now)
        api = Mock()
        api.vm.return_value = fake_vm(d)

        def advance(seconds):
            nonlocal now
            now += seconds
            if now > d["start"] + 200:
                raise SystemExit("stale heartbeat did not delete")

        with (
            patch.object(guard, "Compute", return_value=api),
            patch.object(guard, "remove") as remove,
            patch("time.time", side_effect=lambda: now),
            patch("time.sleep", side_effect=advance),
        ):
            guard.watch(d)
            remove.assert_called_once()
            self.assertGreaterEqual(now - d["start"], 120)

        # With background=True, stale heartbeat does NOT trigger local disconnect deletion
        d_bg = sample_session(offline_minutes=2, protected=False, background=True)
        guard.write(d_bg)
        now = d_bg["start"]
        guard.record_heartbeat(d_bg["sid"], now=now)
        api_bg = Mock()
        api_bg.vm.return_value = fake_vm(d_bg)

        def advance_bg(seconds):
            nonlocal now
            now += seconds
            if now >= d_bg["start"] + 180:
                guard.ACTIVE.unlink(missing_ok=True)

        with (
            patch.object(guard, "Compute", return_value=api_bg),
            patch.object(guard, "remove") as remove_bg,
            patch("time.time", side_effect=lambda: now),
            patch("time.sleep", side_effect=advance_bg),
        ):
            guard.watch(d_bg)
            remove_bg.assert_not_called()

    def test_watch_terminated_vm_cleans_up_vm_and_disk(self):
        d = sample_session(protected=False)
        guard.write(d)
        api = Mock()
        api.vm.return_value = fake_vm(d, status="TERMINATED")
        with (
            patch.object(guard, "Compute", return_value=api),
            patch.object(guard, "remove") as remove,
            patch("time.sleep"),
        ):
            guard.watch(d)
            remove.assert_called_once()

    def test_colliding_credit_and_connection_timers(self):
        # Connection timer (5 min = 300s) expires before credit timer (10 min = 600s)
        self.assertEqual(core.expired_reason(300, 300, offline_minutes=5, policy="wait"), "connection")
        # Credit immediate expires before connection (15 min)
        self.assertEqual(core.expired_reason(100, 1, offline_minutes=15, policy="immediate"), "credit")
        # Both crossed: whichever crossed earlier (larger overshoot) wins
        self.assertEqual(core.expired_reason(950, 610, offline_minutes=15, policy="wait"), "connection")
        self.assertEqual(core.expired_reason(905, 650, offline_minutes=15, policy="wait"), "credit")
        # Estimate policy disables credit expiry but connection expiry still works
        self.assertIsNone(core.expired_reason(899, 1200, offline_minutes=15, policy="estimate"))
        self.assertEqual(core.expired_reason(900, 1200, offline_minutes=15, policy="estimate"), "connection")

    def test_remove_refuses_success_when_disk_persists(self):
        d = sample_session()
        guard.write(d)
        api = Mock()
        api.vm.side_effect = [fake_vm(d)] + [None] * 40
        api.call.return_value = {"name": d["name"]}  # disk never disappears
        with patch("time.sleep"):
            with self.assertRaises(RuntimeError):
                guard.remove(d, api)
        # active.bin must NOT be cleared if deletion could not be verified
        self.assertIsNotNone(guard.current())

    def test_stop_after_task_triggers_on_service_completion(self):
        d = sample_session()
        guard.write(d)
        guard.arm_stop_after_task(True)
        self.assertTrue(guard.stop_after_task_armed(d))
        ui = service.Interface()
        with (
            patch.object(agent, "model", return_value="mock"),
            patch.object(agent, "request_turn", return_value={"content": "Merhaba!"}),
            patch.object(guard, "Compute") as api_cls,
        ):
            api = api_cls.return_value
            api.vm.side_effect = [fake_vm(d), None]
            api.call.return_value = None
            service.execute(self.root, "/chat selam", ui)
            api.call.assert_any_call("instances/" + d["name"], "DELETE")
            api.call.assert_any_call("disks/" + d["name"])
        self.assertIsNone(guard.current())
        self.assertFalse(guard.stop_after_task_armed())

    def test_last_window_presence_and_cli_exit_choices(self):
        c1 = presence.register_client("desktop")
        c2 = presence.register_client("cli")
        self.assertFalse(presence.is_last_client(c2))
        self.assertFalse(presence.is_last_client(c1))

        d = sample_session()
        guard.write(d)
        ui = Mock()
        # Another client (desktop) is open -> CLI exit does NOT prompt
        self.assertTrue(cli_entry.handle_cli_exit(self.root, ui, c2))
        ui.get_input.assert_not_called()

        # Desktop closes -> CLI is now the last window
        presence.unregister_client(c1)
        self.assertTrue(presence.is_last_client(c2))

        # Choice 4: cancel exit
        ui.get_input.return_value = "4"
        self.assertFalse(cli_entry.handle_cli_exit(self.root, ui, c2))

        # Choice 2: arm stop-after-task and exit
        ui.get_input.return_value = "2"
        self.assertTrue(cli_entry.handle_cli_exit(self.root, ui, c2))
        self.assertTrue(guard.stop_after_task_armed(d))

        # Choice 3: background mode and exit
        ui.get_input.return_value = "3"
        self.assertTrue(cli_entry.handle_cli_exit(self.root, ui, c2))
        self.assertTrue(guard.current()["background"])

        # Choice 1: stop immediately
        ui.get_input.side_effect = ["1", "SIL"]
        with patch.object(guard, "Compute") as api_cls:
            api = api_cls.return_value
            api.vm.side_effect = [fake_vm(d), None]
            api.call.return_value = None
            self.assertTrue(cli_entry.handle_cli_exit(self.root, ui, c2))
        self.assertIsNone(guard.current())
        presence.unregister_client(c2)

    def test_spot_preemption_resets_session_and_re_enables_credit_guard(self):
        # Paid session gets preempted by Spot (VM vanishes after creation)
        d = sample_session(protected=False, start=int(time.time()) - 300)
        guard.write(d)
        api = Mock()
        api.vm.return_value = None
        api.call.return_value = None
        with patch.object(guard, "Compute", return_value=api):
            guard.watch(d)
        self.assertIsNone(guard.current())

        # Next start defaults to protected=True and blocks if credit unreadable
        cloud.save(cloud.STATE, D)
        with (
            patch.object(cloud, "verify"),
            patch.object(cloud, "inspect_zone"),
            patch.object(guard, "socket"),
            patch.object(credits, "read", side_effect=credits.CreditError("no credit")),
            patch.object(guard, "Compute") as api2,
        ):
            with self.assertRaises(credits.CreditError):
                guard.start(None, ["30", "TRY", "300", "2000"])
            api2.assert_not_called()


if __name__ == "__main__":
    unittest.main()
