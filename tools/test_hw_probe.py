"""Tests for the local-models hw_probe.py with synthetic machines and a synthetic catalog. Run: python tools/test_hw_probe.py"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "plugins" / "agentjig" / "skills" / "local-models" / "scripts"
sys.path.insert(0, str(HERE))
import hw_probe as hp  # noqa: E402

CAT = [  # all synthetic entries are verified + licensed unless stated
    {"id": "tiny-1b", "role": "general", "params_b": 1, "q4_size_gb": 0.8, "ollama_tag": "t:1b", "hf_repo": "x/t1", "vllm_supported": True, "license": "Apache-2.0", "verified": True},
    {"id": "mid-8b", "role": "general", "params_b": 8, "q4_size_gb": 5.0, "ollama_tag": "m:8b", "hf_repo": "x/m8", "vllm_supported": True, "license": "Apache-2.0", "verified": True},
    {"id": "big-32b", "role": "general", "params_b": 32, "q4_size_gb": 20.0, "ollama_tag": "b:32b", "hf_repo": "x/b32", "vllm_supported": True, "license": "Apache-2.0", "verified": True},
    {"id": "emb", "role": "embedding", "params_b": 0.1, "q4_size_gb": 0.3, "ollama_tag": "e", "hf_repo": "x/e", "vllm_supported": False, "license": "Apache-2.0", "verified": True},
    {"id": "whisper-s", "role": "speech-to-text", "params_b": 0.24, "q4_size_gb": 0.5, "ollama_tag": None, "hf_repo": "x/w", "vllm_supported": False, "license": "MIT", "verified": True},
]


def machine(os_="windows", ram=16, gpus=(), apple=False, wsl=False):
    return {"os": os_, "os_release": "", "arch": "arm64" if apple else "x86_64", "wsl": wsl, "apple_silicon": apple,
            "cpu": "test", "cores": 8, "ram_gb": ram, "disk_free_gb": 100, "gpus": list(gpus), "runtimes": {}}


NV8 = {"vendor": "nvidia", "name": "RTX 8GB", "vram_gb": 8.0}
NV24 = {"vendor": "nvidia", "name": "RTX 24GB", "vram_gb": 24.0}


class Recommend(unittest.TestCase):
    def row(self, rec, mid):
        return next(r for r in rec["rows"] if r["id"] == mid)

    def test_windows_no_gpu_16gb(self):
        rec = hp.recommend(machine(), CAT)
        self.assertEqual(self.row(rec, "mid-8b")["runtime"], "ollama")
        self.assertTrue(self.row(rec, "mid-8b")["placement"].startswith("cpu"))
        self.assertFalse(self.row(rec, "big-32b")["fits"])                    # 25+ GB > 8 GB CPU budget
        self.assertIn("not recommended", rec["vllm_note"])
        self.assertEqual(rec["picks"]["general"], "mid-8b")
        self.assertEqual(rec["picks"]["general-fast"], "mid-8b")

    def test_picks_prefer_small_routers_and_verified_models(self):
        cat = CAT + [{"id": "r-small", "role": "router", "params_b": 0.4, "q4_size_gb": 0.3, "ollama_tag": "r", "license": "Apache-2.0", "verified": True},
                     {"id": "r-big", "role": "router", "params_b": 4.0, "q4_size_gb": 2.5, "ollama_tag": "rb", "license": "Apache-2.0", "verified": True},
                     {"id": "unverified-9b", "role": "general", "params_b": 9, "q4_size_gb": 5.5, "ollama_tag": "u", "license": None, "verified": False}]
        rec = hp.recommend(machine(ram=64, gpus=[NV24], os_="windows"), cat)
        self.assertEqual(rec["picks"]["router"], "r-small")
        cat2 = cat + [{"id": "decider", "role": "router", "params_b": 0.3, "q4_size_gb": 0.2, "ollama_tag": "d", "license": "Apache-2.0",
                       "verified": True, "system_one": True}]
        self.assertEqual(hp.recommend(machine(ram=64), cat2)["picks"]["router"], "decider")   # decision model preferred
        self.assertNotEqual(rec["picks"]["general"], "unverified-9b")

    def test_windows_nvidia_native_never_vllm(self):
        rec = hp.recommend(machine(gpus=[NV8]), CAT)
        self.assertEqual(self.row(rec, "mid-8b")["runtime"], "ollama")          # native Windows: no vLLM
        self.assertIn("gpu", self.row(rec, "mid-8b")["placement"])

    def test_wsl_or_linux_with_nvidia_uses_vllm_when_it_fits(self):
        rec = hp.recommend(machine(os_="linux", wsl=True, ram=32, gpus=[NV24]), CAT)
        self.assertEqual(self.row(rec, "mid-8b")["runtime"], "vllm")
        self.assertFalse(self.row(rec, "big-32b")["fits"])                    # ≈27.6 GB > 24 GB VRAM and > 16 GB CPU budget
        self.assertIn("usable", rec["vllm_note"])

    def test_apple_silicon_unified_memory(self):
        rec = hp.recommend(machine(os_="darwin", ram=36, apple=True,
                                   gpus=[{"vendor": "apple", "name": "M", "vram_gb": 0, "unified_gb": 36}]), CAT)
        self.assertEqual(self.row(rec, "mid-8b")["placement"], "apple unified memory")
        self.assertIn("not recommended", rec["vllm_note"])

    def test_speech_and_embedding_never_vllm(self):
        rec = hp.recommend(machine(os_="linux", gpus=[NV24]), CAT)
        self.assertEqual(self.row(rec, "whisper-s")["runtime"], "faster-whisper / whisper.cpp")
        self.assertNotEqual(self.row(rec, "emb")["runtime"], "vllm")

    def test_need_gb_monotonic(self):
        self.assertLess(hp.need_gb(CAT[0]), hp.need_gb(CAT[1]))
        self.assertLess(hp.need_gb(CAT[1]), hp.need_gb(CAT[2]))


class RealCatalogAndProbe(unittest.TestCase):
    def test_catalog_is_valid(self):
        data = json.loads((HERE / "model_catalog.json").read_text())
        ids = [m["id"] for m in data["models"]]
        self.assertEqual(len(ids), len(set(ids)), "duplicate ids")
        roles = {m["role"] for m in data["models"]}
        for r in ("router", "general", "coding", "embedding", "vision", "speech-to-text"):
            self.assertIn(r, roles)
        for m in data["models"]:
            for k in ("id", "role", "params_b", "license", "source_urls"):
                self.assertIn(k, m, f"{m.get('id')} missing {k}")
            self.assertTrue(m["ollama_tag"] or m["hf_repo"], m["id"])
            self.assertTrue(m["source_urls"], m["id"])

    def test_probe_runs_here(self):
        p = hp.probe()
        for k in ("os", "arch", "ram_gb", "gpus", "runtimes"):
            self.assertIn(k, p)
        self.assertGreater(p["ram_gb"], 0)
        out = hp.render(p, hp.recommend(p, hp.load_catalog([HERE / "model_catalog.json"])))
        out.encode("cp1252")                       # must print on a default Windows console
        self.assertTrue(out.isascii())


if __name__ == "__main__":
    unittest.main(verbosity=1)
