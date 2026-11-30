# AGENTS.md: working on the agentjig repository

Instructions for any AI coding agent (Codex, Claude Code, Copilot, Cursor, Gemini CLI and others)
contributing to this repo. People should read [CONTRIBUTING.md](CONTRIBUTING.md).

## What this repo is

Two plugins, each with a Codex manifest (`plugins/*/.codex-plugin/plugin.json`) and a Claude Code
manifest (`plugins/*/.claude-plugin/plugin.json`):

- `plugins/agentjig/`: agent skills (`skills/*/SKILL.md`, the open Agent Skills format) and a
  read-only SessionStart hook (`hooks/`) that loads the `using-agentjig` primer.
- `plugins/agentjig-guard/`: the opt-in guard hook (`hooks/`, `scripts/agentjig_guard.py`).

Subagents are defined once in `agents/**/*.toml` (Codex format). `plugins/agentjig/agents/*.md`
(Claude Code format) are generated from them by `python tools/build_agents.py`; edit the TOML,
never the generated files. Stdlib-only tools live in `tools/`.

## Rules

1. Run before claiming done, and paste the output:
   `python tools/check_kit.py && python tools/check_kit.py --self-test && python tools/test_guard.py && python tools/test_intake.py && python tools/test_install.py && python tools/test_hw_probe.py && python tools/test_gate.py && python tools/test_score.py`
2. Every behaviour change gets a test. Break the code once to see that test fail, then revert.
3. Guard rule changes come in pairs: commands that must be blocked, and look-alikes that must stay allowed.
4. Stdlib only in `plugins/agentjig-guard/`, skill `scripts/` and `tools/`. No new dependencies, no network calls, no telemetry.
5. Never add company data, real names, internal hostnames or secrets, not even in tests (build fake tokens at runtime).
6. External facts (limits, licenses, versions, APIs) need a source + date in `docs/sources.md`, or `[UNVERIFIED]`.
7. Skills: `name` must match the folder; `description` says when to use it and when not to; body under 500 lines.
8. Small diffs. Match existing style. Update `CHANGELOG.md` under `[Unreleased]`.

## Using the kit's skills while working here

When a task matches a skill's description, read that `SKILL.md` first. Most relevant here:
`build-verify` (every change), `oss-supply-chain` (anything that adds a dependency or Action),
`enterprise-guardrails`.
