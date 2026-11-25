---
name: excel-vba-teardown
description: Use when reverse-engineering an existing Excel workbook (sheets, formulas, named ranges, Power Query, pivot tables, VBA macros) into documented business rules, a data dictionary, and a migration plan, e.g. a production scheduler's planning workbook fed by SAP exports. Read-only analysis; never modifies the original workbook.
---

# Excel / VBA teardown

## Ground rules

- Work on a **copy**. Never open the scheduler's live file with write access.
- The workbook may contain real orders and names. It stays on company storage and never goes into a personal repo or an external tool. Commit only the *extracted rules and structure*, with values redacted, to the work repo.
- The output is for the human scheduler to confirm. Your reading of a formula is a hypothesis until they say "yes, that's the rule".

## Step 1: inventory (script it, don't eyeball it)

Run the `$knowledge-intake` extractor on a **copy** of the workbook. It is stdlib-only (no
openpyxl needed), never copies data rows, and produces the inventory below:

```powershell
python <knowledge-intake skill>\scripts\intake.py knowledge\sources knowledge\extract
```

It covers:
- Sheets: name, visibility, used range, header row. (You then classify each sheet as input / calc / output / lookup from the inventory; the tool doesn't.)
- Named ranges and tables (`ListObjects`).
- Formula census per sheet: unique formula patterns (normalize references with R1C1-style) and their counts. 10,000 cells are usually ~30 patterns.
- External links, data connections, Power Query (`xl/customXml`, `xl/connections.xml` inside the .xlsx zip).
- Conditional formatting and data validation (they often encode rules!).

For `.xlsm` macros: export the modules (VBA editor → right-click module → Export File) into
the sources folder, and the extractor indexes every Sub/Function with its line number. If there
are dozens of modules, `olevba` from oletools (check its license with `$oss-supply-chain`) can bulk-extract them, but it's a new
dependency (`$oss-supply-chain`). Run it on a copy and never execute the macros.

The sheet's own transcripts and notes (meetings where the scheduler explains the workbook)
go through the same extractor. Cite both when a rule appears in each.

## Step 2: trace the data flow

Draw it as a list, from input to output:
`SAP export (paste into "Raw")` → `Raw!A:Z` → `Clean` (formulas) → `Plan` (macro `BuildPlan`) → `Print`.
For each arrow, write down who does it, how often, how long it takes (ask!), and what breaks.

## Step 3: extract rules

For every formula pattern and macro procedure, write the rule in plain language in the
rules catalog `knowledge/rules.md` (row format in `$scheduling-optimization` assets): ID, wording, type (hard/soft/tie-break),
and source location. Typical hiding places:
- `IF`/`IFS` chains, which are decision rules
- `SUMIFS`/`COUNTIFS` against capacity tables, which are capacity rules
- Sort keys in macros (`.Sort Key1:=`), which are priority rules
- Hard-coded numbers (`*1.15`, `+30`), which are buffers and setup times. Each one is a question for the scheduler.
- Cells colored by hand, which are tacit rules. Interview for these.

## Step 4: interview (60 min, recorded only with consent)

Walk through last week's schedule with the scheduler: "Why is this order here and not
there?" Every answer is a rule or an exception. Capture **exceptions**: they matter more
than the rules.

## Step 5: measure the baseline (for the business case)

- Hours per week spent on scheduling, split into data prep vs. decisions
- Number of re-plans per week and their cause
- Errors caught late (wrong line, missing material)
Write these down **before** building anything. They are your before/after evidence.

## Deliverables

`inventory.md`, `dataflow.md`, `knowledge/rules.md` (signed off), `baseline.md`, the exported
`.bas` files, and a short list of "quick wins" (e.g. replace a 20-min manual paste with
Power Query or Office Scripts) that can ship in week 1.
