# AGENTS.md: working on the agentjig repository

Instructions for any AI coding agent (Codex, Claude Code, Copilot, Cursor, Gemini CLI and others)
contributing to this repo. People should read [CONTRIBUTING.md](CONTRIBUTING.md).

## What this repo is

Agent skills (`plugins/*/skills/*/SKILL.md`, the open Agent Skills format), Codex subagents
(`agents/**/*.toml`), an opt-in Codex guard hook (`guard/`), and stdlib-only tools (`tools/`).

## Rules

1. Run before claiming done, and paste the output:
   `python tools/check_kit.py && python tools/check_kit.py --self-test && python tools/test_guard.py && python tools/test_intake.py && python tools/test_hw_probe.py`
2. Every behaviour change gets a test. Break the code once to see that test fail, then revert.
3. Guard rule changes come in pairs: commands that must be blocked, and look-alikes that must stay allowed.
4. Stdlib only in `guard/` and `tools/`. No new dependencies, no network calls, no telemetry.
5. Never add company data, real names, internal hostnames or secrets, not even in tests (build fake tokens at runtime).
6. External facts (limits, licenses, versions, APIs) need a source + date in `docs/sources.md`, or `[UNVERIFIED]`.
7. Skills: `name` must match the folder; `description` says when to use it and when not to; body under 500 lines.
8. Small diffs. Match existing style. Update `CHANGELOG.md` under `[Unreleased]`.

## Using the kit's skills while working here

When a task matches a skill's description, read that `SKILL.md` first. Most relevant here:
`build-verify` (every change), `oss-supply-chain` (anything that adds a dependency or Action),
`enterprise-guardrails`.
