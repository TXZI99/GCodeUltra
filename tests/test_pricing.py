import unittest, sys, json, io
from unittest.mock import patch
from pathlib import Path
from decimal import Decimal as D

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gcu import pricing as p, guard


def data(sku, unit):
    return dict(
        name=f"skus/{sku}/price",
        currencyCode="TRY",
        skuPrices=[
            dict(
                consumptionModel="consumptionModels/7754-699E-0EBF",
                valueType="rate",
                rate=dict(
                    unitInfo=dict(unit=unit, unitQuantity=dict(value="1")),
                    tiers=[
                        dict(
                            startAmount=dict(value="0"),
                            listPrice=dict(currencyCode="TRY", units="1"),
                        )
                    ],
                ),
            )
        ],
    )


class Prices(unittest.TestCase):
    def test_region_totals(self):
        for region in ("us-central1", "europe-north1"):
            units = {k: item[1] for k, item in zip(p.G4[region] + [p.IP], p.ITEMS)}

            def fake(req, timeout):
                sku = req.full_url.split("/")[-2]
                return io.BytesIO(json.dumps(data(sku, units[sku])).encode())

            with (
                patch.object(p.cloud, "gc", return_value="fake"),
                patch.object(p.urllib.request, "urlopen", side_effect=fake),
                patch("builtins.print"),
            ):
                self.assertEqual(
                    p.quote(dict(zone=region + "-a", user="test"), "TRY"), D("278.84")
                )

    def test_mismatch(self):
        for sku, currency, unit in [
            ("wrong", "TRY", "h"),
            ("x", "USD", "h"),
            ("x", "TRY", "GiBy.h"),
        ]:
            with self.assertRaises(ValueError):
                p.parse(data("x", "h"), sku, currency, unit, False)

    def test_missing_price(self):
        j = data("x", "h")
        j["skuPrices"][0]["rate"]["tiers"][0]["listPrice"].pop("units")
        with self.assertRaises(ValueError):
            p.parse(j, "x", "TRY", "h", False)

    def test_start_blocked(self):
        with (
            patch.object(
                p.cloud,
                "config",
                return_value=dict(project="test-project", zone="us-central1-b"),
            ),
            patch.object(guard, "current", return_value=None),
            patch.object(guard, "socket"),
            patch.object(p.cloud, "verify"),
            patch.object(p.cloud, "inspect_zone"),
            patch.object(p, "quote", side_effect=RuntimeError("price offline")),
            patch.object(guard, "Compute") as api,
        ):
            with self.assertRaisesRegex(RuntimeError, "price offline"):
                guard.start(None, ["0", "TRY", "local", "2000"])
            api.assert_not_called()

    def test_rank_by_total_skip_missing(self):
        def price(token, currency, pair):
            sku, item = pair
            if sku == p.G4["us-east1"][0]:
                return D("10")
            if sku == p.G4["us-west1"][0]:
                return D("4")
            if sku == p.G4["us-central1"][1]:
                raise ValueError()
            return D("1")

        with (
            patch.object(
                p,
                "zones",
                return_value=[
                    "us-east1-c",
                    "us-west1-b",
                    "us-west1-c",
                    "us-central1-a",
                ],
            ),
            patch.object(p.cloud, "gc", return_value="fake"),
            patch.object(p, "item_price", side_effect=price),
            patch.object(p.time, "sleep"),
            patch("builtins.print"),
        ):
            rows = p.ranked({"user": "demo"}, "TRY")
            self.assertEqual(
                [r[0] for r in rows], ["us-west1-b", "us-west1-c", "us-east1-c"]
            )
            self.assertEqual(rows[0][1], D("10.80"))
