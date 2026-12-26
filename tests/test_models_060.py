import io
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gcu import agent, cloud, core, fleet, models, service


class Models060Tests(unittest.TestCase):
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
        stack.enter_context(patch.object(cloud, "HOME", self.tmp))
        stack.enter_context(patch.object(fleet, "HOME", self.tmp))
        stack.enter_context(patch.object(agent, "ROOT", self.root))

    def test_vram_estimate_exact_vs_heuristic_and_kv_scaling(self):
        cfg = {
            "num_hidden_layers": 32,
            "hidden_size": 4096,
            "num_attention_heads": 32,
            "num_key_value_heads": 8,
        }
        exact_f16 = models.estimate_vram(10 * 2**30, ctx=16384, kv_cache="f16", config=cfg)
        exact_q4 = models.estimate_vram(10 * 2**30, ctx=16384, kv_cache="q4_0", config=cfg)
        approx = models.estimate_vram(10 * 2**30, ctx=16384, kv_cache="q8_0", speculative=True)

        self.assertFalse(exact_f16["approximate"])
        self.assertTrue(approx["approximate"])
        self.assertGreater(exact_f16["kv_gib"], exact_q4["kv_gib"])
        self.assertGreater(approx["draft_gib"], 0)

    def test_suggest_optimizations_when_vram_exceeded(self):
        # 20 GiB weights on 24 GiB GPU with 65536 ctx and f16 KV -> overflows 24 GiB
        plan = models.suggest_optimizations(
            20 * 2**30,
            gpu_key="l4",
            engine="llama.cpp",
            ctx=65536,
            kv_cache="f16",
            speculative=False,
        )
        self.assertFalse(plan["fits"])
        kinds = {s["kind"] for s in plan["suggestions"]}
        self.assertIn("gpu", kinds)
        self.assertTrue(kinds & {"context", "kv_cache", "offload"})
        self.assertEqual(plan["support"], "experimental")

    def test_vllm_and_exl3_custom_registration_and_scripts(self):
        rev = "a" * 40
        vllm_info = ["Qwen/Qwen2.5-Coder-7B-Instruct-AWQ", rev, ". / awq", "", 5 * 2**30, "vLLM"]
        vllm_key = fleet.register(vllm_info, "l4")
        self.assertIn(vllm_key, fleet.library("l4"))
        _, script, disk = fleet.recipe(
            {"gpu": "l4", "model": vllm_key, "ctx": 32768, "kv_cache": "fp8", "speculative": "ngram"}
        )
        self.assertIn("vllm/vllm-openai", script)
        self.assertIn("--quantization awq", script)
        self.assertIn("--max-model-len 32768", script)
        self.assertIn("--kv-cache-dtype fp8", script)
        self.assertIn("--speculative-model", script)
        self.assertNotIn("trust-remote-code", script)
        self.assertGreaterEqual(disk, 65)

        exl3_info = ["demo/Model-EXL3", rev, ". / EXL3", "", 10 * 2**30, "ExLlamaV3"]
        # ExLlamaV3 is unsupported on T4
        with self.assertRaises(ValueError):
            fleet.register(exl3_info, "t4")
        exl3_key = fleet.register(exl3_info, "l4")
        _, exl_script, _ = fleet.recipe(
            {"gpu": "l4", "model": exl3_key, "ctx": 16384, "kv_cache": "q8_0"}
        )
        self.assertIn("exllamav3.server", exl_script)
        self.assertIn("--max-seq-len 16384", exl_script)
        self.assertIn("--cache-mode q8_0", exl_script)

    def test_llama_tuning_parsed_via_select(self):
        d = {}
        rest = fleet.select(
            d,
            [
                "60",
                "TRY",
                "tune=ctx:32768,kv:q4_0,ngl:40,spec:ngram",
                "profile=g24/q2-q4_k_m",
            ],
        )
        self.assertEqual(rest, ["60", "TRY"])
        self.assertEqual(d["ctx"], 32768)
        self.assertEqual(d["kv_cache"], "q4_0")
        self.assertEqual(d["gpu_layers"], 40)
        self.assertEqual(d["speculative"], "ngram")
        _, script, _ = fleet.recipe(d)
        self.assertIn("-c 32768", script)
        self.assertIn("-ngl 40", script)
        self.assertIn("-ctk q4_0 -ctv q4_0", script)
        self.assertIn("--lookup-cache-dynamic", script)

    def test_cli_vram_and_matrix_commands(self):
        ui = service.Interface()
        out = io.StringIO()
        with redirect_stdout(out):
            service.execute(self.root, "/vram g24 q2-q4_k_m 65536 f16", ui)
            service.execute(self.root, "/matrix", ui)
        text = out.getvalue()
        self.assertIn("VRAM:", text)
        self.assertIn("Önerilen seçenekler", text)
        self.assertIn("G4 · 96 GB", text)
        self.assertIn("verified", text)
        self.assertIn("experimental", text)
        self.assertIn("vLLM", text)


if __name__ == "__main__":
    unittest.main()
