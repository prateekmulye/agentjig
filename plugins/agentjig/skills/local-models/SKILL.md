---
name: local-models
description: Use when choosing, sizing, running or wiring open-weight models on a laptop, workstation or on-premises server, such as System-One decision models (Laya, Jev-style) for routing/classification/guardrails, small and mid-size LLMs, coding, embedding, vision and speech models, and runtimes (Ollama, vLLM, llama.cpp, MLX, transformers), or connecting a local model to GitHub Copilot Chat in VS Code. Starts from the hardware probe and the curated catalog. Not for hosted model APIs.
---

# Local models: right-sized, approved, measured

## 1. Probe before you pick

Run the probe from this skill's own folder (the one holding this `SKILL.md`; in a checkout of the kit it is
`plugins/agentjig/skills/local-models/`), not from your project:

```bash
python scripts/hw_probe.py                 # this machine: CPU/RAM/GPU/VRAM, runtimes found, fit per model, best pick per role
python scripts/hw_probe.py --json me.json  # save it (attach to the model-approval request)
```

The probe reads `scripts/model_catalog.json` (about 45 models, each with license, size and source URL, dated). It never
downloads anything. "Fits" means *worth trying*: sizing is a heuristic (weights × 1.2 plus a context KV cache).

## 2. System One before System Two

Most "AI" features in business software are **decisions** (route this request, is this photo a safety issue,
which category, approve or flag), not essays. Use the cheapest thing that decides well:

1. Rules or keywords (always the baseline).
2. **System-One decision models** (hundreds of millions to a few billion parameters, calibrated outputs): `laya` / `laya-multilingual` / `laya-typed-decisions`, Jev-style 0.8B/2B, `jevk5`, `strands-decider`. Fast on CPU, cheap to evaluate, easy to gate on confidence.
3. Small LLMs (≤ 9B) for extraction and short structured generation, with schema-validated output.
4. Larger LLMs (12B–32B) only where measured quality needs them, and only when the hardware has the headroom.

Escalate one tier only when the lower tier loses on the frozen eval set.

## 3. Runtime by platform (facts in the catalog's `runtime_facts`, sourced)

| Machine | Use | Why |
|---|---|---|
| Windows laptop (any GPU) | **Ollama** (native), or llama.cpp | vLLM doesn't support Windows natively |
| Windows + NVIDIA, WSL2 available | **vLLM in WSL2** for serving many requests; Ollama for single-user | vLLM's GPU path is Linux |
| Linux + NVIDIA/AMD GPU | **vLLM** (`vllm serve <hf_repo>`, OpenAI-compatible) | Best throughput, batching, AWQ/GPTQ |
| Apple Silicon Mac | **Ollama** or **MLX** (`mlx-lm`) | Unified memory; vLLM only via a community Metal plugin |
| Decision models (Laya, Jev-style) | `transformers` or their GGUF/ONNX builds | Custom classifier heads, not chat models |
| Speech | faster-whisper / whisper.cpp | Not an official Ollama model |

All of these expose (or can expose) an **OpenAI-compatible** endpoint, so the app talks to a `ModelRunner`
port and switching runtimes is configuration, not code.

## 4. Governance (work machines)

- **Approval first.** Model weights are a download from the internet: list the model, license, source and the probe report in the approval request to whoever approves downloads (often IT or security). The guard blocks `hf download` and non-allowlisted hosts until approved.
- **Licenses:** prefer Apache-2.0 or MIT. Gemma Terms and the Llama Community License need Legal review. Entries without a verified license are never auto-picked.
- **Offline at runtime:** pin weights by hash, store them in an approved location, set `HF_HUB_OFFLINE=1`, and bind servers to `127.0.0.1`.
- **Company data never trains a public model**, and fine-tuned weights are company property.

## 5. Connecting to GitHub Copilot (VS Code Chat)

VS Code Copilot Chat supports bring-your-own-model, including local ones: use the official Ollama extension, or the
**Custom Endpoint** provider pointed at `http://localhost:11434/v1` (Ollama) or your vLLM server. It works for Chat and
agent mode, **not inline completions**. Org admins can disable bring-your-own-model by policy, so check with IT before relying on it.
Local models in Copilot keep prompts on the machine, but they're still prompts: no secrets, no raw records.

## 6. Prove it

For any feature that uses a model: baseline vs model on a frozen, date-split set; tokens/second and
memory measured on the target laptop, not on your workstation; results in `eval/results/`. Then the gate decides.
