---
name: delivery-evidence
description: Use when writing status updates, demo scripts, release notes, impact summaries, business cases, or a promotion/self-review packet for internal projects, and whenever a metric or claimed benefit is about to be shared with stakeholders. Turns engineering work into credible, quantified evidence with honest denominators.
---

# Delivery evidence

Impact you can't show didn't happen, as far as a promotion committee is concerned. Impact you
overstate ends careers. Both rules apply.

## Capture continuously (not at review time)

Append to `impact-log.md` (template in `assets/`) every week, in 3 lines per item:
**what shipped**, **who uses it**, **measured effect, with its source**.

## Metrics that matter in manufacturing

| Project | Metric | How to measure honestly |
|---|---|---|
| Scheduling | Scheduler hours/week on data prep | Their own time log for 2 weeks before + 2 after; state n=1 person |
| Scheduling | Re-plans per week; late orders | From published schedules, same weeks |
| Scheduling | Time to re-plan after a disruption | Stopwatch on real events; report each event, not an average of 2 |
| Gemba | Time from observation to assigned action | Timestamps in the list (median, n) |
| Gemba | % of actions closed on time | List data, before vs after, same areas |
| Gemba | Walk completion rate, observations per walk | List data |
| Both | Adoption: weekly active users / intended users | Platform logs |
| AI | Suggestion acceptance rate, precision per class | ai_finding decisions (n per class) |

Rules: state `n` and the period. Never extrapolate one week to a year without saying so.
"Saves ~4 h/week for one scheduler (2-week pilot)" beats "saves 200 hours a year".

## Weekly update to your manager (5 lines, every Friday)

```
Shipped: <...>
Evidence: <metric + source>
Next week: <...>
Blocked on: <approval / person>, asked <date>
Risk: <one line, or "none">
```

## Demo script skeleton (8 minutes)

1. The problem in the user's words (30 s), plus the baseline number.
2. Live walkthrough of the real flow (4 min).
3. What's under the hood: SharePoint as record, local AI, audit trail (1.5 min, one diagram).
4. Results so far, with n (1 min).
5. What it would take to scale, with the IT asks (1 min).

## Release note (per version)

Version · date · what changed · who is affected · risk impact · test evidence · known
limits · approver.
