"""Probe this machine and recommend local models + runtimes from a curated catalog.

Python 3.11+ stdlib only. Read-only: no network, no downloads, no installs. It prints the commands
you *could* run; model downloads usually need approval at work (see the enterprise-guardrails skill).

    python plugins/agentjig/skills/local-models/scripts/hw_probe.py                      # report for this machine
    python plugins/agentjig/skills/local-models/scripts/hw_probe.py --json report.json   # also save the machine profile + recommendations
    python plugins/agentjig/skills/local-models/scripts/hw_probe.py --profile p.json     # recommend for another machine's saved profile
    python plugins/agentjig/skills/local-models/scripts/hw_probe.py --catalog extra.json # merge extra catalog entries (e.g. a private catalog)

Sizing is a heuristic (weights + ~20% + context KV cache); real usage depends on context length,
quantization and runtime. Treat "fits" as "worth trying", and measure.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]  # repo root when run from a checkout
DEFAULT_CATALOG = HERE / "model_catalog.json"
OVERHEAD = 1.2          # weights x 1.2 for runtime buffers
KV_GB_PER_8K = 1.0      # rough KV cache for an 8K context on a ~7B model; scaled by size below


def _run(cmd: list[str], timeout: int = 10) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _ram_gb() -> float:
    try:  # portable on macOS and Linux, needs no subprocess
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 1)
    except (ValueError, OSError, AttributeError):
        pass
    if sys.platform == "darwin":
        v = _run(["sysctl", "-n", "hw.memsize"])
        return round(int(v) / 1024 ** 3, 1) if v.isdigit() else 0.0
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024 ** 2, 1)
        except OSError:
            pass
    if os.name == "nt":
        v = _run(["powershell", "-NoProfile", "-Command",
                  "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"])
        return round(int(v) / 1024 ** 3, 1) if v.isdigit() else 0.0
    return 0.0


def _cpu_name() -> str:
    if sys.platform == "darwin":
        return (_run(["sysctl", "-n", "machdep.cpu.brand_string"])
                or ("Apple Silicon" if platform.machine() == "arm64" else platform.processor()))
    if os.name == "nt":
        return _run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"]) or platform.processor()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


def _gpus(apple_silicon: bool, ram_gb: float) -> list[dict]:
    gpus = []
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    for line in out.splitlines():
        name, _, mem = line.rpartition(",")
        if mem.strip().isdigit():
            gpus.append({"vendor": "nvidia", "name": name.strip(), "vram_gb": round(int(mem) / 1024, 1)})
    if not gpus and shutil.which("rocm-smi"):
        out = _run(["rocm-smi", "--showmeminfo", "vram", "--json"])
        try:
            for card in json.loads(out or "{}").values():
                total = int(card.get("VRAM Total Memory (B)", 0))
                gpus.append({"vendor": "amd", "name": "AMD GPU (ROCm)", "vram_gb": round(total / 1024 ** 3, 1)})
        except (ValueError, AttributeError):
            pass
    if apple_silicon:
        gpus.append({"vendor": "apple", "name": "Apple Silicon GPU (unified memory)", "vram_gb": 0.0,
                     "unified_gb": ram_gb})
    if not gpus and os.name == "nt":
        out = _run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name + '|' + $_.AdapterRAM }"])
        for line in out.splitlines():
            name, _, mem = line.partition("|")
            vendor = "intel" if "intel" in name.lower() else "amd" if re.search(r"amd|radeon", name, re.I) else "other"
            # AdapterRAM is a 32-bit field (caps near 4 GB) and integrated GPUs share system RAM: treat as no VRAM budget
            gpus.append({"vendor": vendor, "name": name.strip(), "vram_gb": 0.0, "note": "VRAM not reliably reported"})
    return gpus


def _runtimes() -> dict:
    found = {}
    if shutil.which("ollama"):
        v = re.search(r"\d+\.\d+\.\d+", _run(["ollama", "--version"]))
        found["ollama"] = v.group(0) if v else "installed"
    for exe in ("llama-server", "llama-cli"):
        if shutil.which(exe):
            found["llama.cpp"] = exe
            break
    if shutil.which("vllm") or _run([sys.executable, "-c", "import vllm, sys; sys.stdout.write(vllm.__version__)"]):
        found["vllm"] = "installed"
    if _run([sys.executable, "-c", "import mlx_lm; print('ok')"]):
        found["mlx-lm"] = "installed"
    if shutil.which("lms"):
        found["lmstudio"] = "installed"
    return found


def probe() -> dict:
    system = platform.system().lower()          # windows / darwin / linux
    arch = platform.machine().lower()
    wsl = system == "linux" and "microsoft" in platform.release().lower()
    apple = system == "darwin" and arch in ("arm64", "aarch64")
    ram = _ram_gb()
    try:
        disk = round(shutil.disk_usage(Path.home()).free / 1024 ** 3, 1)
    except OSError:
        disk = 0.0
    return {"os": system, "os_release": platform.release(), "arch": arch, "wsl": wsl, "apple_silicon": apple,
            "cpu": _cpu_name(), "cores": os.cpu_count() or 0, "ram_gb": ram, "disk_free_gb": disk,
            "gpus": _gpus(apple, ram), "runtimes": _runtimes()}


# ---------------- recommendation ----------------
def need_gb(m: dict, quant: str = "q4") -> float:
    p = float(m.get("params_b") or 0)
    if quant == "q4":
        weights = float(m.get("q4_size_gb") or p * 0.6)
    elif quant == "fp16":
        weights = float(m.get("fp16_size_gb") or p * 2.0)
    else:  # 4-bit AWQ/GPTQ for vLLM
        weights = p * 0.6
    kv = KV_GB_PER_8K * max(p, 1) / 7 if m.get("role") not in ("embedding", "speech-to-text") else 0.0
    return round(weights * OVERHEAD + kv, 1)


def budgets(prof: dict) -> dict:
    nv = [g for g in prof["gpus"] if g["vendor"] in ("nvidia", "amd") and g.get("vram_gb", 0) > 0]
    vram = max((g["vram_gb"] for g in nv), default=0.0)
    unified = round(prof["ram_gb"] * 0.65, 1) if prof["apple_silicon"] else 0.0  # macOS caps GPU-wired memory
    cpu_ram = round(prof["ram_gb"] * 0.5, 1)                                     # leave room for OS, IDE, browser
    return {"vram_gb": vram, "gpu_vendor": nv[0]["vendor"] if nv else None, "unified_gb": unified, "cpu_ram_gb": cpu_ram}


def runtime_for(m: dict, prof: dict, b: dict) -> tuple[str, str, float]:
    """(runtime, placement, needed GB) or ('none', reason, needed)."""
    linuxish = prof["os"] == "linux"  # native Linux or WSL2
    if m.get("role") == "speech-to-text":
        n = need_gb(m)
        if n <= max(b["vram_gb"], b["unified_gb"], b["cpu_ram_gb"]):
            return "faster-whisper / whisper.cpp", "gpu" if b["vram_gb"] >= n else "cpu", n
        return "none", "not enough memory", n
    if m.get("vllm_supported") and linuxish and b["gpu_vendor"] in ("nvidia", "amd"):
        n = need_gb(m, "awq")
        if n <= b["vram_gb"]:
            return "vllm", f"{b['gpu_vendor']} gpu", n
    n = need_gb(m, "q4")
    if not m.get("ollama_tag") and not m.get("hf_repo"):
        return "none", "no runnable artifact listed", n
    rt = "ollama" if m.get("ollama_tag") else ("transformers/llama.cpp" if m.get("runtime_hint")
                                              else "mlx-lm" if prof["apple_silicon"] else "llama.cpp")
    if b["vram_gb"] and n <= b["vram_gb"]:
        return rt, f"{b['gpu_vendor']} gpu", n
    if b["unified_gb"] and n <= b["unified_gb"]:
        return rt, "apple unified memory", n
    if n <= b["cpu_ram_gb"]:
        return rt, "cpu (slow above ~8B)" if float(m.get("params_b") or 0) > 8 else "cpu", n
    return "none", "not enough memory", n


def recommend(prof: dict, catalog: list[dict]) -> dict:
    b = budgets(prof)
    rows = []
    for m in catalog:
        rt, where, n = runtime_for(m, prof, b)
        rows.append({**{k: m.get(k) for k in ("id", "role", "params_b", "license", "ollama_tag", "hf_repo", "runtime_hint", "use")},
                     "runtime": rt, "placement": where, "need_gb": n, "fits": rt != "none"})
    picks = {}
    verified = {m["id"] for m in catalog if m.get("verified") and m.get("license")}
    for role in sorted({r["role"] for r in rows}):
        ok = [r for r in rows if r["role"] == role and r["fits"] and r["id"] in verified]
        accel = [r for r in ok if "gpu" in r["placement"] or "unified" in r["placement"]] or ok
        if not accel:
            continue
        size = lambda r: float(r["params_b"] or 0)
        if role in ("router", "embedding"):  # System-One: small and fast beats big; purpose-built decision models first
            s1 = {m["id"] for m in catalog if m.get("system_one")}
            accel = [r for r in accel if r["id"] in s1] or accel
            small = [r for r in accel if size(r) <= 1.0]
            picks[role] = (max(small, key=size) if small else min(accel, key=size))["id"]
        else:
            picks[role] = max(accel, key=size)["id"]
            quick = [r for r in accel if size(r) <= 9.0]
            if role in ("general", "coding") and quick:
                picks[f"{role}-fast"] = max(quick, key=size)["id"]
    vllm_note = ("vLLM usable: Linux/WSL2 with a supported GPU found." if prof["os"] == "linux" and b["gpu_vendor"]
                 else "vLLM not recommended here: it needs Linux (or WSL2 on Windows) with a supported GPU. Using Ollama/llama.cpp/MLX instead.")
    return {"budgets": b, "rows": rows, "picks": picks, "vllm_note": vllm_note}


def load_catalog(paths: list[Path]) -> list[dict]:
    seen, out = set(), []
    for p in paths:
        data = json.loads(p.read_text(encoding="utf-8"))
        for m in data.get("models", []):
            if m["id"] not in seen:
                seen.add(m["id"])
                out.append(m)
    return out


def render(prof: dict, rec: dict) -> str:
    g = ", ".join(f"{x['name']} ({x.get('vram_gb') or x.get('unified_gb', 0)} GB)" for x in prof["gpus"]) or "none detected"
    lines = [f"Machine: {prof['os']}{' (WSL2)' if prof['wsl'] else ''} {prof['arch']} | {prof['cpu']} | {prof['cores']} cores | "
             f"{prof['ram_gb']} GB RAM | GPU: {g}",
             f"Runtimes found: {', '.join(f'{k} {v}' for k, v in prof['runtimes'].items()) or 'none'}",
             f"Budgets (heuristic): GPU VRAM {rec['budgets']['vram_gb']} GB | unified {rec['budgets']['unified_gb']} GB | "
             f"CPU {rec['budgets']['cpu_ram_gb']} GB", rec["vllm_note"], "",
             "Best fit per role: " + ", ".join(f"{k}: {v}" for k, v in rec["picks"].items()), "",
             f"{'model':28} {'role':16} {'params':>6} {'need':>6}  {'runtime':12} placement / license"]
    for r in sorted(rec["rows"], key=lambda r: (r["role"], float(r["params_b"] or 0))):
        mark = "+" if r["fits"] else "-"
        lines.append(f"{mark} {r['id']:26} {r['role']:16} {str(r['params_b']):>6} {r['need_gb']:>5}G  {r['runtime']:12} "
                     f"{r['placement']} | {r['license']}")
    lines += ["", "Copilot (VS Code Chat): add a local model via the official Ollama extension or the Custom Endpoint",
              "provider pointing at http://localhost:11434/v1 (Ollama) or your vLLM server. Not used for inline completions;",
              "your org admin may disable bring-your-own-model by policy.", "", "Try (after approval at work):"]
    for role, mid in rec["picks"].items():
        r = next(x for x in rec["rows"] if x["id"] == mid)
        if r["runtime"] == "ollama" and r["ollama_tag"]:
            lines.append(f"  ollama pull {r['ollama_tag']}        # {role}")
        elif r["runtime"] == "vllm" and r["hf_repo"]:
            lines.append(f"  vllm serve {r['hf_repo']}        # {role} (OpenAI-compatible API on :8000)")
        elif r["hf_repo"]:
            lines.append(f"  # {role}: {r['hf_repo']}  ({r.get('runtime_hint') or r['runtime']})")
    # ASCII only: Windows consoles default to cp1252 and would crash on symbols
    return "\n".join(lines).encode("ascii", "replace").decode("ascii")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", type=Path, help="write profile + recommendations to this file")
    ap.add_argument("--profile", type=Path, help="use a saved machine profile instead of probing")
    ap.add_argument("--catalog", type=Path, action="append", default=[], help="extra catalog JSON(s) to merge")
    a = ap.parse_args(argv)
    prof = json.loads(a.profile.read_text())["profile"] if a.profile else probe()
    extra = [p for p in a.catalog]
    priv = ROOT / "plugins" / "agentjig-personal" / "model_catalog.personal.json"
    if priv.exists():
        extra.append(priv)
    catalog = load_catalog([DEFAULT_CATALOG, *extra])
    rec = recommend(prof, catalog)
    print(render(prof, rec))
    if a.json:
        a.json.write_text(json.dumps({"profile": prof, "recommendations": rec}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
