# AGENTS.md — <PROJECT NAME>

Copy to the project root as `AGENTS.md`. Keep it under ~8 KB: Codex caps combined
AGENTS.md content at `project_doc_max_bytes` (default 32 KiB), and every byte is paid
for in every session.

## Project

- **Problem:** <one sentence, in the user's words>
- **Users:** <roles, e.g. "line leads on tablets, wearing gloves", "1 production scheduler">
- **System of record:** <e.g. SharePoint list `GembaObservations` on site <alias>>
- **Regulatory frame:** <e.g. QMSR/ISO 13485 | 21 CFR 211 | EU GMP Annex 11 | company QMS>, confirmed by <Quality contact> on <date>
- **GxP classification:** <GxP / non-GxP / TBD with Quality>. If TBD, treat it as GxP.
- **Deploy target:** <local Docker on <host>, Power Apps environment <name>, ...>

## Stack

- Backend: <Python 3.12 + FastAPI | Java 21 + Spring Boot>
- Frontend: <React + TypeScript + Vite | Power Apps canvas | Power Apps code app>
- Data: <Postgres 16 in Docker | SharePoint lists> + backup to <SharePoint library>
- Tests: <pytest | JUnit 5 | Vitest + Playwright>

## Commands (Codex: run these, do not guess)

```powershell
<setup>   # e.g. uv sync ; npm ci
<test>    # e.g. uv run pytest -q ; npm test
<lint>    # e.g. uv run ruff check . ; npm run lint
<run>     # e.g. docker compose up -d
```

## Read first

- `knowledge/INDEX.md`: what we know from the user's sources (cited). Raw material in `knowledge/sources/` and `knowledge/extract/` is git-ignored: read it, never commit it.
- `docs/delivery/STATUS.md`: which delivery-loop stage each feature is in. Do the current stage only.

`.gitignore` must contain: `knowledge/sources/`, `knowledge/extract/`, `.env`, `secrets/`.

## Rules

0. Work through `$delivery-loop`. Never skip a stage gate; "done" means the production DoD is met.
1. Load `$enterprise-guardrails` before adding any integration, model, or data flow, and `$oss-supply-chain` before any dependency. If the agentjig guard blocks something, explain why it's needed to the user. Never try to work around it.
2. Every task starts with a verifiable target: a failing test, a screenshot to match, or a falsifiable sentence.
3. Surgical diffs. Match existing style. Do not refactor what isn't broken.
4. Before declaring done: run tests, then ask for the `verifier` subagent on the diff. A PASS means "could not break it", not "correct".
5. Any record a regulator or auditor might read: follow `$regulated-software` (audit trail, attributable, no silent edits).
6. AI output is a suggestion with model name, version and confidence attached. A human confirms it before it becomes a record.
7. Never write secrets, real employee names, or production data into code, tests, fixtures, or commit messages. Use synthetic fixtures.
8. If a requirement is ambiguous, list the readings and ask. Do not pick one silently.

## Cost discipline (Codex credits are a budget)

- Use low reasoning effort for mechanical edits, renames and formatting. Use high only for design, debugging and review.
- Point Codex at specific files. Do not ask it to "look around the repo".
- Reuse skills instead of re-explaining context in prompts.

## Layout

```
<fill in once the skeleton exists>
```
