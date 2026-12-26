"""Public Hub metadata only. No remote code or model weights."""
from .i18n import tr

import json, re, urllib.request
from urllib.parse import urlsplit
from pathlib import PurePosixPath

GPU = {
    "G4 · 12 GB": 12,
    "G4 · 24 GB": 24,
    "G4 · 48 GB": 48,
    "G4 · 96 GB": 96,
    "T4 · 16 GB": 16,
    "L4 · 24 GB": 24,
    "A100 · 40 GB": 40,
    "A100 · 80 GB": 80,
    "H100 · 80 GB": 80,
}


def repo(value):
    value = value.strip()
    if value.startswith("https://"):
        u = urlsplit(value)
        if u.netloc != "huggingface.co" or u.query or u.fragment:
            raise ValueError(tr('Hugging Face depo bağlantısı gerekli.'))
        value = u.path.strip("/")
    if (
        not re.fullmatch(r"[\w-][\w.-]{0,95}/[\w-][\w.-]{0,95}", value, re.ASCII)
        or ".." in value
    ):
        raise ValueError(tr('Biçim: yayıncı/model'))
    return value


def catalog(data):
    config = data.get("config") or {}
    quant = (config.get("quantization_config") or {}).get("quant_method", "")
    items = {}
    for entry in data.get("siblings", []):
        path = entry["rfilename"]
        suffix = PurePosixPath(path).suffix.lower()
        if suffix == ".gguf":
            group = re.sub(r"-\d{5}-of-\d{5}\.gguf$", ".gguf", path, flags=re.I)
            engine = "llama.cpp"
        elif suffix in (".safetensors", ".exl3"):
            exl = (
                suffix == ".exl3"
                or "exl3" in (str(data.get("id", "")) + str(quant)).lower()
            )
            group = (
                str(PurePosixPath(path).parent)
                + " / "
                + ("EXL3" if exl else str(quant or "Safetensors"))
            )
            engine = "ExLlamaV3" if exl else "vLLM"
        else:
            continue
        prev = items.get(group, (engine, 0))[1]
        size = entry.get("size")
        items[group] = (
            engine,
            prev + size if isinstance(size, int) and prev is not None else None,
        )
    return items


def fetch(value):
    name = repo(value)
    with urllib.request.urlopen(
        "https://huggingface.co/api/models/" + name + "?blobs=true", timeout=12
    ) as response:
        data = json.loads(response.read(8000000))
    return data


def lookup(value, capacity):
    name = repo(value)
    data = fetch(name)
    items = catalog(data)
    lines = [
        name,
        tr('Lisans · ') + str((data.get("cardData") or {}).get("license", tr('Belirtilmemiş'))),
        tr('Yalnız ağırlık boyutu. Bağlam, KV ve çalışma alanı dahil değildir.\n'),
    ]
    for key, (engine, n) in sorted(items.items())[:80]:
        size = "?" if not n else f"{n / 2**30:.2f} GiB"
        note = (
            tr(' · VRAM üzerinde, daha küçük sürüm veya RAM desteği gerekli')
            if n and n > capacity * 2**30
            else ""
        )
        lines.extend([key, f"  {size}  ·  Aday: {engine}{note}"])
    if not items:
        lines.append(tr('Tanınan model dosyası bulunamadı.'))
    return "\n".join(lines)


KV_BYTES_PER_ELEMENT = {
    "f16": 2.0,
    "fp16": 2.0,
    "auto": 2.0,
    "q8_0": 1.05,
    "fp8": 1.0,
    "q4_0": 0.55,
    "k8v4": 0.80,
}

# Explicit verification status per (gpu_key, engine).
# Untested combinations are NEVER presented as verified.
SUPPORT_MATRIX = {
    "g96": {"llama.cpp": "verified", "maya": "verified", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "g48": {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "g24": {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "g12": {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "t4":  {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "unsupported", "vLLM": "experimental"},
    "l4":  {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "a40": {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "a80": {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
    "h80": {"llama.cpp": "experimental", "maya": "unsupported", "ExLlamaV3": "experimental", "vLLM": "experimental"},
}

# Approximate relative hourly cost index (for comparison when live pricing is unavailable)
# and relative decode speed tier.
GPU_COMPARE = {
    "g12": (12, 22, 1.0, tr('Giriş')),
    "t4":  (16, 30, 1.1, tr('Temel')),
    "g24": (24, 45, 1.8, tr('Orta')),
    "l4":  (24, 32, 2.0, tr('Orta-Hızlı')),
    "a40": (40, 85, 3.6, tr('Yüksek')),
    "g48": (48, 90, 3.4, tr('Yüksek')),
    "a80": (80, 170, 6.5, tr('Çok Yüksek')),
    "h80": (80, 234, 9.5, tr('En Hızlı')),
    "g96": (96, 180, 4.8, tr('En Geniş VRAM')),
}


def support_status(gpu: str, engine: str) -> str:
    return SUPPORT_MATRIX.get(gpu, {}).get(engine, "unsupported")


def detect_format(path_or_group: str, quant_method: str = "") -> tuple[str, str]:
    low = (path_or_group + " " + quant_method).lower()
    if ".gguf" in low:
        return "gguf", "llama.cpp"
    if "exl3" in low:
        return "exl3", "ExLlamaV3"
    if "awq" in low:
        return "awq", "vLLM"
    if "gptq" in low:
        return "gptq", "vLLM"
    if ".safetensors" in low or "safetensors" in low:
        return "safetensors", "vLLM"
    raise ValueError(tr('Desteklenmeyen model biçimi (GGUF, EXL3, AWQ, GPTQ, Safetensors).'))


def estimate_vram(
    weight_bytes: int,
    ctx: int = 16384,
    kv_cache: str = "q8_0",
    gpu_fraction: float = 1.0,
    speculative: bool = False,
    config: dict | None = None,
) -> dict:
    """Detailed VRAM breakdown in GiB. Marks approximate=True when model config is absent."""
    if weight_bytes <= 0 or ctx < 512 or not 0.0 < gpu_fraction <= 1.0:
        raise ValueError(tr('Geçersiz VRAM hesaplama parametreleri.'))
    kv_bpe = KV_BYTES_PER_ELEMENT.get(kv_cache.lower())
    if kv_bpe is None:
        raise ValueError(tr('Desteklenmeyen KV önbellek türü.'))

    weight_gib = weight_bytes / (2**30)
    gpu_weight_gib = weight_gib * gpu_fraction
    ram_offload_gib = weight_gib * (1.0 - gpu_fraction)

    approximate = True
    if isinstance(config, dict) and config.get("num_hidden_layers") and config.get("hidden_size"):
        layers = int(config["num_hidden_layers"])
        heads = int(config.get("num_attention_heads") or 32)
        kv_heads = int(config.get("num_key_value_heads") or heads)
        head_dim = int(config.get("head_dim") or (int(config["hidden_size"]) // max(1, heads)))
        kv_bytes = 2 * layers * kv_heads * head_dim * ctx * kv_bpe
        kv_gib = kv_bytes / (2**30)
        approximate = False
    else:
        # Conservative GQA heuristic scaled by model weight size
        scale = max(0.35, min(3.5, weight_gib / 16.0))
        kv_gib = (ctx / 8192.0) * 0.65 * (kv_bpe / 2.0) * scale

    draft_gib = 1.2 if speculative else 0.0
    overhead_gib = 1.4 + min(2.0, gpu_weight_gib * 0.04)
    total_vram_gib = round(gpu_weight_gib + kv_gib + draft_gib + overhead_gib, 2)
    return {
        "weights_gib": round(gpu_weight_gib, 2),
        "ram_offload_gib": round(ram_offload_gib, 2),
        "kv_gib": round(kv_gib, 2),
        "draft_gib": round(draft_gib, 2),
        "overhead_gib": round(overhead_gib, 2),
        "total_vram_gib": total_vram_gib,
        "approximate": approximate,
    }


def suggest_optimizations(
    weight_bytes: int,
    gpu_key: str,
    engine: str,
    ctx: int = 16384,
    kv_cache: str = "q8_0",
    speculative: bool = False,
    config: dict | None = None,
) -> dict:
    """Compare options when estimated VRAM exceeds GPU capacity. Never mutates settings."""
    gpu_vram, gpu_ram, base_cost, _ = GPU_COMPARE[gpu_key]
    current = estimate_vram(weight_bytes, ctx, kv_cache, 1.0, speculative, config)
    fits = current["total_vram_gib"] <= gpu_vram * 0.95
    suggestions = []
    if not fits:
        # 1. Shorter context length
        for shorter in (32768, 16384, 8192, 4096):
            if shorter < ctx:
                est = estimate_vram(weight_bytes, shorter, kv_cache, 1.0, speculative, config)
                if est["total_vram_gib"] <= gpu_vram * 0.95:
                    suggestions.append(
                        {
                            "kind": "context",
                            "label": tr('Bağlamı {} tokena düşür', f'{shorter:,}'),
                            "vram_gib": est["total_vram_gib"],
                            "perf": tr('Aynı hız, daha kısa hafıza'),
                            "cost": tr('Ek maliyet yok'),
                            "params": {"ctx": shorter},
                        }
                    )
                    break

        # 2. Lower KV cache precision
        target_kv = "q4_0" if engine == "llama.cpp" else ("fp8" if engine == "vLLM" else "k8v4")
        if kv_cache.lower() != target_kv:
            est = estimate_vram(weight_bytes, ctx, target_kv, 1.0, speculative, config)
            if est["total_vram_gib"] <= gpu_vram * 0.95:
                suggestions.append(
                    {
                        "kind": "kv_cache",
                        "label": tr('KV önbelleğini {} yap', f'{target_kv}'),
                        "vram_gib": est["total_vram_gib"],
                        "perf": tr('Hafif kalite farkı, aynı hız'),
                        "cost": tr('Ek maliyet yok'),
                        "params": {"kv_cache": target_kv},
                    }
                )

        # 3. Partial CPU/RAM offload (llama.cpp only)
        if engine == "llama.cpp":
            for frac in (0.75, 0.50):
                est = estimate_vram(weight_bytes, ctx, kv_cache, frac, False, config)
                if (
                    est["total_vram_gib"] <= gpu_vram * 0.95
                    and est["ram_offload_gib"] <= gpu_ram * 0.65
                ):
                    suggestions.append(
                        {
                            "kind": "offload",
                            "label": tr("Ağırlığın %{}'ini GPU, %{}'ini RAM'de çalıştır", f'{int(frac * 100)}', f'{int((1 - frac) * 100)}'),
                            "vram_gib": est["total_vram_gib"],
                            "ram_gib": est["ram_offload_gib"],
                            "perf": tr('Belirgin biçimde daha yavaş (PCIe/CPU)'),
                            "cost": tr('Ek maliyet yok'),
                            "params": {"gpu_fraction": frac},
                        }
                    )
                    break

        # 4. Larger GPU upgrade options
        for alt_gpu, (alt_vram, _alt_ram, alt_cost, tier) in sorted(
            GPU_COMPARE.items(), key=lambda kv: (kv[1][2], kv[1][0])
        ):
            if alt_vram <= gpu_vram or support_status(alt_gpu, engine) == "unsupported":
                continue
            if current["total_vram_gib"] <= alt_vram * 0.95:
                ratio = round(alt_cost / base_cost, 1)
                suggestions.append(
                    {
                        "kind": "gpu",
                        "label": tr('{} ({} GB VRAM) seç', f'{alt_gpu.upper()}', f'{alt_vram}'),
                        "vram_gib": current["total_vram_gib"],
                        "perf": tr('Tam GPU hızı ({})', f'{tier}'),
                        "cost": tr('~{}x saatlik maliyet', f'{ratio}'),
                        "params": {"gpu": alt_gpu},
                    }
                )
                if len([s for s in suggestions if s["kind"] == "gpu"]) >= 2:
                    break

    return {
        "fits": fits,
        "gpu_vram_gib": gpu_vram,
        "estimate": current,
        "support": support_status(gpu_key, engine),
        "suggestions": suggestions,
    }
