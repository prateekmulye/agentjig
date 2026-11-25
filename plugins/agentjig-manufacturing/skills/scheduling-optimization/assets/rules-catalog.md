# Scheduling rules catalog: <site/area>

The single source of truth for what the engine must respect. The scheduler owns this
document; engineering implements it. Every rule has an ID used in code, tests and explanations.

| ID | Rule, in the scheduler's words | Type | Source (sheet!cell / macro / interview date) | Data needed | Implemented | Test |
|---|---|---|---|---|---|---|
| R-001 | Each order runs on exactly one eligible line | Hard | Interview 2026-12-01 | eligibility matrix | ☐ | test_R001 |
| R-002 | No production during planned cleaning or maintenance | Hard | Sheet "Downtime" | downtime calendar | ☐ | test_R002 |
| R-0xx | Prefer to run <family A> before <family B> on the same day | Soft (weight ?) | Macro `SortOrders` line 120 | product family | ☐ | |
| R-0xx | If two orders tie, earlier SAP creation date first | Tie-break | Formula `Plan!K:K` | created date | ☐ | |

Types:
- **Hard**: never violated. If it can't be satisfied, the engine reports a conflict.
- **Soft**: violations cost points. The weight is agreed with the scheduler.
- **Tie-break**: only orders otherwise-equal choices.
- **Hidden**: found by checking historical schedules. Confirm with the scheduler before adding.

## Open questions for the scheduler

| # | Question | Answer | Date |
|---|---|---|---|
