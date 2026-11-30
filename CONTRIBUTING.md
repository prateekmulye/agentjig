# Contributing to agentjig

Thanks for helping. agentjig exists for teams that want AI-built software to be production-ready: web services,
SaaS, internal tools, CLIs and data pipelines, including regulated and locked-down environments. Contributions are held to the same bar the
kit asks of its users.

## Ground rules

1. **No company data, ever.** No real names, internal hostnames, documents, screenshots or
   numbers from any employer, in code, tests, issues or PRs. Use synthetic examples.
2. **Every external fact has a source and a date.** Product limits, licenses, versions, APIs and
   regulations change. Add them to [`docs/sources.md`](docs/sources.md) (verified table), or mark
   them `[UNVERIFIED]`.
3. **Tests that can fail.** Every behaviour change has a test, and you've broken the code once
   to see that test fail. The lint has a seeded-defect self-test. Keep it at 100%.
4. **Guard rules come in pairs:** commands that must be **blocked**, and look-alikes that must
   stay **allowed**. A guard that blocks normal work gets uninstalled.
5. **Small, readable, stdlib-only tools.** No new dependencies in `plugins/agentjig-guard/` or `tools/`.
   Anything that runs on a user's machine must be reviewable in minutes.

## Development

```bash
python tools/check_kit.py              # structure, forbidden components, secret patterns
python tools/check_kit.py --self-test  # each lint check proven able to fail
python tools/test_guard.py             # guard: blocks, allows, fail-closed, audit redaction
python tools/test_intake.py            # extractor: safety, correctness, no data rows
python tools/test_install.py           # skill installer: per-tool folders, backups, gate note
python tools/test_hw_probe.py          # hardware probe: sizing, catalog, recommendations
python tools/test_gate.py              # production gates: ledger, staleness, mutation, Stop hook
python tools/test_score.py             # reliability score: fail-to-pass, tampering, mutation, statistics
```

Python 3.11+ and git are required. CI runs the same on Windows and Linux, plus a Windows
end-to-end test of the installed hook through PowerShell and cmd.

## Adding a skill

- Skills go in `plugins/agentjig/skills/` and stay domain-neutral. Propose a new plugin in an issue first.
- `skills/<name>/SKILL.md` with `name` (matching the folder) and a `description` that says
  **when to use it and when not to**. Keep the body under 500 lines; put depth in `references/`.
- Optional `references/`, `assets/` (templates) and `scripts/` (stdlib Python, with tests in `tools/`).

## Adding an agent

`agents/core/<name>.toml` with `name`, `description` and `developer_instructions`.
Give it one lane, say what it must **not** do, and define its output format. Then run
`python tools/build_agents.py` to regenerate `plugins/agentjig/agents/<name>.md` for Claude Code;
`check_kit.py` fails if the generated files are stale.

## Pull requests

- Use the PR template. Paste the check output.
- Squash-merge only; `main` is protected and requires green CI on Windows and Linux.
- Update `CHANGELOG.md` under `[Unreleased]`.

## Releases (maintainers)

Bump `version` in every `plugins/*/.codex-plugin/plugin.json` and `plugins/*/.claude-plugin/plugin.json`, move `[Unreleased]` to a version section in
`CHANGELOG.md`, merge, then push a tag `vX.Y.Z`. The release workflow re-runs the checks and
publishes the zip, its SHA-256 and the notes.

## Conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
