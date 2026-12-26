import unittest, sys, tempfile, time
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu import fleet, guard, pricing, cloud


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for pkg in (cloud, fleet):
            p = patch.object(pkg, "HOME", self.tmp)
            p.start()
            self.addCleanup(p.stop)

    def test_matrix(self):
        for gpu, (_, machine, *rest) in fleet.CARDS.items():
            self.assertTrue(fleet.library(gpu))
            for key in fleet.library(gpu):
                d = dict(
                    zone="us-central1-b",
                    name="gcu-example",
                    sid="a" * 32,
                    minutes=55,
                    protected=True,
                )
                self.assertEqual(
                    fleet.select(d, ["other", "profile=" + gpu + "/" + key]), ["other"]
                )
                payload = guard.payload(d, "test")
                self.assertTrue(payload["machineType"].endswith("/" + machine))
                self.assertTrue(payload["disks"][0]["autoDelete"])
                self.assertEqual(
                    payload["scheduling"]["maxRunDuration"]["seconds"], "3300"
                )
                self.assertEqual(
                    payload["scheduling"]["instanceTerminationAction"], "DELETE"
                )
                self.assertEqual(
                    bool(payload["serviceAccounts"]), gpu in fleet.FRACTIONAL
                )
                self.assertEqual("guestAccelerators" in payload, gpu == "t4")
                script = payload["metadata"]["items"][-1]["value"]
                self.assertIn("G4LOG", script)
                self.assertNotIn("@SHA@", script)
                if key != "maya":
                    self.assertIn("g4-qwen-" + key, script)

    def test_hub(self):
        data = ["demo/repo", "d" * 40, "q/model.gguf", "a" * 64, 1000000000]
        key = fleet.register(data, "t4")
        self.assertIn(key, fleet.library("l4"))
        self.assertIn("/q/model.gguf", fleet.recipe(dict(gpu="l4", model=key))[1])
        for bad in ("../q.gguf", "split-00001-of-00002.gguf", "m'.gguf", "q.pt"):
            with self.assertRaises(ValueError):
                fleet.register(data[:2] + [bad] + data[3:], "l4")
        with self.assertRaises(ValueError):
            fleet.select({}, ["profile=l4/maya"])
        with self.assertRaises(ValueError):
            fleet.register(data[:-1] + [50 * 2**30], "t4")

    def test_pricing(self):
        for gpu in fleet.CARDS:
            d = dict(gpu=gpu, model=next(iter(fleet.library(gpu))))
            if gpu in fleet.FRACTIONAL:
                with self.assertRaises(ValueError):
                    pricing.parts(d, "us-central1")
                continue
            pairs = pricing.parts(d, "us-central1")
            self.assertEqual(pairs[1][1][2], fleet.CARDS[gpu][3])
            self.assertEqual(pairs[2][1][2], fleet.CARDS[gpu][4])
            self.assertEqual(
                pairs[3][1][2], Decimal(fleet.recipe(d)[2]) / pricing.MONTH
            )

    def test_incomplete_bulk(self):
        with patch.object(
            pricing, "catalog_prices", return_value={"a": ("h", Decimal("1.5"))}
        ):
            pair = ("a", ("GPU", "h", 2))
            self.assertEqual(
                pricing.bulk(
                    "", "TRY", {"ok": [pair], "bad": [pair, ("b", ("X", "h", 1))]}
                ),
                {"ok": [Decimal(3)]},
            )
