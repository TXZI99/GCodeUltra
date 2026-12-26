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

from gcu import agent, cloud, core, credits, guard, service, storage

BILL = "ABCDEF-123456-ABCDEF"
D = dict(
    project="example-demo",
    zone="us-central1-b",
    billing=BILL,
    user="test@example.org",
)


class Storage070Tests(unittest.TestCase):
    def setUp(self):
        from language_fixture import use_language
        use_language(self, 'tr')
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "Proje"
        self.root.mkdir()
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.tmp)))
        stack.enter_context(patch.object(core, "HOME", self.tmp))
        stack.enter_context(patch.object(agent, "ROOT", self.root))
        for lib, names in [
            (cloud, ("HOME", "STATE")),
            (guard, ("HOME", "ACTIVE", "LEDGER", "LOG", "CANCEL", "HEARTBEAT", "STOP_AFTER_TASK")),
        ]:
            for n in names:
                stack.enter_context(
                    patch.object(lib, n, self.tmp if n == "HOME" else self.tmp / n)
                )

    def test_compare_and_budget_warnings(self):
        opts = storage.compare_options(40)
        by_mode = {o["mode"]: o for o in opts}
        self.assertEqual(by_mode["ephemeral"]["monthly_usd"], Decimal("0.00"))
        self.assertLess(by_mode["gcs"]["monthly_usd"], by_mode["pd"]["monthly_usd"])

        storage.set_budget("5.00")
        storage.register_stored_model("q2-q4_k_m", "pd", "us-central1-b", 60, "gcu-pd-1")
        bs = storage.budget_status()
        self.assertTrue(bs["exceeded"])
        self.assertIn("aşıldı", bs["warning"])

    def test_cleanup_separates_freed_space_and_pd_savings_and_protects_in_use(self):
        old_ts = int(time.time()) - 20 * 86400
        m_gcs = storage.register_stored_model("m1", "gcs", "us-central1", 50, "gs://b/m1", now=old_ts)
        m_pd = storage.register_stored_model("m2", "pd", "us-central1-b", 50, "gcu-pd-m2", now=old_ts)
        m_busy = storage.register_stored_model("m3", "gcs", "us-central1", 30, "gs://b/m3", now=old_ts)
        m_unmanaged = storage.register_stored_model(
            "m4", "gcs", "us-central1", 30, "gs://b/m4", now=old_ts, managed=False
        )
        storage.touch_stored_model(m_busy["id"], in_use=True, now=old_ts)

        storage.set_cleanup_days(14)
        prev = storage.cleanup_preview()
        cand_ids = {c["id"] for c in prev["candidates"]}
        self.assertEqual(cand_ids, {m_gcs["id"], m_pd["id"]})
        self.assertEqual(prev["freed_gib"], 100.0)
        # Only GCS yields direct monthly bill savings when deleting files (not fixed-size PD)
        self.assertEqual(prev["estimated_monthly_savings_usd"], Decimal("1.00"))
        self.assertIn("Persistent Disk", prev["note"])

        removed = storage.cleanup_execute([m_gcs["id"], m_busy["id"], m_unmanaged["id"]])
        self.assertEqual([r["id"] for r in removed], [m_gcs["id"]])

    def test_persistent_disk_attached_and_protected_on_vm_delete(self):
        d = dict(
            **D,
            sid="c" * 32,
            name="gcu-" + "c" * 16,
            id="999",
            rate="300",
            reserve="2000",
            minutes=60,
            protected=True,
            policy="wait",
            currency="TRY",
            storage_mode="pd",
            model_disk="gcu-models-us-central1-b",
            start=int(time.time()),
            end=int(time.time()) + 3600,
        )
        p = guard.payload(d, "ssh-ed25519 AAAA")
        self.assertEqual(len(p["disks"]), 2)
        self.assertTrue(p["disks"][0]["autoDelete"])
        self.assertFalse(p["disks"][1]["autoDelete"])
        self.assertFalse(p["disks"][1]["boot"])
        self.assertTrue(p["disks"][1]["source"].endswith("/disks/gcu-models-us-central1-b"))

        # VM delete verifies boot disk gone and NEVER calls delete on model_disk
        guard.write(d)
        vm_obj = dict(
            name=d["name"],
            id=d["id"],
            labels=guard.labels(d),
            disks=[
                dict(boot=True, autoDelete=True, source="/disks/" + d["name"]),
                dict(boot=False, autoDelete=False, source="/disks/" + d["model_disk"]),
            ],
            scheduling=p["scheduling"],
        )
        api = Mock()
        api.vm.side_effect = [vm_obj, None]
        api.call.return_value = None
        guard.remove(d, api)
        called_paths = [c.args[0] for c in api.call.call_args_list]
        self.assertIn("instances/" + d["name"], called_paths)
        self.assertIn("disks/" + d["name"], called_paths)
        self.assertNotIn("disks/" + d["model_disk"], called_paths)

    def test_smart_zone_prioritization_and_fallback_rejection(self):
        storage.register_stored_model("maya", "pd", "us-east1-b", 150, "gcu-pd-maya")
        zones = [
            ("us-west1-a", Decimal(100)),
            ("us-east1-b", Decimal(120)),
        ]
        pref, fb = storage.prioritize_zones(zones, "maya")
        self.assertEqual([z[0] for z in pref], ["us-east1-b"])
        self.assertEqual([z[0] for z in fb], ["us-west1-a"])

        # When preferred zone is full and user rejects BOLGE fallback, search stops without trying fallback!
        ui = Mock()
        ui.get_input.side_effect = ["UCRETLI", "BASLAT", "HAYIR"]
        tried_zones = []

        def fake_provision(attempt, rows, c, searching=False):
            tried_zones.append(attempt["zone"])
            return False

        with (
            patch.object(cloud, "verify"),
            patch.object(guard, "provision", side_effect=fake_provision),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(RuntimeError):
                guard.search(
                    ui,
                    dict(D, model="maya"),
                    zones,
                    60,
                    "wait",
                    False,
                    "TRY",
                    Decimal(2000),
                )
        self.assertEqual(tried_zones, ["us-east1-b"])

    def test_cli_storage_commands(self):
        ui = service.Interface()
        ui.get_input = lambda _: "TEMIZLE"
        old_ts = int(time.time()) - 10 * 86400
        storage.register_stored_model("m1", "gcs", "us-central1", 20, "gs://b/m1", now=old_ts)
        out = io.StringIO()
        with redirect_stdout(out):
            service.execute(self.root, "/storage compare 20", ui)
            service.execute(self.root, "/storage mode gcs", ui)
            service.execute(self.root, "/storage budget 8", ui)
            service.execute(self.root, "/storage cleanup 7", ui)
            service.execute(self.root, "/storage", ui)
            service.execute(self.root, "/storage prune", ui)
        text = out.getvalue()
        self.assertIn("Ekonomik Cloud Storage", text)
        self.assertIn("Depolama modu gcs", text)
        self.assertIn("1 kayıt temizlendi", text)


if __name__ == "__main__":
    unittest.main()
