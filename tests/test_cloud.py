import tempfile, sys, time, unittest
from unittest.mock import Mock, patch
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu import cloud, guard, credits
from gcu.core import Credit

BILL = "ABCDEF-123456-ABCDEF"
D = dict(
    project="example-demo", zone="us-central1-b", billing=BILL, user="test@example.org"
)


def sample():
    return dict(
        **D,
        sid="a" * 32,
        name="gcu-" + "a" * 16,
        id="123",
        rate="300",
        reserve="2000",
        minutes=60,
        protected=True,
        policy="wait",
        currency="TRY",
        start=int(time.time()),
        end=int(time.time()) + 3600,
    )


def card(now=1000, balance="5000"):
    return Credit(
        BILL, D["project"], "TRY", Decimal(balance), now, now + 86400, True, True
    )


def row():
    return [
        "Welcome credit",
        "Available",
        "95%",
        "₺12,345.09",
        "₺13,000.00",
        "One-time",
        "Starter:Credit-" + BILL,
        "Restricted",
        "November 16, 2026",
        "February 15, 2027",
        "Net pricing",
    ]


def vm(d):
    return dict(
        name=d["name"],
        id=d["id"],
        labels=guard.labels(d),
        disks=[dict(autoDelete=True, boot=True, source="/disks/" + d["name"])],
        scheduling=guard.payload(d, "dummy")["scheduling"],
    )


class Tests(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(redirect_stdout(StringIO()))
        for lib, names in [
            (cloud, ("HOME", "STATE")),
            (guard, ("HOME", "ACTIVE", "LEDGER", "LOG", "HEARTBEAT", "STOP_AFTER_TASK", "CANCEL")),
            (guard.storage.core, ("HOME",)),
        ]:
            for n in names:
                stack.enter_context(
                    patch.object(lib, n, self.tmp if n == "HOME" else self.tmp / n)
                )
        self.no_network = stack.enter_context(
            patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("Network forbidden"),
            )
        )
        stack.enter_context(
            patch.object(cloud, "gc", side_effect=AssertionError("SDK forbidden"))
        )

    def parse(self, rows):
        return credits.parse_rows(
            credits.url(BILL),
            rows,
            BILL,
            "example-demo",
            credits.day("December 1, 2026"),
        )

    def test_currency(self):
        self.assertEqual(self.parse([row()]).balance, Decimal("12345.09"))
        self.assertFalse(self.parse([row()]).eligible)
        for s in ["₺1.234,56", "₺1,20", "₺1,222", "-₺3.00", "₺NaN", "$120.00"]:
            with self.assertRaises(credits.CreditError):
                credits.money(s)

    def test_mismatch(self):
        for index, value in [
            (0, "Developer credit"),
            (1, "Expired"),
            (6, "Starter:Credit-OTHER"),
            (9, "December 1, 2026"),
            (3, "₺13,999.99"),
            (4, "EUR14,000.00"),
        ]:
            r = row()
            r[index] = value
            with self.assertRaises(credits.CreditError):
                self.parse([r])
        with self.assertRaises(credits.CreditError):
            self.parse([row(), row()])
        with self.assertRaises(credits.CreditError):
            credits.parse_rows("https://example.org/", [row()], BILL, D["project"], 0)

    def test_budget_holds(self):
        d = sample()
        hold = dict(name="another", bill=BILL, currency="TRY", cost="300", until=2000)
        self.assertEqual(guard.ceiling(d, card(balance="2600"), 1000, [hold]), 60)
        self.assertEqual(guard.ceiling(d, card(balance="2000"), 1000, []), 0)
        self.assertEqual(guard.ceiling(d, card(), 1400, []), 0)
        self.assertEqual(guard.ceiling(d, card(), 1000, []), 600)

    def test_payload(self):
        d = sample()
        p = guard.payload(d, "pub")
        self.assertTrue(p["disks"][0]["autoDelete"])
        self.assertEqual(p["scheduling"]["instanceTerminationAction"], "DELETE")
        self.assertEqual(p["scheduling"]["maxRunDuration"]["seconds"], "3600")
        self.assertEqual(p["serviceAccounts"], [])
        d["minutes"] = 0
        with self.assertRaises(ValueError):
            guard.payload(d, "pub")

    def test_only_our_resources(self):
        d = sample()
        for field, val in [
            ("labels", {}),
            ("id", "777"),
            ("name", "other"),
            ("disks", []),
        ]:
            resource = vm(d)
            resource[field] = val
            api = Mock()
            api.vm.return_value = resource
            with self.assertRaises(RuntimeError):
                guard.remove(d, api)
            api.call.assert_not_called()

    def test_delete_and_verify_disk(self):
        d = sample()
        guard.write(d)
        api = Mock()
        api.vm.side_effect = [vm(d), None]
        api.call.return_value = None
        guard.remove(d, api)
        api.call.assert_any_call("instances/" + d["name"], "DELETE")
        api.call.assert_any_call("disks/" + d["name"])
        self.assertIsNone(guard.current())

    def test_guard_actions(self):
        for reason in ["balance", "immediate", "ttl", "timer", "missing10", "identity"]:
            d = sample()
            guard.write(d)
            if reason == "ttl":
                d["end"] = 0
            if reason == "immediate":
                d["policy"] = "immediate"
            api = Mock()
            api.vm.return_value = vm(d)
            if reason == "timer":
                api.vm.return_value["scheduling"] = {}
            now = int(time.time())

            def advance(seconds):
                nonlocal now
                now += seconds
                if now > d["start"] + 650:
                    raise SystemExit("watch did not stop")

            with (
                patch.object(guard, "Compute", return_value=api),
                patch.object(guard, "remove") as remove,
                patch.object(cloud, "billing", return_value=BILL),
                patch.object(
                    cloud,
                    "active",
                    return_value="other" if reason == "identity" else d["user"],
                ),
                patch.object(
                    credits,
                    "read",
                    side_effect=credits.CreditError()
                    if reason in ("immediate", "missing10")
                    else None,
                    return_value=card(now, "100"),
                ),
                patch("time.time", side_effect=lambda: now),
                patch("time.sleep", side_effect=advance),
            ):
                guard.watch(d)
                remove.assert_called_once()
                if reason == "missing10":
                    self.assertGreaterEqual(now - d["start"], 600)

    def test_setup_existing(self):
        replies = [
            dict(projectId=D["project"], lifecycleState="ACTIVE"),
            [dict(config=dict(name="compute.googleapis.com"))],
        ]
        with (
            patch.object(cloud, "gc", side_effect=replies),
            patch.object(cloud, "inspect_zone"),
            patch.object(cloud, "billing", return_value=BILL),
            patch.object(cloud, "active", return_value=D["user"]),
        ):
            cloud.setup(None, D["project"], D["zone"])
            self.assertEqual(cloud.config(), D)

    def test_create_flow(self):
        ui = Mock()
        ui.get_input.side_effect = ["OLUSTUR", "1", "BAGLA", "ETKINLESTIR"]
        replies = [
            {},
            dict(projectId=D["project"], lifecycleState="ACTIVE"),
            [dict(open=True, displayName="demo", name="billingAccounts/" + BILL)],
            {},
            [],
            {},
            [dict(config=dict(name="compute.googleapis.com"))],
        ]
        with (
            patch.object(cloud, "gc", side_effect=replies) as gc,
            patch.object(cloud, "inspect_zone"),
            patch.object(cloud, "billing", side_effect=["", BILL, BILL]),
            patch.object(cloud, "active", return_value=D["user"]),
        ):
            cloud.setup(ui, D["project"], D["zone"], True)
            self.assertEqual(cloud.config(), D)
            self.assertEqual(gc.call_count, 7)

    def test_deny_no_credit(self):
        cloud.save(cloud.STATE, D)
        with (
            patch.object(cloud, "verify"),
            patch.object(cloud, "inspect_zone"),
            patch.object(credits, "read", side_effect=credits.CreditError()),
            patch.object(guard, "Compute") as api,
            patch.object(guard, "socket") as sock,
        ):
            with self.assertRaises(credits.CreditError):
                guard.start(None, ["30", "TRY", "300", "2000"])
            api.assert_not_called()

    def test_paid_needs_consent(self):
        ui = Mock()
        ui.get_input.return_value = "H"
        cloud.save(cloud.STATE, D)
        with (
            patch.object(cloud, "verify"),
            patch.object(cloud, "inspect_zone"),
            patch.object(guard, "Compute") as api,
            patch.object(guard, "socket"),
        ):
            with self.assertRaises(RuntimeError):
                guard.start(ui, ["30", "TRY", "300", "2000", "wait", "paid"])
            api.assert_not_called()

    def test_injection(self):
        for p in ["test&whoami", "--help", "a/a", "bad name", "../example"]:
            with self.assertRaises(ValueError):
                cloud.valid_project(p)

    def test_preview_readonly(self):
        with ExitStack() as stack:
            for obj, key, val in [
                (cloud, "config", D.copy()),
                (cloud, "verify", None),
                (guard, "current", None),
                (guard, "holds", []),
                (credits, "read", card(int(time.time()))),
            ]:
                stack.enter_context(patch.object(obj, key, return_value=val))
            api = stack.enter_context(patch.object(guard, "Compute"))
            for reserve, expected in [
                ("2000", "Süre uygun"),
                ("4900", "Başlatma engellenir"),
            ]:
                with redirect_stdout(StringIO()) as out:
                    guard.preview(["60", "TRY", "300", reserve])
                self.assertIn(expected, out.getvalue())
            api.assert_not_called()

    def test_auto_duration_cloud_and_early_stop(self):
        cloud.save(cloud.STATE, D)
        ui = Mock()
        ui.get_input.side_effect = ["KAPSAM", "BASLAT"]

        def key(args, **kwargs):
            Path(args[-1] + ".pub").write_text("test")

        now = int(time.time())
        with (
            patch.object(cloud, "verify"),
            patch.object(cloud, "inspect_zone"),
            patch.object(guard, "socket"),
            patch.object(guard.sp, "run", side_effect=key),
            patch.object(guard, "Compute") as api,
            patch.object(guard, "launch_watch") as watcher,
            patch.object(credits, "read", return_value=card(now, "13963.75")),
            patch("time.time", return_value=now) as clock,
        ):
            api.return_value.call.return_value = {"name": "fake"}
            guard.start(ui, ["0", "TRY", "300", "2000"])
            d = guard.current()
            self.assertEqual(d["minutes"], 1440)  # sample credit expires tomorrow
            self.assertEqual(d["end"], now + 86400)
            scheduling = api.return_value.call.call_args.args[2]["scheduling"]
            self.assertEqual(scheduling["maxRunDuration"]["seconds"], "86400")
            self.assertEqual(scheduling["instanceTerminationAction"], "DELETE")
            watcher.assert_called_once()
            clock.return_value = now + 601
            guard.clear(d)
            self.assertEqual(Decimal(guard.holds(d, now)[0]["cost"]), Decimal("55"))
            self.assertIsNone(guard.current())

    def test_auto_budget(self):
        from dataclasses import replace

        d = sample()
        c = replace(card(1000, "13963.75"), expires=1000 + 86400 * 50)
        self.assertEqual(guard.ceiling(d, c, 1000, []), 2392)
        with (
            patch.object(cloud, "config", return_value=D.copy()),
            patch.object(guard, "Compute") as api,
        ):
            with self.assertRaises(ValueError):
                guard.start(None, ["0", "TRY", "300", "2000", "wait", "paid"])
            api.assert_not_called()

    def test_zero_budget_never_starts(self):
        cloud.save(cloud.STATE, D)
        ui = Mock()
        ui.get_input.return_value = "KAPSAM"
        with (
            patch.object(cloud, "verify"),
            patch.object(cloud, "inspect_zone"),
            patch.object(guard, "socket"),
            patch.object(guard, "Compute") as api,
            patch.object(credits, "read", return_value=card(int(time.time()), "2000")),
        ):
            with self.assertRaises(RuntimeError):
                guard.start(ui, ["0", "TRY", "300", "2000"])
            api.assert_not_called()

    def test_search_fallback(self):
        for scenario in ("capacity", "timeout", "disk", "cancel", "quota"):
            with self.subTest(scenario=scenario), ExitStack() as stack:
                stack.enter_context(patch.object(guard, "CANCEL", self.tmp / "stop"))
                guard.CANCEL.unlink(missing_ok=True)
                stack.enter_context(patch.object(cloud, "verify"))
                stack.enter_context(patch.object(cloud, "confirm"))
                stack.enter_context(
                    patch.object(
                        credits, "read", return_value=card(int(time.time()), "3200")
                    )
                )
                stack.enter_context(patch.object(guard.time, "sleep"))

                def key(args, **kwargs):
                    Path(args[-1] + ".pub").write_text("test")

                stack.enter_context(patch.object(guard.sp, "run", side_effect=key))
                watcher = stack.enter_context(patch.object(guard, "launch_watch"))
                api = stack.enter_context(patch.object(guard, "Compute"))
                api.return_value.vm.return_value = None
                zones = [
                    ("us-west1-a", Decimal(100)),
                    ("us-west1-b", Decimal(120)),
                    ("us-east1-b", Decimal(150)),
                ]
                calls = []

                def reply(path, *args):
                    if path.startswith("disks/"):
                        return {"name": "disk"} if scenario == "disk" else None
                    if path.startswith("operations/"):
                        if scenario == "cancel":
                            guard.cancel()
                        return dict(
                            status="DONE",
                            error=dict(
                                errors=[
                                    dict(
                                        code="ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS"
                                    )
                                ]
                            ),
                        )
                    calls.append(args[1])
                    if len(calls) == 1:
                        if scenario == "timeout":
                            raise TimeoutError()
                        if scenario == "quota":
                            raise guard.CapacityError("QUOTA_EXCEEDED")
                        return dict(name="first", status="RUNNING")
                    return dict(name="second", status="DONE", targetId="42")

                api.return_value.call.side_effect = reply

                def run():
                    guard.search(
                        None, D.copy(), zones, 0, "wait", True, "TRY", Decimal(2000)
                    )

                if scenario in ("timeout", "cancel", "disk"):
                    with self.assertRaises((RuntimeError, TimeoutError)):
                        run()
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(
                        watcher.call_count, 0 if scenario == "cancel" else 1
                    )
                else:
                    run()
                    self.assertEqual(len(calls), 2)
                    watcher.assert_called_once()
                    active = guard.current()
                    self.assertEqual(active["zone"], "us-west1-b")
                    self.assertEqual(active["minutes"], 600)
                    self.assertEqual(active["rate"], "120")
                    self.assertEqual(len(guard.holds(active, time.time())), 1)
                guard.ACTIVE.unlink(missing_ok=True)
                guard.LEDGER.unlink(missing_ok=True)

    def test_reprice_next_round(self):
        with (
            patch.object(guard, "CANCEL", self.tmp / "stop"),
            patch.object(cloud, "verify"),
            patch.object(cloud, "confirm"),
            patch.object(guard.time, "sleep"),
            patch.object(
                guard.pricing, "ranked", return_value=[("us-east1-b", Decimal(90))]
            ) as refresh,
            patch.object(guard, "provision", side_effect=[False, True]) as provision,
        ):
            guard.search(
                None,
                D.copy(),
                [("us-west1-a", Decimal(100))],
                60,
                "wait",
                False,
                "TRY",
                Decimal(2000),
            )
            refresh.assert_called_once()
            self.assertEqual(provision.call_args.args[0]["zone"], "us-east1-b")
