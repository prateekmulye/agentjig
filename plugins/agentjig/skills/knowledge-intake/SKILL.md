---
name: knowledge-intake
description: Use when a project has local source material such as docs, meeting transcripts (.vtt/.srt preferred; .docx supported), slide decks, exported VBA, or the user's working Excel files (e.g. a team's planning workbook), and the agent must learn from it before designing or building. Extracts it offline with a stdlib-only script, then distills it into a cited, pseudonymized project knowledge base. Use again whenever new sources arrive.
---

# Knowledge intake (offline, cited, private)

The richest requirements live in the user's files, not in prompts. This skill turns them
into a knowledge base the agent can rely on **without anything leaving the machine** and without
dumping raw files into the context window (which costs credits and leaks detail).

## Folder contract (inside the project repo)

```
knowledge/
  sources/      raw files: copies or a shortcut to the source folder.       GIT-IGNORED
  extract/      script output: verbatim text/inventories + MANIFEST + INDEX. GIT-IGNORED
  notes/        one distilled page per source, cited.                        committed
  INDEX.md      the map the agent reads first.                               committed
  requirements.md  rules.md  glossary.md  decisions.md  open-questions.md  stakeholders.md
```

Add `knowledge/sources/` and `knowledge/extract/` to `.gitignore` **before** the first
commit. Put the knowledge base in the project's `AGENTS.md`: "Read `knowledge/INDEX.md` before designing."

## Step 1: extract (deterministic, no AI)

```powershell
python <this skill>\scripts\intake.py knowledge\sources knowledge\extract
```

- Python 3.11+ stdlib only. It reads, never writes, the sources. It is incremental (SHA-256), and the speaker map stays in `extract/.speaker-map.local.json`.
- Excel: sheets, header row, a **formula census** (thousands of cells collapse to a few R1C1 patterns), validation and conditional-format rules, tables, names, connections, Power Query/VBA presence. It never copies data rows.
- VBA: export modules from the VBA editor (right-click → Export File) into `sources/`. They get indexed by procedure. **Never run macros.**
- Meetings: use the transcript download (`.vtt` preferred: it has speaker tags). In `.vtt`/`.srt`, speakers become `Speaker 1..n`; `.docx` transcripts are extracted as documents and **keep names** (the output carries a warning), so prefer `.vtt`; rename them to *roles* (`"Jane Doe": "Domain owner"`) with `--speaker-map`. Video files are listed with their matching transcript.
- No transcript? Optional local transcription with a Whisper-family model, but only after model approval (`$enterprise-guardrails`). Output a `.vtt` next to the video, then re-run intake.
- PDF, `.xls` and `.doc` are skipped with instructions (re-save a copy in an open format).

## Step 2: distill one source at a time (agent, medium effort)

For each `extract/**.md` (start with `extract/INDEX.md`), write `notes/<same name>.md`, at most one page:

```
# <source title>   (source: <path>, sha <first 12>)
## What this is            1–2 lines
## Facts                   bullet per fact, each with a citation
## Rules / constraints     candidate rules → also append to rules.md as R-??? (status: candidate)
## Decisions               who decided what, when
## Open questions          what is ambiguous or contradicts another source
```

**Citation format, required on every bullet:** `[src: meetings/kickoff.vtt @00:14:32]`,
`[src: plan.xlsm Plan!K2:K400 pattern #3]`, `[src: Module1.bas BuildPlan L120]`,
`[src: notes.docx §Scope]`. No citation means it doesn't go in.

Rules for distilling:
- Never invent. If a source is unclear, write the question to `open-questions.md`.
- Contradictions between sources are gold. Record both, with both citations.
- Roles, not names, in committed files ("Domain owner", "Support lead"). Keep names in the local speaker map only.
- No raw data values (order or account numbers, quantities, personal details) in `notes/`. Patterns and rules only.

## Step 3: merge and index

Update the topic files (`requirements.md`, `rules.md`, `glossary.md`, ...) from the notes, keeping
the citations. Then refresh `INDEX.md`: one line per topic file and per note, plus "what's still
unknown". The template is in `assets/knowledge-base-template.md`.

## Step 4: human confirmation

The user and the domain owner (the person who owns the business rules) review `rules.md` and `open-questions.md`.
A rule is `confirmed` only when they say so (record who and when). Engineering builds against
**confirmed** rules; candidates are shown as such.

## Re-runs

New meeting, new workbook version: drop it in `sources/`, re-run Step 1 (only changed files are
processed), and distill just the new or changed extracts. The manifest marks removed sources.
