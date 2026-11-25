---
name: scheduling-optimization
description: Use when automating or assisting production scheduling, such as assigning orders to machines, lines, shifts and people with changeovers, capacities, due dates, skills and material constraints, or turning a human scheduler's rules (from Excel/VBA or interviews) into a constraint model with OR-Tools CP-SAT. Keeps the human scheduler in control via shadow mode, locks, and explanations.
---

# Production scheduling assistant (human-in-control)

**Goal:** the scheduler spends their time on judgment, not data shuffling. The engine
proposes; the scheduler decides. Never frame it as replacing them, in code, docs, or demos.

## Augment, never replace (design test for every feature)

| The tool takes on | The scheduler keeps |
|---|---|
| Copying, cleaning and validating SAP + workforce data | Priorities and customer trade-offs |
| Checking every hard rule, every time | Which rules bend this week, and why |
| Spotting conflicts early (staffing gaps, material, downtime) | Conversations with people: leads, supervisors, sales, the floor |
| Generating options and what-ifs in seconds | Choosing among options |
| Explaining each placement in rule language | Publishing the schedule (always a human action) |
| Keeping the plan stable (minimal changes) | Overrides, which feed back as rule candidates, never as errors |

If a feature removes a decision from the scheduler instead of giving them a better one, redesign it.
Ask `scheduler_advocate` to review every feature against this table.

Who it also helps: **shift leads** get a stable, readable plan per shift with crew needs;
**the floor** gets fewer last-minute changeovers and earlier warnings; **plant management**
gets on-time and utilization trends that are true.

## Phases (each phase ships something useful)

| Phase | Output | Exit criterion |
|---|---|---|
| 0. Teardown | Rules catalog in `knowledge/rules.md` (row format: `assets/rules-catalog.md`) + data dictionary, from `$excel-vba-teardown` | Scheduler signs off every rule as hard / soft / tie-break |
| 1. Data prep automation | One click: SAP export → cleaned, validated input tables (replaces manual copy-paste) | Same inputs as their workbook, verified on 3 past weeks |
| 2. Shadow mode | Engine schedules past weeks; diff vs. what the scheduler actually did | Every diff is explained: a missing rule, a data issue, or an engine improvement |
| 3. Assisted | Engine proposes; the scheduler locks/edits cells; re-solve around the locks | Scheduler chooses to use it for a live week |
| 4. What-if | "Machine 3 down Tue", "rush order X": re-plan in seconds with a minimal-change objective | Used in a real disruption |

## Model shape (CP-SAT)

- One **optional interval** per (operation, eligible resource): `presence` bool, `start`, `end`, `size`.
- `AddExactlyOne(presence over eligible resources)` per operation.
- `AddNoOverlap(intervals on resource)` per machine/line. Shifts and downtime are fixed intervals on the same resource.
- People and crews: `AddCumulative` with demand = crew size, capacity = headcount per shift and skill.
- Precedence (make → bottle → pack): `end[a] + lag <= start[b]`.
- Changeovers: sequence-dependent setup via `AddCircuit` per resource with arc literals, or a setup-matrix approximation. Start simple: product-family transitions.
- Locks: fixed `start` / `presence` for cells the scheduler pinned.
- **Objective, lexicographic** (solve in stages, fix the best value, then go to the next): 1) late jobs weighted by priority, 2) changeover time, 3) deviation from the previous published schedule (stability), 4) the scheduler's soft preferences.
- Time unit: minutes from the horizon start. Always set `max_time_in_seconds`, and report whether the result is OPTIMAL or FEASIBLE.

## Explainability (required for trust)

For every assignment, emit *why*: "Line 2 because Line 1 is unavailable (cleaning, Tue 06:00–10:00) and the order needs a 500 mL filler." Implement it as:
- Rule IDs from the catalog attached to each constraint (`R-012 allergen sequence`).
- When infeasible: drop soft constraints one by one, or use assumption literals (`AddAssumptions` + `SufficientAssumptionsForInfeasibility`) to name the rules in conflict, in the scheduler's words.

## I/O stays in Excel

Read the scheduler's input with `openpyxl`/`pandas`. Write a new workbook with the `Proposed`
schedule (same layout they use today), plus `Why` (explanation per row), `Diff vs last
published`, and `Warnings`. **They keep working in Excel.** A React Gantt UI comes later, if they want it.

## Tests

- Each rule in the catalog gets at least one tiny fixture test that fails if the rule is removed from the model (assert the specific violating assignment is impossible).
- Golden test: past week X input → schedule has 0 hard-rule violations (checked by an independent validator, not by the solver).
- **The validator is separate code** from the model: a plain-Python checker of every hard rule over the output table. It also checks the scheduler's own historical schedules, which finds hidden rules.

## People are capacity too

Machines are half the constraint. Qualified people on shift, holidays, PTO, certifications and
labor rules are the other half. Start with a **manual workforce workbook**, then move to a
Workday or time-system report export, and only then to an API. All three sit behind one
`WorkforceSource` port. Plan **skill capacity per shift** by default; supervisors assign named
people. See `references/workforce-data.md` (fields, privacy line, validation, CP-SAT mapping).

## Small AI models: only where they beat a rule

The solver is exact and explainable, so it stays the core. Models sit around it: duration and
changeover estimates from history, order-remark triage, plain-language what-if parsing, question
routing. Each one ships only if it beats a simple baseline, and only as a suggestion. See
`references/ai-assist.md` for the decision rule, the ranked uses, and how to use a
personal or fine-tuned small model safely.

## Agent team for this project (Codex subagents in `agents/`)

| Order | Agent | Lane |
|---|---|---|
| 1 | `rules_analyst` | Sources (workbook, VBA, transcripts) → cited rules catalog + open questions. Never writes engine code |
| 2 | `data_integrator` | SAP export + workforce sources → validated input tables + warnings, behind ports |
| 3 | `scheduling_modeler` | Rules catalog → CP-SAT model, objective stages, explanations. Only implements **confirmed** rules |
| 4 | `schedule_validator` | Independent plain-Python checker of every hard rule; checks engine output **and** historical human schedules. Never reads the model code |
| 5 | `ml_evaluator` | Decides whether a proposed model beats its baseline; owns the eval sets. Default answer: "use the rule" |
| 6 | `scheduler_advocate` | Reviews every feature and output workbook from the human scheduler's seat, using the augment table above |
| gate | `verifier`, `compliance_reviewer` | As for every change |

Keep the validator and modeler in separate contexts. A checker written by the model's author
shares its blind spots.

See `references/cpsat-skeleton.md` for a runnable starting point.
