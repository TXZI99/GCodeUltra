"""Shared launch catalog. Worker revalidates every selection."""
from .i18n import tr

import json, re, hashlib
from .core import HOME
from .recipes import profiles, DB, BOOT, VLLM_BOOT, EXL3_BOOT
from . import models, maya

# Display, machine type, VRAM, cores, memory GiB, local SSD GiB, GPU SKU slot.
CARDS = {
    "g96": ("G4 · 96 GB", "g4-standard-48", 96, 48, 180, 1500, None),
    "g48": ("G4 · 48 GB", "g4-standard-24", 48, 24, 90, 750, None),
    "g24": ("G4 · 24 GB", "g4-standard-12", 24, 12, 45, 375, None),
    "g12": ("G4 · 12 GB", "g4-standard-6", 12, 6, 22, 0, None),
    "t4": ("T4 · 16 GB", "n1-standard-8", 16, 8, 30, 0, 0),
    "l4": ("L4 · 24 GB", "g2-standard-8", 24, 8, 32, 0, 1),
    "a40": ("A100 · 40 GB", "a2-highgpu-1g", 40, 12, 85, 0, 2),
    "a80": ("A100 · 80 GB", "a2-ultragpu-1g", 80, 12, 170, 375, 3),
    "h80": ("H100 · 80 GB", "a3-highgpu-1g", 80, 26, 234, 750, 4),
}
FRACTIONAL = {"g12", "g24", "g48"}
NAMES = [
    "Qwen2.5 Coder 7B",
    "Qwen2.5 Coder 14B",
    "Qwen3 Coder 30B",
    "Qwen3 Coder Next",
    "Qwen2.5 Coder 32B",
]


def card(d):
    return CARDS[d.get("gpu", "g96")]


def options(gpu):
    mem = CARDS[gpu][2]
    out = {}
    if mem == 96:
        out["maya"] = ("Maya · GLM 5.3 Flash", 131072, "EXL3 · 4.05 bpw", None)
    for size in sorted(profiles, reverse=True):
        if size > mem and not (size == 48 and mem == 40):
            continue
        for i, q, ctx in profiles[size]:
            key = f"q{i}-{q.lower()}"
            if key in out:
                continue
            repo, rev, files = DB[i]
            f = next(k for k in files if k.endswith("." + q + ".gguf"))
            weight, sha = files[f]
            if weight > mem * 2**30 * 0.87:
                continue
            out[key] = (
                NAMES[i] + " · " + q,
                ctx,
                f"{weight / 2**30:.1f} GiB",
                (repo, rev, f, sha, weight),
            )
    return out


def custom(info, gpu):
    if (
        not isinstance(info, (list, tuple))
        or len(info) not in (5, 6)
        or not all(isinstance(x, str) for x in info[:4])
    ):
        raise ValueError(tr('Geçersiz model verisi.'))
    repo, rev, f, sha, size = info[:5]
    engine = info[5] if len(info) == 6 else "llama.cpp"
    if engine not in ("llama.cpp", "vLLM", "ExLlamaV3"):
        raise ValueError(tr('Desteklenmeyen çalıştırıcı.'))
    if models.support_status(gpu, engine) == "unsupported":
        raise ValueError(tr('{} bu GPU ({}) üzerinde desteklenmiyor.', f'{engine}', f'{gpu}'))
    if (
        models.repo(repo) != repo
        or not re.fullmatch(r"[a-f0-9]{40}", rev)
        or type(size) != int
        or not 0 < size <= CARDS[gpu][2] * 2**30 * 0.85
    ):
        raise ValueError(tr('Geçersiz depo, sürüm veya VRAM kapasitesini aşan model.'))
    if engine == "llama.cpp":
        if (
            not re.fullmatch(r"[a-f0-9]{64}", sha)
            or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*\.gguf", f, re.ASCII)
            or ".." in f
            or re.search(r"-\d+-of-\d+\.gguf$", f)
            or size > CARDS[gpu][2] * 2**30 * 0.82
        ):
            raise ValueError(
                tr('Tek parçalı, sağlama toplamlı ve belleğe sığan GGUF gerekli.')
            )
        return (f[:-5], 8192, f"{size / 2**30:.1f} GiB", info)
    # ExLlamaV3 (EXL3) or vLLM (Safetensors / AWQ / GPTQ)
    fmt, detected_engine = models.detect_format(f)
    if detected_engine != engine:
        raise ValueError(tr('Model biçimi ile seçilen çalıştırıcı uyuşmuyor.'))
    label_name = f"{repo.split('/')[-1]} · {fmt.upper()} ({engine})"
    return (label_name, 16384, f"{size / 2**30:.1f} GiB", info)


def library(gpu):
    result = options(gpu)
    for path in (HOME / "models").glob("*.json"):
        try:
            info = json.loads(path.read_text(encoding="utf8"))
            if (
                path.stem
                == "hf-" + hashlib.sha256(json.dumps(info).encode()).hexdigest()[:16]
            ):
                result[path.stem] = custom(info, gpu)
        except (OSError, TypeError, ValueError):
            pass
    return result


def register(info, gpu):
    from .cloud import save

    custom(info, gpu)
    key = "hf-" + hashlib.sha256(json.dumps(info).encode()).hexdigest()[:16]
    folder = HOME / "models"
    folder.mkdir(parents=True, exist_ok=True)
    save(folder / (key + ".json"), info)
    return key


def select(d, args):
    args = list(args)
    if args and args[-1].startswith("profile="):
        gpu, key = args.pop()[8:].split("/", 1)
        if gpu not in CARDS or key not in library(gpu):
            raise ValueError(tr('Model veya GPU uyumsuz.'))
        d.update(gpu=gpu, model=key)
    if args and args[-1].startswith("tune="):
        raw = args.pop()[5:]
        for part in raw.split(","):
            if not part or ":" not in part:
                continue
            k, v = part.split(":", 1)
            if k == "ctx":
                ctx = int(v)
                if not 1024 <= ctx <= 131072:
                    raise ValueError(tr('Bağlam 1024–131072 arası olmalı.'))
                d["ctx"] = ctx
            elif k == "kv":
                if v not in ("f16", "fp16", "auto", "q8_0", "q4_0", "fp8", "k8v4"):
                    raise ValueError(tr('Geçersiz KV önbellek ayarı.'))
                d["kv_cache"] = v
            elif k == "ngl":
                ngl = int(v)
                if not 0 <= ngl <= 99:
                    raise ValueError(tr('GPU katman sayısı 0–99 arası olmalı.'))
                d["gpu_layers"] = ngl
            elif k == "spec":
                if v not in ("none", "ngram"):
                    raise ValueError(tr('Geçersiz speculative decoding seçeneği.'))
                d["speculative"] = v
    return args


def model_engine_and_size(d):
    gpu = d.get("gpu", "g96")
    key = d.get("model", "maya")
    name, default_ctx, _, info = library(gpu)[key]
    if info is None:
        return "maya", 154 * 2**30, default_ctx, name
    engine = info[5] if len(info) == 6 else "llama.cpp"
    weight = info[4]
    return engine, weight, default_ctx, name


def plan_vram(d):
    gpu = d.get("gpu", "g96")
    engine, weight, default_ctx, name = model_engine_and_size(d)
    ctx = int(d.get("ctx") or default_ctx)
    default_kv = "k8v4" if engine == "maya" else ("auto" if engine == "vLLM" else "q8_0")
    kv = str(d.get("kv_cache") or default_kv)
    spec = d.get("speculative", "none") != "none" or engine == "maya"
    plan = models.suggest_optimizations(
        weight, gpu, engine, ctx=ctx, kv_cache=kv, speculative=spec
    )
    plan["model_name"] = name
    plan["engine"] = engine
    plan["ctx"] = ctx
    plan["kv_cache"] = kv
    return plan


def recipe(d):
    gpu = d.get("gpu", "g96")
    key = d.get("model", "maya")
    name, default_ctx, size, info = library(gpu)[key]
    if info is None:
        return name, maya.SCRIPT, 260
    repo, rev, f, sha, weight = info[:5]
    engine = info[5] if len(info) == 6 else "llama.cpp"
    ctx = int(d.get("ctx") or default_ctx)
    if not 1024 <= ctx <= 131072:
        raise ValueError(tr('Bağlam 1024–131072 arası olmalı.'))
    alias = "g4-qwen-" + key
    if engine == "vLLM":
        fmt, _ = models.detect_format(f)
        kv = str(d.get("kv_cache") or "auto")
        if kv not in ("auto", "fp8"):
            kv = "auto"
        quant_flag = f"--quantization {fmt}" if fmt in ("awq", "gptq") else ""
        spec_flag = (
            "--speculative-model '[ngram]' --num-speculative-tokens 5 --ngram-prompt-lookup-max 4"
            if d.get("speculative") == "ngram"
            else ""
        )
        script = (
            VLLM_BOOT.replace("@REPO@", repo)
            .replace("@REV@", rev)
            .replace("@ALIAS@", alias)
            .replace("@CTX@", str(ctx))
            .replace("@KV@", kv)
            .replace("@QUANT@", quant_flag)
            .replace("@SPEC@", spec_flag)
        )
        return name, script, max(80, 60 + int(weight / 2**30))
    if engine == "ExLlamaV3":
        kv = str(d.get("kv_cache") or "fp16")
        if kv not in ("fp16", "q8_0", "q4_0"):
            kv = "fp16"
        script = (
            EXL3_BOOT.replace("@REPO@", repo)
            .replace("@REV@", rev)
            .replace("@ALIAS@", alias)
            .replace("@CTX@", str(ctx))
            .replace("@KV@", kv)
        )
        return name, script, max(80, 60 + int(weight / 2**30))
    url = f"https://huggingface.co/{repo}/resolve/{rev}/{f}?download=true"
    kv = str(d.get("kv_cache") or "q8_0")
    if kv not in ("f16", "q8_0", "q4_0"):
        kv = "q8_0"
    ngl = int(d.get("gpu_layers", 99))
    if not 0 <= ngl <= 99:
        raise ValueError(tr('GPU katman sayısı 0–99 arası olmalı.'))
    spec_flag = "--lookup-cache-dynamic /opt/g4/ngram.bin" if d.get("speculative") == "ngram" else ""
    script = (
        BOOT.replace("@URL@", url)
        .replace("@SHA@", sha)
        .replace("@CTX@", str(ctx))
        .replace("@KV@", kv)
        .replace("@NGL@", str(ngl))
        .replace("@SPEC@", spec_flag)
        .replace("@ALIAS@", alias)
    )
    return name, script, max(65, 55 + int(weight / 2**30))


def description(d):
    name, _, disk = recipe(d)
    return f"{card(d)[0]} Spot · {name} · {disk} GB"
