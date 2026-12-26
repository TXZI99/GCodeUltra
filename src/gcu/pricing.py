"""Public Google Cloud list rates, bound to the actual GCU G4 payload."""
from .i18n import tr

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D, ROUND_CEILING
import json, time, urllib.request
from . import cloud, fleet, other_skus as sku
from .sku_ids import G4

MACHINE = "g4-standard-48"
DISK_GIB = 260
# GiBy.mo in the Compute catalog uses 2,678,400 seconds per GiB.
MONTH = D(744)
ITEMS = (
    ("GPU", "h", 1),
    ("48 vCPU", "h", 48),
    ("180 GiB RAM", "GiBy.h", 180),
    ("Hyperdisk", "GiBy.mo", DISK_GIB / MONTH),
    (tr('Yerel SSD'), "GiBy.mo", 1500 / MONTH),
    ("IPv4", "h", 1),
)
IP = "4AF8-7C1F-39C4"


def parse(data, sku, currency, unit, allow_zero):
    if data["name"] != f"skus/{sku}/price" or data["currencyCode"] != currency:
        raise ValueError()
    (default,) = (
        p
        for p in data["skuPrices"]
        if p["consumptionModel"] == "consumptionModels/7754-699E-0EBF"
    )
    info = default["rate"]["unitInfo"]
    (tier,) = default["rate"]["tiers"]
    if (
        default["valueType"] != "rate"
        or info["unit"] != unit
        or D(info["unitQuantity"]["value"]) != 1
        or D(tier["startAmount"]["value"]) != 0
    ):
        raise ValueError()
    money = tier["listPrice"]
    value = D(money.get("units", 0)) + D(money.get("nanos", 0)) / 10**9
    if (
        money["currencyCode"] != currency
        or not value.is_finite()
        or value < 0
        or (not value and not allow_zero)
    ):
        raise ValueError()
    return value


def item_price(token, currency, pair):
    sku, (label, unit, count) = pair
    req = urllib.request.Request(
        f"https://cloudbilling.googleapis.com/v2beta/skus/{sku}/price?currencyCode={currency}",
        headers={"Authorization": "Bearer " + token},
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return (
            parse(json.load(response), sku, currency, unit, label == tr('Yerel SSD'))
            * count
        )


def parts(d, region):
    label, machine, mem, cores, ram, local, slot = fleet.card(d)
    if d.get("gpu") in fleet.FRACTIONAL:
        raise ValueError(
            tr('Paylaşımlı G4 fiyatı doğrulanamadı. Tek konum ve elle saatlik tutar seçin.')
        )
    disk = fleet.recipe(d)[2]
    if slot is None:
        ids = G4[region]
    else:
        cpu, memory = sku.CPU_RAM[machine.split("-")[0]]
        ids = [sku.GPU_SKUS[slot][region], cpu[region], memory[region], sku.PD[region]]
        if local:
            ids.append(sku.SSD[region])
    items = [
        ITEMS[0],
        (f"{cores} vCPU", "h", cores),
        (f"{ram} GiB RAM", "GiBy.h", ram),
        ("Disk", "GiBy.mo", disk / MONTH),
    ]
    if local:
        items.append((tr('Yerel SSD'), "GiBy.mo", local / MONTH))
    return list(zip(ids, items, strict=True))


def catalog_prices(token, currency, wanted):
    """Bulk public rates, avoiding one pricing request per region and SKU."""
    from urllib.parse import urlencode
    import gzip

    params = dict(currencyCode=currency, pageSize=5000)
    results = {}
    while True:
        url = (
            "https://cloudbilling.googleapis.com/v1/services/6F81-5844-456A/skus?"
            + urlencode(params)
        )
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": "Bearer " + token,
                "User-Agent": "GCU (gzip)",
                "Accept-Encoding": "gzip",
            },
        )
        try:
            response = urllib.request.urlopen(req, timeout=45)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise RuntimeError(
                    tr('Google fiyat sorgusu kotası doldu. Eski fiyat kullanılmadı. Birkaç dakika sonra tekrar dene.')
                ) from None
            raise
        with response:
            body = response.read()
            if body.startswith(bytes([31, 139])):
                body = gzip.decompress(body)
            page = json.loads(body)
        for item in page["skus"]:
            key = item["skuId"]
            if key not in wanted:
                continue
            expr = item["pricingInfo"][-1]["pricingExpression"]
            if len(expr["tieredRates"]) != 1:
                continue
            tier = expr["tieredRates"][0]
            price = tier["unitPrice"]
            if tier["startUsageAmount"] != 0 or price["currencyCode"] != currency:
                continue
            results[key] = (
                expr["usageUnit"],
                D(price.get("units", 0)) + D(price.get("nanos", 0)) / 10**9,
            )
        if not page.get("nextPageToken") or wanted <= results.keys():
            return results
        params["pageToken"] = page["nextPageToken"]


def bulk(token, currency, groups):
    rates = catalog_prices(
        token, currency, {key for pairs in groups.values() for key, _ in pairs}
    )
    out = {}
    for region, pairs in groups.items():
        costs = []
        for key, (label, unit, count) in pairs:
            actual, rate = rates.get(key, (None, None))
            if actual != unit or rate < 0 or (not rate and label != tr('Yerel SSD')):
                break
            costs.append(rate * count)
        else:
            out[region] = costs
    return out


def quote(d, currency):
    region = cloud.valid_zone(d["zone"]).rsplit("-", 1)[0]
    if currency not in ("TRY", "USD", "EUR"):
        raise ValueError(tr('GPU Spot için bu bölge veya para birimi desteklenmiyor.'))
    token = cloud.gc("auth", "print-access-token", "--account=" + d["user"], raw=True)

    pairs = parts(d, region) + [(IP, ITEMS[-1])]
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            costs = list(
                pool.map(
                    lambda pair: item_price(token, currency, pair),
                    pairs,
                )
            )
    except Exception:
        costs = bulk(token, currency, {region: pairs}).get(region)
    if not costs:
        raise RuntimeError(
            tr('Google Cloud Spot fiyatı doğrulanamadı. Cloud Billing API erişimini ve bağlantıyı kontrol edin. Otomatik hesap yapılmadı.')
        ) from None
    total = sum(costs)
    rate = (total * D("1.20")).quantize(D("0.01"), rounding=ROUND_CEILING)
    print(
        f"Google Cloud · {region} · {fleet.card(d)[1]} Spot · {time.strftime('%Y-%m-%d %H:%M %Z')}"
    )
    print(
        " · ".join(
            f"{item[0]} {cost:.2f}"
            for item, cost in zip([item for _, item in pairs], costs)
        )
    )
    print(
        tr('Liste {} {}/sa · %20 güvenlik payıyla {} {}/sa. Trafik ve vergi hariç.', f'{total:.2f}', f'{currency}', f'{rate}', f'{currency}'),
        flush=True,
    )
    return rate


def zones(d, token):
    from urllib.parse import urlencode

    url = (
        "https://compute.googleapis.com/compute/v1/projects/"
        + cloud.valid_project(d["project"])
        + "/aggregated/machineTypes?"
    )
    params = {
        "filter": "name=" + fleet.card(d)[1],
        "fields": "nextPageToken,items/*/machineTypes(name,zone)",
    }
    found = set()
    while True:
        req = urllib.request.Request(
            url + urlencode(params), headers={"Authorization": "Bearer " + token}
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.load(response)
        for item in data["items"].values():
            for m in item.get("machineTypes", []):
                if m["name"] == fleet.card(d)[1]:
                    found.add(cloud.valid_zone(m["zone"]))
        if not data.get("nextPageToken"):
            if d.get("gpu") == "t4":
                accelerators = cloud.gc(
                    "compute",
                    "accelerator-types",
                    "list",
                    "--filter=name=nvidia-tesla-t4",
                    "--project=" + d["project"],
                )
                found.intersection_update(
                    a["zone"].split("/")[-1]
                    for a in accelerators
                    if a["name"] == "nvidia-tesla-t4"
                )
            return sorted(found)
        params["pageToken"] = data["nextPageToken"]


def ranked(d, currency):
    if currency not in ("TRY", "USD", "EUR"):
        raise ValueError(tr('Geçersiz para birimi.'))
    print(tr('GPU Spot konumları ve güncel Google fiyatları sorgulanıyor…'), flush=True)
    token = cloud.gc("auth", "print-access-token", "--account=" + d["user"], raw=True)
    locations = zones(d, token)
    regions = sorted({z.rsplit("-", 1)[0] for z in locations})

    def read(pair):
        for attempt in range(3):
            try:
                return item_price(token, currency, pair)
            except Exception:
                if attempt < 2:
                    time.sleep(2**attempt)
        return None

    prices = {}
    if len(regions) > 4:
        groups = {}
        for region in regions:
            try:
                groups[region] = parts(d, region) + [(IP, ITEMS[-1])]
            except KeyError:
                continue
        prices = {r: sum(vals) for r, vals in bulk(token, currency, groups).items()}
        for region in sorted(set(regions) - set(prices)):
            print(region, tr('· fiyat eksik, atlandı.'))
    else:
        with ThreadPoolExecutor(max_workers=10) as pool:
            ip = pool.submit(read, (IP, ITEMS[-1]))
            jobs = {}
            for r in regions:
                try:
                    pairs = parts(d, r)
                except KeyError:
                    continue
                jobs[r] = [pool.submit(read, pair) for pair in pairs]
            for r in regions:
                values = [job.result() for job in jobs.get(r, [])] + [ip.result()]
                if r not in jobs or None in values:
                    print(r, tr('· fiyat eksik, atlandı.'), flush=True)
                    continue
                prices[r] = sum(values)
    if not prices:
        raise RuntimeError(tr('GPU Spot için güncel bölge fiyatı doğrulanamadı.'))
    result = []
    print(
        tr('{}/{} bölge · {}/sa · liste ve %20 paylı tutar · trafik ve vergi hariç', f'{len(prices)}', f'{len(regions)}', f'{currency}')
    )
    for region in sorted(prices, key=lambda r: (prices[r], r)):
        total = prices[region]
        rate = (total * D("1.20")).quantize(D(".01"), rounding=ROUND_CEILING)
        group = [z for z in locations if z.rsplit("-", 1)[0] == region]
        print(f"{region} · {total:.2f} → {rate} · {len(group)} konum", flush=True)
        result.extend((z, rate) for z in group)
    return result
