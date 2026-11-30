# Sources and verification status

Facts about outside products change. This page records what was checked, where, and when.
Anything not listed here is `[UNVERIFIED]` and must be checked before you rely on it.

## Plugins, hooks, landscape and prior art (fetched or tested 2026-11-25)

| Claim | Source |
|---|---|
| Codex plugins may ship `hooks/hooks.json`; Codex sets `CLAUDE_PLUGIN_ROOT`/`CLAUDE_PLUGIN_DATA` for compatibility; plugin hooks need review/trust (`/hooks`) | developers.openai.com/plugins/build/plugins.md; learn.chatgpt.com/docs/hooks |
| **Tested, Codex CLI 0.153.4:** with a root `plugin.json` present, Codex ignores the plugin's hooks (`hooks/list` shows none); with only `.codex-plugin/plugin.json` declaring `"hooks": "./hooks/hooks.json"` they load. `codex plugin add <plugin>@<marketplace>` installs non-interactively | local test in an isolated `CODEX_HOME`; app-server `hooks/list` |
| **Tested:** SessionStart, UserPromptSubmit, PreToolUse and Stop plugin hooks fire in a real `codex exec` run; a Stop `decision: block` made the agent run the gates to READY | local test, isolated `CODEX_HOME` |
| Stop hook: `{"decision":"block","reason":…}` or exit 2 keeps the agent working; `stop_hook_active` input; Claude Code caps at 8 consecutive continuations; Codex documents no cap and requires JSON on stdout for Stop | code.claude.com/docs/en/hooks; learn.chatgpt.com/docs/hooks |
| Claude Code best practices: deterministic enforcement via a `Stop` hook; "keep the enforced set small"; `/goal` evaluator "doesn't run commands or read files independently" | code.claude.com/docs/en/best-practices; code.claude.com/docs/en/goal |
| Existing Stop-hook DoD tools: done-gate (tests after last edit, waivers), doneguard (typecheck/lint/tests, Codex support), dod-guard | github.com/davepoon/buildwithclaude; github.com/abranchesia/doneguard; github.com/atoslins/dod-guard |
| Superpowers 7.0.2 (MIT, Jesse Vincent) and Ponytail (MIT, Dietrich Gebert) ship Codex marketplaces at `.agents/plugins/marketplace.json` | github.com/obra/superpowers; github.com/DietrichGebert/ponytail |
| Anthropic trademark guidelines: no use implying sponsorship or endorsement | anthropic.com/legal/trademark-guidelines |
| Eliminative argumentation / defeaters | SEI CMU/SEI-2012-TR-002 and CMU/SEI-2015-TR-005; arXiv:2405.15800 |
| Proof-carrying code | Necula, POPL 1997, doi:10.1145/263699.263712 |
| Verifying traces | Mokhov, Mitchell, Peyton Jones, ICFP 2018, doi:10.1145/3236774 |
| Separation of duty | Clark & Wilson, IEEE S&P 1987, doi:10.1109/SP.1987.10001 |
| LLMs and self-verification | Huang et al., arXiv:2310.01798 (ICLR 2024); Panickssery, Bowman, Feng, arXiv:2404.13076 |
| Mutation testing | DeMillo, Lipton, Sayward 1978, doi:10.1109/C-M.1978.218136; Just et al. FSE 2014, doi:10.1145/2635868.2635929; Meta mutation-guided tests arXiv:2501.12862 |
| Enforceable policies (monitors enforce safety properties) | Schneider, ACM TISSEC 2000, doi:10.1145/353323.353382 |
| Plausible-but-wrong agent patches: 29.6% of plausible SWE-bench patches behave differently from ground truth | arXiv:2503.15223 |
| in-toto; SLSA provenance v1.2 current | usenix.org/conference/usenixsecurity19/presentation/torres-arias; slsa.dev/spec/v1.2/provenance |
| WCAG 2.2 thresholds used by `ux_reviewer` | w3.org/TR/WCAG22/ |
| Assured LLM-based SE: filters discard code unless it does not regress | arXiv:2402.04380 |
| TestGen-LLM: ordered filters; a test that does not pass on every one of five runs is flaky | arXiv:2402.09171 (FSE 2024) |
| Google mutation testing at scale: mutants on changed covered lines, one per line, arid nodes suppressed, ≤7× changed files | arXiv:2102.11378 |
| UTBoost: patch-correctness via generated tests; log-parser errors mislabelled patches | arXiv:2506.09289 |
| SWE-bench Verified: three labels per sample, highest severity wins | openai.com/index/introducing-swe-bench-verified |
| Ekstazi: tests depend on files; re-run only when dependencies change | Gligoric et al., ISSTA 2015 |
| Bazel remote caching / Nix content addressing: action key = inputs + command + environment | bazel.build/remote/caching; nix.dev |
| git notes attach data to objects without changing them; git-appraise stores review data in notes | git-scm.com/docs/git-notes; github.com/google/git-appraise |
| in-toto Statement v1; SLSA VSA; TUF expiry | github.com/in-toto/attestation; slsa.dev/spec/v1.2; theupdateframework.github.io/specification |
| STPA: losses, hazards, unsafe control actions (4 types), loss scenarios | STPA Handbook, Leveson & Thomas, 2018 |
| DeFlaker: failing tests that didn't execute changed code are likely flaky | Bell et al., ICSE 2018 |
| AgentSpec: trigger/check/enforce rules for agent actions | arXiv:2503.18666 |
| Ironies of automation; misuse/disuse of automation | Bainbridge, Automatica 1983; Parasuraman & Riley, Human Factors 1997 |
| AlphaCodium (rejected: a generation flow, not a gate) | arXiv:2401.08500 |
| Claude Code permission modes (default, acceptEdits, plan, auto, dontAsk, bypassPermissions); hooks receive `permission_mode`; subagents inherit plan mode | code.claude.com/docs/en/permission-modes; /hooks; /sub-agents |
| Claude Code `/goal` is a session-scoped prompt-based Stop hook; its evaluator reads only the transcript | code.claude.com/docs/en/goal |
| Stop runs for the main agent; subagents fire SubagentStop; Stop input includes `background_tasks`; SessionStart `additionalContext` capped at 10,000 chars | code.claude.com/docs/en/hooks |
| Codex: sandbox modes, approvals, `/plan`, `/goal`, `codex exec` defaults, custom agents (TOML) spawned only on request, SubagentStart/SubagentStop hooks | learn.chatgpt.com/docs (sandboxing, prompting, long-running-work, non-interactive-mode, agent-configuration/subagents, hooks) |
| Superpowers 7.0.2: SessionStart hook only; Ponytail 5.3.3: SessionStart, UserPromptSubmit, SubagentStart; `ponytail-gain` shows benchmark medians | github.com/obra/superpowers; github.com/DietrichGebert/ponytail |
| ASD-STE100: free PDF from ASD; "Simplified Technical English, ASD-STE100" is a copyright and trademark of ASD (EUTM 017966390) | asd-ste100.org (request page, FAQ) |
| Reward hacking evidence: ImpossibleBench (arXiv:2510.20270), METR (2025-06-05), OpenAI CoT monitoring (arXiv:2503.11926), Claude 4 system card §6 | arxiv.org; metr.org; assets.claude.com |
| SWE-bench FAIL_TO_PASS / PASS_TO_PASS | arXiv:2310.06770 |
| Pseudo-tested methods: Niedermayr et al. 2016 (arXiv:1611.07163); Vera-Pérez et al. EMSE 2019 (arXiv:1807.05030) | ar5iv |
| Coverage vs effectiveness: Inozemtseva & Holmes, ICSE 2014 | cs.ubc.ca |
| Flaky tests: Luo et al., FSE 2014; TestGen-LLM five runs (arXiv:2402.09171) | huang.isis.vanderbilt.edu; arxiv.org |
| Clopper–Pearson exact bound recommended over Wilson for guaranteed coverage (via Thulin, arXiv:1303.1288) | ar5iv |
| Non-compensatory aggregation (EU JRC composite indicators, step 7); Graydon & Holloway NASA TM-2016-219195 | knowledge-for-policy.ec.europa.eu; ntrs.nasa.gov |
| Held-out tests add little over an LLM judge in EvilGenie (arXiv:2511.21654); correlated failures of independent versions (Knight & Leveson 1986, summary only) | arxiv.org; kth.se |
| Licences: in-toto Apache-2.0; SLSA and TUF Community Specification License 1.0; STPA handbook © Leveson & Thomas | see docs/research-and-licensing.md |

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
| Skills folder per tool: Claude Code `~/.claude/skills` / `.claude/skills`; others vary (Gemini CLI, OpenCode): use `install_skills.py --dest` when unsure | Each vendor's current docs |
| Copilot skills: project `.github/skills`, `.claude/skills` or `.agents/skills`; personal `~/.copilot/skills` or `~/.agents/skills`; surfaces: Copilot CLI, cloud agent and code review, agent mode in VS Code, Visual Studio and JetBrains; "supported locations depend on the surface" | docs.github.com/en/copilot/concepts/agents/about-agent-skills (2026-11-30) |
| Cursor skills: project `.agents/skills`, `.cursor/skills`; user `~/.agents/skills`, `~/.cursor/skills`; also loads `.claude/skills`, `.codex/skills`, `~/.claude/skills`, `~/.codex/skills`; only `~/.cursor/skills` syncs to Cloud Agents | cursor.com/docs/skills (2026-11-30) |
| Cursor reads `AGENTS.md` in the project root and subdirectories | cursor.com/docs/context/rules (2026-11-30) |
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
| Any model's license and current version | the model card on the hub, on the day you choose it |
| FDA Computer Software Assurance guidance: current status | fda.gov guidance search "Computer Software Assurance" |
