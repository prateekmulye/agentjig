# Contributing to agentjig

Thanks for helping. agentjig exists for people who ship software where mistakes are expensive:
regulated, locked-down, and audited environments. Contributions are held to the same bar the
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
5. **Small, readable, stdlib-only tools.** No new dependencies in `guard/` or `tools/`.
   Anything that runs on a user's machine must be reviewable in minutes.

## Development

```bash
python tools/check_kit.py              # structure, forbidden components, secret patterns
python tools/check_kit.py --self-test  # each lint check proven able to fail
python tools/test_guard.py             # guard: blocks, allows, fail-closed, audit redaction
python tools/test_intake.py            # extractor: safety, correctness, no data rows
```

Python 3.11+ and git are required. CI runs the same on Windows and Linux, plus a Windows
end-to-end test of the installed hook through PowerShell and cmd.

## Adding a skill

- Put it in the right pack: `plugins/agentjig/` (core, domain-neutral),
  `plugins/agentjig-microsoft365/`, or `plugins/agentjig-manufacturing/`. Propose a new pack in an issue first.
- `skills/<name>/SKILL.md` with `name` (matching the folder) and a `description` that says
  **when to use it and when not to**. Keep the body under 500 lines; put depth in `references/`.
- Optional `references/`, `assets/` (templates) and `scripts/` (stdlib Python, with tests in `tools/`).

## Adding an agent

`agents/<core|manufacturing>/<name>.toml` with `name`, `description` and `developer_instructions`.
Give it one lane, say what it must **not** do, and define its output format.

## Pull requests

- Use the PR template. Paste the check output.
- Squash-merge only; `main` is protected and requires green CI on Windows and Linux.
- Update `CHANGELOG.md` under `[Unreleased]`.

## Releases (maintainers)

Bump `version` in every `plugins/*/plugin.json`, move `[Unreleased]` to a version section in
`CHANGELOG.md`, merge, then push a tag `vX.Y.Z`. The release workflow re-runs the checks and
publishes the zip, its SHA-256 and the notes.

## Conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
