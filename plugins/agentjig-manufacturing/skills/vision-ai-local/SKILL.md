---
name: vision-ai-local
description: Use when adding on-premise AI to analyze photos, video frames, audio notes, or free text, such as classifying Gemba observations, detecting safety/5S issues, transcribing voice notes, or drafting report summaries with open-weight models on a laptop or plant PC. Covers model selection by license, evaluation before rollout, and the human-confirmation contract.
---

# Local, open-weight AI analysis

## Order of operations (do not skip to step 4)

1. **Define the decision.** Which human decision does the model support? ("Area owner triages 40 observations/week into 8 categories.") No decision → no model.
2. **Get the labels first.** Export historical observations (photos + the human's category) from SharePoint. Split 70/30 *by walk date* (not random), so you test on the future. Aim for **≥30 examples per class in the test split** (≈100 per class in total). Merge or defer classes that have fewer.
3. **Baseline without ML.** Keyword rules on the text and the question it was attached to. Measure it. A model ships only if it beats the baseline on the frozen test set.
4. **Candidate models.** Pick from the approved list only. Typical shapes:
   - Zero-shot image classification or VLM prompting against your taxonomy (no training needed).
   - Small fine-tuned classifier on embeddings (e.g. CLIP-style embeddings + logistic regression). Cheap on CPU, and explainable.
   - Speech-to-text for voice notes (a Whisper-family model).
   - A small local LLM to turn text and transcripts into a structured `{category, severity, suggested_action}` JSON, validated against a schema.
5. **Evaluate**: per-class precision/recall with a confidence interval, plus a confusion matrix. Report `n` per class. With ~30 test items per class, a 95% interval is roughly ±15 points: report whole percents with the interval, never decimals.
6. **Gate**: a class whose precision is below the agreed threshold is **not shown** to users. The model withholds its suggestion rather than guessing.
7. **Ship as suggestions** (see `$regulated-software` step 3).

## License check (do it before downloading)

Read the model card's license and record it as an SPDX id with the URL and date. Watch for:
- **AGPL-3.0** (some popular detection frameworks): copyleft obligations. Usually needs Legal approval or a commercial license.
- "Research / non-commercial only": unusable internally for production.
- Custom licenses (Llama-, Gemma-, Qwen-style terms): need Legal review, which is usually fine but must be on record.
- Prefer Apache-2.0 / MIT weights *and* code.

Model names and versions change monthly. **Never pick from memory.** Search the hub, read the
current card, and write the choice and its date into an ADR.

## Runtime

- Python worker with `onnxruntime` or `transformers`. A local LLM via `llama.cpp` / Ollama-style servers bound to `127.0.0.1`, *if approved*.
- CPU first; GPU optional. Batch jobs (e.g. every 10 min, or nightly) beat real-time on a laptop.
- Pin weights by SHA-256 and store them in an approved internal location, not re-downloaded at runtime.
- No outbound network from the worker at runtime. Set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.

## Privacy

Photos may contain people. Default pipeline: detect faces → blur them in the *derived* image
used for display/AI; the original is retained under restricted access (or not captured at all,
per HR policy). Audio: transcribe, then keep or delete the raw audio per the retention decision.

## Eval harness (minimum)

`eval/` with a frozen manifest (`file, sha256, label`), `run_eval.py` writing
`results/<model>-<date>.json` (per-class P/R/F1, n, confusion matrix), and a test asserting
the gate logic (classes below threshold are suppressed). A model change re-runs this, and
the result goes in the release note.
