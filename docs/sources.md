# Sources and verification status

Facts about outside products change. This page records what was checked, where, and when.
Anything not listed here is `[UNVERIFIED]` and must be checked before you rely on it.

## Verified 2026-11-24 / 2026-11-25

| Claim | Source |
|---|---|
| Codex skills: folder with `SKILL.md` (required `name`, `description`); optional `scripts/`, `references/`, `assets/`, `agents/openai.yaml`; discovered in `.agents/skills` (repo, CWD→root) and `$HOME/.agents/skills`; invoked with `$name` or implicitly | learn.chatgpt.com/docs/build-skills.md (redirected from developers.openai.com/codex/skills) |
| Codex plugins: root `plugin.json`, `skills/` auto-discovered; optional `mcp.json`, `hooks/hooks.json`; repo marketplace at `.agents/plugins/marketplace.json`; `codex plugin marketplace add owner/repo [--ref]`; orgs can restrict sources | developers.openai.com/plugins/build/plugins.md; developers.openai.com/codex/plugins |
| Codex custom agents: one TOML per agent in `~/.codex/agents/` or `.codex/agents/`; required `name`, `description`, `developer_instructions`; can't override sandbox/approval/MCP | learn.chatgpt.com/docs/agent-configuration/subagents.md |
| AGENTS.md: discovered root→CWD, `AGENTS.override.md` wins, combined cap `project_doc_max_bytes` default 32 KiB | learn.chatgpt.com/docs/agent-configuration/agents-md |
| Codex on Windows runs natively with a Windows sandbox; WSL optional; sandbox modes elevated/unelevated/MXC | learn.chatgpt.com/docs/windows/windows-sandbox |
| FDA QMSR (revised 21 CFR 820) effective 2026-02-02; incorporates ISO 13485:2016 by reference | fda.gov/medical-devices/postmarket-requirements-devices/quality-management-system-regulation-qmsr |
| OR-Tools is Apache-2.0; CP-SAT APIs used in the skeleton (`NewOptionalIntervalVar`, `AddNoOverlap`, `AddExactlyOne`, `AddMaxEquality`, `AddAssumptions`, `SufficientAssumptionsForInfeasibility`, `AddCircuit`, `AddCumulative`) exist and run | PyPI metadata + GitHub; skeleton executed on ortools 9.15 |
| Podman Desktop and Rancher Desktop are Apache-2.0 | GitHub API license field |
| Custom agents' "don't edit" instructions are not a separate read-only sandbox | learn.chatgpt.com/docs/agent-configuration/subagents.md |
| Codex hooks: user `~/.codex/hooks.json` (Windows `%USERPROFILE%\.codex\hooks.json`), project `.codex/hooks.json` (trusted projects), plugin `hooks/hooks.json`, managed `requirements.toml`; non-managed hooks must be reviewed/trusted (hash-pinned) via `/hooks`; events incl. SessionStart, UserPromptSubmit, PreToolUse; shell matches `Bash`, file edits match `apply_patch`/`Edit`/`Write`; block via `hookSpecificOutput.permissionDecision: "deny"` or exit 2; `commandWindows` override; default timeout 600 s; hooks "a useful guardrail, not a complete enforcement boundary" | learn.chatgpt.com/docs/hooks (redirected from developers.openai.com/codex/hooks) |
| Pinned Actions (each the newest release ≥14 days old on 2026-11-25): checkout v7.0.1 `3d3c42e5…`, setup-uv v10.3.3 `68559e99…`, setup-node v7.1.0 `949feb24…`, dependency-review-action v5.0.0 `a1d282b3…`, codeql-action v4.39.3 `33d7b85d…` | api.github.com releases + commits endpoints |
| More pins: ossf/scorecard-action v2.5.0 `fa7117db…`, actions/upload-artifact v7.0.2 `cf430e03…` (each ≥14 days old on 2026-11-25; SHAs match tags per `git ls-remote`) | api.github.com releases + commits |
| Root `plugin.json` `$schema` URL `https://agent-plugins.org/schemas/1.0.0/plugin.schema.json` | developers.openai.com/plugins/build/plugins.md (2026-11-24) |
| Dependabot supports the `uv` ecosystem and `cooldown.default-days` (1–90); default 3-day cooldown since 2026-07 | docs.github.com Dependabot options reference; github.blog changelog 2026-07-14 |
| Repository ruleset API: `POST /repos/{owner}/{repo}/rulesets` with `pull_request` and `required_status_checks` rules | docs.github.com/en/rest/repos/rules |

| Agent Skills (`SKILL.md`) is an open standard Anthropic donated to the Agentic AI Foundation; adopted by Codex, Claude Code, GitHub Copilot and others | anthropic.com/news/donating-agent-skills-to-the-agentic-ai-foundation (2026-11-25) |
| Claude Code marketplace: `.claude-plugin/marketplace.json` (name, owner, plugins[]); plugin manifest `.claude-plugin/plugin.json`; skills in `skills/<name>/SKILL.md`. Our marketplace passes `claude plugin validate` | code.claude.com/docs/en/plugins/marketplace-reference (2026-11-25) |

| Model catalog: sizes from Ollama tag pages, licenses from model cards/HF tags, System-One models (Laya, Jev-style, MiniCPM-OCR-Jev) from their HF pages | `tools/model_catalog.json` `source_urls` per entry (2026-11-25) |
| vLLM GPU path is Linux-only (no native Windows; WSL2 suggested); Apple Silicon only via community vLLM-Metal | docs.vllm.ai/en/latest/getting_started/installation/gpu/ (2026-11-25) |
| Ollama OSes/backends and OpenAI-compatible base `http://localhost:11434/v1/` | docs.ollama.com (2026-11-25) |
| VS Code Copilot Chat bring-your-own-model incl. local models; not inline completions; admins can disable | code.visualstudio.com/docs/copilot/customization/language-models; github.blog changelog 2026-04-22 (2026-11-25) |

## To verify before relying on (marked in the docs)

| Claim | Where to check |
|---|---|
| Model entries with `"verified": false` (e.g. qwen3-32b, devstral-small-2, granite4.1-30b licenses) and `vllm_supported: null` | The model card / vLLM supported-models list before use |
| Memory sizing in `hw_probe.py` (weights × 1.2 + KV) is a heuristic | Measure on the target machine |
| Skills folder per tool: Claude Code `~/.claude/skills` / `.claude/skills`; Copilot `.github/skills`; others vary (Gemini CLI, Cursor, OpenCode sources conflict) | Each vendor's current docs; use `install_skills.py --dest` when unsure |
| SharePoint list view threshold (5,000) and other list limits | Microsoft Learn: "SharePoint limits" |
| Which Power Platform connectors are standard vs premium (SharePoint, Teams, Excel Online/Office Scripts) | Microsoft Learn connector reference ("Premium" badge) + your tenant |
| Power Apps code apps: availability, licensing | Microsoft Learn: Power Apps code apps |
| Docker Desktop commercial licensing thresholds | docker.com/pricing / Docker subscription service agreement |
| winget package IDs | `winget search <name>` on the machine |
| `codex plugin add <plugin>@<marketplace>` argument form | `codex plugin --help` |
| uv certificate setting name (`UV_SYSTEM_CERTS` vs deprecated `UV_NATIVE_TLS`); pip ≥24.2 uses system certs by default | `uv help`, pip docs |
| Regulatory frame for the specific site (device / drug / food / EU Annex 11) | Your Quality department. Not a web lookup |
| Whether renaming `*.tmp` → `*.json` in a synced library fires "When a file is created" | Test it in your tenant |
| Whether `dependency-review-action` v5 still accepts `deny-licenses` (if removed, the input is silently ignored) | The action's `action.yml` at the pinned SHA |
| Ruleset `bypass_actors` `actor_id: 5` = repository Admin role | GitHub REST docs for repository roles; check in Settings → Rules after applying |
| Which shell Codex uses to run hook commands on Windows (docs don't say). The rendered command (unquoted space-free executable + quoted script path) is tested through PowerShell and cmd in kit-ci on windows-latest; it still must be proven inside Codex on your machine | The "prove the guard runs" step in docs/getting-started/github-org-setup.md |
| Whether Codex runs hooks inside or outside its sandbox (matters for what a hook can touch) | Codex docs / your admin |
| Org-level "require actions pinned to a full-length commit SHA" policy availability | Your org's Settings → Actions page |
| Licenses/current versions of pip-audit, OSV-Scanner, CycloneDX tools, oletools, Whisper-family models | Each project's repo/registry on the day you adopt it (`$oss-supply-chain`) |
| Workday / time-and-attendance export formats and fields | Your HR systems owner |
| Any model's license and current version | the model card on the hub, on the day you choose it |
| FDA Computer Software Assurance guidance: current status | fda.gov guidance search "Computer Software Assurance" |
