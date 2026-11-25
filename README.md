<p align="center">
  <img src="docs/assets/banner.svg" alt="agentjig: the jig for AI coding agents. Production-grade delivery for locked-down, regulated teams." width="100%">
</p>

<p align="center">
  <a href="https://github.com/prateekmulye/agentjig/actions/workflows/kit-ci.yml"><img alt="kit-ci" src="https://github.com/prateekmulye/agentjig/actions/workflows/kit-ci.yml/badge.svg"></a>
  <a href="https://github.com/prateekmulye/agentjig/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/prateekmulye/agentjig/actions/workflows/codeql.yml/badge.svg"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/prateekmulye/agentjig"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/prateekmulye/agentjig/badge"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2da44e?style=flat-square"></a>
  <a href="CHANGELOG.md"><img alt="version" src="https://img.shields.io/badge/version-0.2.0-0969da?style=flat-square"></a>
  <br>
  <img alt="Agent skills" src="https://img.shields.io/badge/agent%20skills-14%20%C2%B7%203%20packs-1f2328?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B%20stdlib%20only-3776ab?style=flat-square&logo=python&logoColor=white">
  <img alt="MCP servers" src="https://img.shields.io/badge/MCP%20servers-none-2da44e?style=flat-square">
  <img alt="Network" src="https://img.shields.io/badge/network%20calls-none-2da44e?style=flat-square">
  <img alt="Actions" src="https://img.shields.io/badge/actions-SHA--pinned-2da44e?style=flat-square&logo=githubactions&logoColor=white">
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-8250df?style=flat-square"></a>
  <a href="https://ko-fi.com/U0M42B9H2A"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-3e8094?style=flat-square&logo=kofi&logoColor=white"></a>
</p>

<p align="center">
  <a href="#-quick-start"><b>Quick start</b></a> ·
  <a href="#-the-loop"><b>The loop</b></a> ·
  <a href="#-packs"><b>Packs</b></a> ·
  <a href="#-the-guard"><b>The guard</b></a> ·
  <a href="#-documentation"><b>Docs</b></a> ·
  <a href="CONTRIBUTING.md"><b>Contribute</b></a>
</p>

---

In a factory, a **jig** holds the work and guides the tool, so every part comes out right no matter
who runs the machine. **agentjig** does that for AI coding agents. It gives [OpenAI Codex](https://developers.openai.com/codex)
a gated delivery loop, specialist reviewer agents, offline knowledge intake from your own files, and a
stop-the-line guard. The result is production software, not fast prototypes, in places where mistakes
are expensive: regulated industries, locked-down enterprise laptops, no-cloud environments.

> [!NOTE]
> Markdown, agent definitions and small stdlib-only tools you can read end to end. **No company data,
> no MCP servers, no network calls, no telemetry.** IT reviewers: start with [SECURITY.md](SECURITY.md).

## ✨ Why

| AI coding without a jig | With agentjig |
|---|---|
| Fast **prototypes** that look done | A 10-stage loop with **exit gates** and a production Definition of Done |
| The model grades its own work | **Separate-context reviewers**: verifier, compliance, UX, test, plus domain specialists |
| Requirements live in meetings, spreadsheets and heads | **Offline intake** of docs, transcripts and workbooks into a cited, pseudonymized knowledge base |
| "It's on npm, ship it" | **Allowlisted, pinned, hash-locked, 14-day cooled-off** open source |
| An agent can push, download, or switch off controls | **The guard** blocks it, logs it, and fails closed |
| "AI will replace the expert" | **Human-in-control by design.** AI proposes, people decide |

**Built for:** engineers in pharma, med-device, food, aerospace, finance and government. Any team
on managed Windows laptops with Microsoft 365 and no approved cloud, and anyone who wants AI speed
without AI slop.

## 🚀 Quick start

<p align="center"><img src="docs/assets/install-flow.svg" alt="Install in four steps: get it, verify, install, trust and start" width="100%"></p>

```powershell
git clone https://github.com/prateekmulye/agentjig.git
cd agentjig

python tools\check_kit.py ; python tools\test_guard.py ; python tools\test_intake.py ; python tools\test_hw_probe.py   # verify
.\tools\install.ps1 -WhatIf -Guard                                                     # preview every change
.\tools\install.ps1 -Guard                                                             # skills + agents + guard
```

Then in Codex: open `/hooks` (CLI) or **Settings → Hooks** (app), review and **trust** the agentjig
hooks, edit `%USERPROFILE%\.codex\hooks\agentjig_guard.allow.json`, and
[prove the guard runs](docs/getting-started/github-org-setup.md#4-install-the-guard-and-prove-it-runs).
Then start:

```text
$delivery-loop Start feature "scheduling rules catalog"
```

### Works with

Skills use the open **Agent Skills** format (`SKILL.md`), so one copy serves many agents:

| Agent | Skills | Agents (subagents) | Guard hook | How |
|---|---|---|---|---|
| **OpenAI Codex** (CLI, IDE, app) | ✅ | ✅ 13 | ✅ opt-in | `install.ps1 -Guard` (Windows) or `install_skills.py --agent codex`; or the plugin marketplace |
| **Claude Code** | ✅¹ | – (planned) | – (planned) | `/plugin marketplace add prateekmulye/agentjig` (validated with `claude plugin validate`), or `install_skills.py --agent claude` |
| **GitHub Copilot** (agent skills) | ✅¹ | – | – | `install_skills.py --agent copilot --project <repo>` → `.github/skills/` |
| **Any other Agent-Skills tool** | ✅ | – | – | `install_skills.py --dest <that tool's skills folder>` |
| **AGENTS.md-aware tools** | via `templates/AGENTS.project.md` | – | – | Copy it into your project as `AGENTS.md` |

¹ The plugin marketplace is validated with `claude plugin validate`. The `install_skills.py` folder presets follow each
vendor's docs at the time of writing; confirm them in your tool's current docs ([sources](docs/sources.md)).
`install_skills.py` is stdlib Python, so it runs on Windows, macOS and Linux.

<details>
<summary><b>Other routes: plugin marketplace, a single pack, company mirror</b></summary>

- **Plugin marketplace (skills only):** `codex plugin marketplace add prateekmulye/agentjig`, then `/plugins` → install `agentjig` and any packs. Agents and the guard still come from `install.ps1`.
- **Only some packs:** `.\tools\install.ps1 -Packs agentjig,agentjig-manufacturing`
- **Locked-down company:** mirror the repo into your company's GitHub org first, and send IT the [request pack](docs/getting-started/it-requests.md). See the [org setup guide](docs/getting-started/github-org-setup.md).
- **Copied a zip?** Inspect `install.ps1`, then `Unblock-File .\tools\install.ps1`. Don't bypass a policy IT set.

</details>

## 🔁 The loop

<p align="center"><img src="docs/assets/delivery-loop.svg" alt="The production delivery loop: ten stages with gates" width="100%"></p>

Each feature leaves one artifact per stage in `docs/delivery/<feature>/`, and `STATUS.md` shows where
everything stands. Reviews run in **separate contexts**, so no agent approves its own work.
Copy-ready prompts: [`stage-prompts.md`](plugins/agentjig/skills/delivery-loop/references/stage-prompts.md).
It works alongside process skills such as Superpowers, and minimalism skills such as Ponytail.

## 🧩 Packs

| Pack | Skills | For |
|---|---|---|
| **`agentjig`** (core) | `delivery-loop` · `build-verify` · `knowledge-intake` · `local-models` · `enterprise-guardrails` · `oss-supply-chain` · `regulated-software` · `delivery-evidence` | Any team that ships under audit, policy or high stakes |
| **`agentjig-microsoft365`** | `m365-integration` · `local-stack` | M365-first companies with no cloud hosting: SharePoint/Power Platform patterns, a no-admin OneDrive-sync bridge, local Docker stacks on Windows |
| **`agentjig-manufacturing`** | `scheduling-optimization` · `excel-vba-teardown` · `vision-ai-local` · `shopfloor-ux` | Plants: human-in-control CP-SAT scheduling with workforce data, recovering rules from planners' workbooks, on-prem vision AI with evaluation gates, floor UX |

<details>
<summary><b>13 agents</b>: each with one lane, a defined output, and what it must <i>not</i> do</summary>

| Group | Agents |
|---|---|
| Delivery | `requirements_analyst` · `architect` · `test_engineer` · `release_manager` |
| Independent review | `verifier` · `compliance_reviewer` · `ux_reviewer` |
| Manufacturing scheduling | `rules_analyst` · `data_integrator` · `scheduling_modeler` · `schedule_validator` · `ml_evaluator` · `scheduler_advocate` |

`schedule_validator` never reads the model code. `ml_evaluator` approves a model only if it beats a simple rule.
`scheduler_advocate` reviews every feature from the human scheduler's seat.

</details>

## 🧠 Local models, sized to your laptop

```bash
python tools/hw_probe.py      # also runs at the end of install: CPU / RAM / GPU / VRAM → what fits, which runtime, best pick per role
```

A curated, sourced catalog (`tools/model_catalog.json`, ~45 open-weight models) spans **System-One decision models**
(Laya, Jev-style, Strands Decider), tiny-to-32B LLMs (Qwen3.5/3.6, Gemma 4, Granite 4.1, Ministral 3, Phi-4, gpt-oss),
coding, reasoning, embedding, vision and Whisper speech. The probe picks **vLLM** only where it really works
(Linux/WSL2 + GPU), otherwise **Ollama**, **MLX** or **llama.cpp**, and prints how to wire a local model into
**GitHub Copilot Chat**. It downloads nothing. See the `local-models` skill.

## 🛑 The guard

An opt-in Codex hook, one readable Python file, that **stops the line** on the mistakes an AI agent
plausibly makes:

| Blocks | Still allows |
|---|---|
| TLS bypass, `curl … \| sh`, Defender/firewall/execution-policy weakening | `uv run pytest`, `npm test`, `curl --version`, `grep "verify=False"` |
| Pushes/downloads outside your allowlist (push defaults, `cd`, `--repo`, URL rewrites resolved); wrapped or `GIT_*`-steered git refused | Plain `git push` to **your org** |
| Unapproved packages (pip, uv, npm/npx, yarn, pnpm, bun, winget) | Lockfile installs, locally installed bins |
| Secrets, raw data, media or model files in what will **actually** be committed | Synthetic fixtures under `tests/fixtures/` |
| Root/home deletes, `git clean -x`, risky `git config` | `rm -rf node_modules` |
| Changes to the guard, hooks, Codex config or `CODEX_HOME` | Reading them |

Every decision is audited locally, with secrets redacted. It fails **closed**, and repositories can't widen its policy.
It is **a guardrail, not an enforcement boundary**: it reads command text. Details and limits are in [SECURITY.md](SECURITY.md).

## 🏗 Example architecture (Microsoft 365 + local compute)

<p align="center"><img src="docs/assets/architecture.svg" alt="Capture/UI, SharePoint system of record, local compute node, people loop; plus the build-time guard" width="100%"></p>

SharePoint is the system of record. Local compute sits behind ports and adapters, so moving to the
cloud later is an adapter swap. The runtime never calls an LLM API.
Read the [architecture](docs/architecture/m365-local-compute.md) and two worked examples:
the [Gemba walk platform](docs/examples/manufacturing/gemba-platform.md) and the
[scheduling assistant](docs/examples/manufacturing/scheduling-assistant.md).

## 📚 Documentation

| Getting started | Architecture & examples | Reference |
|---|---|---|
| [Windows setup](docs/getting-started/windows-setup.md) | [M365 + local compute](docs/architecture/m365-local-compute.md) | [SECURITY](SECURITY.md) |
| [IT request pack](docs/getting-started/it-requests.md) | [Gemba platform](docs/examples/manufacturing/gemba-platform.md) | [Verified sources](docs/sources.md) |
| [GitHub org setup](docs/getting-started/github-org-setup.md) | [Scheduling assistant](docs/examples/manufacturing/scheduling-assistant.md) | [CHANGELOG](CHANGELOG.md) |

## 🗂 Repository layout

```text
agentjig/
├─ plugins/                agentjig (core) · agentjig-microsoft365 · agentjig-manufacturing
├─ agents/                 core/ · manufacturing/      (13 Codex subagents)
├─ guard/                  agentjig_guard.py + hook template + allowlist example
├─ templates/              project AGENTS.md, ADR, github/.github (CI, Dependabot, CodeQL, forms)
├─ docs/                   getting-started/ · architecture/ · examples/ · assets/ · sources.md
├─ tools/                  install.ps1 · install_skills.py · hw_probe.py + model_catalog.json · check_kit.py · tests
└─ .github/                CI (Windows + Linux + end-to-end), CodeQL, Scorecard, release, rulesets
```

## 📈 Status

**v0.2.0, early.** CI covers lint, its seeded-defect self-test (39 cases), ~200 guard command cases,
~60 extractor assertions,
and a Windows end-to-end test of the installed hook through PowerShell and cmd. Not yet proven: Codex
actually loading the plugins, agents and hooks on a real managed laptop. That's the first thing to
check, and [here's how](docs/getting-started/github-org-setup.md#4-install-the-guard-and-prove-it-runs).
Reports and PRs are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).

## ☕ Support

agentjig is free and MIT-licensed. If it saves you time, you can support its development:

<a href='https://ko-fi.com/U0M42B9H2A' target='_blank'><img height='36' style='border:0px;height:36px;' src='https://storage.ko-fi.com/cdn/kofi3.png?v=6' border='0' alt='Buy Me a Coffee at ko-fi.com' /></a>

Stars, issues with real-world feedback, and PRs help just as much.

## 🙏 Acknowledgements

The ideas come from lean manufacturing (jigs, *jidoka*, stop-the-line, *genchi genbutsu*) and from
the people who keep regulated plants running. "Codex" is a trademark of OpenAI, and agentjig is not
affiliated with OpenAI or Microsoft.

## 📄 License

[MIT](LICENSE) © 2026 Prateek Mulye. The license covers this kit. What you build with it at work
belongs to your employer under your employment terms.

<p align="center"><sub>AI proposes, people decide.</sub></p>
