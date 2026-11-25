# Manufacturing Scheduling Assistant: design

## Principle

**The scheduler stays the decision-maker.** The tool removes data shuffling, catches rule
violations, and proposes options. The scheduler accepts, locks, edits, and publishes.
Say this out loud in every meeting. It is also why adoption will happen.

## Today

SAP export → the scheduler's Excel workbook (several sheets, formulas, macros/VBA, built
with Copilot's help) → a weekly or monthly schedule across machines and people (make,
bottle, pack).

## Target flow

```
SAP export (same as today)      Workforce: manual workbook → later HR/time-system export
   │  (synced folder)               (skills, shifts, PTO, holidays; pseudonymous IDs)
   └──────────────┬─────────────────┘
                  ▼
[1] Input builder (Python)   cleans and validates; flags problems *before* planning
   │      e.g. "Order 4711 has no routing for Line 3", "Tue night: 2 of 3 qualified fillers",
   │      "Certification for W-0137 expires Dec 12", "Order due on plant holiday"
   ▼
[2] Engine (OR-Tools CP-SAT)   hard rules = constraints; soft rules = weighted objective;
   │                            scheduler's locks respected; time-limited solve
   ▼
[3] Independent validator      checks every hard rule on the output (separate code)
   ▼
[4] Output workbook            Proposed (their layout) · Why · Diff vs last published ·
   │                            Warnings · KPIs (late orders, changeovers, utilization)
   ▼
Scheduler reviews in Excel → locks/edits → [re-solve around locks] → publishes as today
```

The scheduler's workbook doesn't get "replaced". It gets a powerful new input and a
safety net. Later (if wanted): a React Gantt with drag-to-lock and what-if, on localhost.

## Phases and dates

| Phase | What | When | Exit |
|---|---|---|---|
| 0 | Workbook teardown + interviews → **rules catalog** signed off; **baseline** hours measured | Week of Nov 30 | Signed catalog, baseline numbers |
| 1 | Input builder: SAP export → validated tables (the first visible win: hours of copy/paste gone) | Week of Dec 7 | Produces identical inputs on 3 past weeks |
| 2 | Engine + validator in **shadow mode** on 2–3 past weeks; review the diffs with the scheduler | Week of Dec 14 | Every diff explained; validator finds 0 hard violations |
| 3 | Assisted mode on a live week (scheduler's choice) | Jan | Used for a real publish |
| 4 | What-if / disruption re-plan; React Gantt if wanted | Q1 | Used in a real disruption |

## Engine design notes

- Start with one area or line group and a 1-week horizon. Grow both after shadow mode works.
- Objective stages: (1) priority-weighted lateness, (2) changeover minutes, (3) stability vs. the last published schedule, (4) soft preferences. Solve lexicographically, so the scheduler can understand *why* the engine traded what it traded.
- Every constraint carries a rule ID from the catalog, so explanations and infeasibility messages use the scheduler's language.
- Report solver status (OPTIMAL vs FEASIBLE within the time limit) on the output sheet. Don't hide it.

## Data & integration

- No SAP integration in phase 1. The scheduler keeps exporting the same report. (A direct SAP read is an IT project: ask later, with results in hand.)
- Master data the engine needs (eligibility matrix, rates, setup times, crew sizes, shift calendar) lives in **one config workbook or SharePoint list owned by the scheduler**. It is not hard-coded.
- Store each run: inputs hash, config version, engine version, outputs, and who published. That makes a run reproducible, which matters if schedules are ever questioned.

## People data (who can work, when, on what)

The optimum depends as much on **qualified people on shift** as on machines. Three stages, all
behind one `WorkforceSource` port (details: skill `scheduling-optimization`,
`references/workforce-data.md`):

1. **Manual workbook** (week 1): sheets for skills, shift pattern, availability, and plant calendar. The scheduler or supervisor maintains it, using pseudonymous worker IDs.
2. **Report export** from Workday or the time-and-attendance system, scheduled to a SharePoint library (IT pack #13).
3. **API** only if export proves too slow, as a formal IT integration.

Default planning level: **skill capacity per shift** ("Line 2 night needs 3 × filler-qualified").
Supervisors assign the named people. Labor rules come from HR as hard constraints. No pay,
performance or absence reasons ever enter the system, and individual productivity is never scored.

## Small AI models: only where they beat a rule

The solver stays the core. It is exact, explainable and repeatable. Models are added
around it **only when they beat a simple baseline** in a date-split evaluation, and only as
suggestions (details: `references/ai-assist.md`):

| Ranked use | Model | Baseline it must beat |
|---|---|---|
| Duration / changeover estimates from history | quantile regression / gradient boosting (CPU) | routing standard times |
| SAP order-remark triage (rush, holds) | small text classifier, or a small fine-tuned router-style model | keyword rules |
| Plain-language what-if ("Line 3 down Tue") | small local LLM, JSON-schema output, shown for confirmation | dropdown form |
| Routing the scheduler's questions | small router (keyword vs fine-tuned) | keyword router |

A personal fine-tuned model (e.g. your own router) is welcome if it passes model approval.
It must run locally, and if it's retrained, that happens only inside company systems, on company
data, with the weights staying company property. "The baseline won" is a good, honest result.

## How Codex builds it (agent sequence)

`rules_analyst` (sources → cited rules) → **scheduler confirms rules** → `data_integrator`
(SAP + workforce inputs, warnings) → `scheduling_modeler` (CP-SAT, confirmed rules only) →
`schedule_validator` (independent checker, separate context; also checks historical human
schedules) → `scheduler_advocate` (does this help the human?) → `verifier` → shadow-mode review
with the scheduler. `ml_evaluator` is called only when someone proposes a model.

## GxP note

Production scheduling is usually not a GxP record by itself, but if published schedules
drive batch-record creation or line clearance, ask Quality (IT pack #9). Build the run
log anyway.

## Success metrics (baseline in phase 0, re-measure after phase 3)

- Scheduler hours/week: data prep vs. decisions
- Time to produce the weekly schedule; time to re-plan after a disruption
- Late orders, changeover minutes, and line utilization from the published schedules
- Rule violations caught by the validator before publishing

## Risks

| Risk | Mitigation |
|---|---|
| Scheduler feels threatened | Co-design, their language, their workbook, credit them in every demo |
| Hidden rules not in the workbook | Validator run against *their historical schedules* surfaces them |
| Data quality in SAP export | The input builder's warnings are themselves a deliverable |
| Solver too slow at monthly horizon | Rolling horizon: detailed week 1, coarse weeks 2–4 |
