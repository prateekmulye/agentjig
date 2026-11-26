---
name: delivery-evidence
description: Use when writing status updates, demo scripts, release notes, impact summaries, business cases, or a promotion/self-review packet for a software project, and whenever a metric or claimed benefit is about to be shared with stakeholders. Turns engineering work into credible, quantified evidence with honest denominators.
---

# Delivery evidence

Impact you can't show didn't happen, as far as stakeholders are concerned. Impact you
overstate destroys trust. Both rules apply.

## Capture continuously (not at review time)

Append to `impact-log.md` (template in `assets/`) every week, in 3 lines per item:
**what shipped**, **who uses it**, **measured effect, with its source**.

## Metrics that hold up

| Area | Metric | How to measure honestly |
|---|---|---|
| Delivery | Lead time for changes (commit to production) | From git and deploy timestamps; median and n over a stated period |
| Delivery | Deployment frequency | Deploy log, same period before and after |
| Delivery | Change failure rate | Deploys that needed a rollback or hotfix / all deploys; state both counts |
| Delivery | Time to restore after an incident | Incident timestamps; report each incident when there are only a few |
| Quality | Defect escape rate | Bugs found in production / all bugs found, same period; state both counts |
| Product | Time saved per user on a task | Users' own time log or timed sessions, before vs after; state n users |
| Product | Task completion or error rate | Product analytics or usability sessions; state n |
| Product | Adoption: weekly active users / intended users | Platform or product logs |
| AI | Suggestion acceptance rate, precision per class | Recorded human decisions on AI output (n per class) |

Rules: state `n` and the period. Never extrapolate one week to a year without saying so.
"Saves ~4 h/week for one user (2-week pilot)" beats "saves 200 hours a year".

## Weekly update to stakeholders (5 lines, every week)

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
3. What's under the hood: system of record, where AI runs, audit trail (1.5 min, one diagram).
4. Results so far, with n (1 min).
5. What it would take to scale, with the approvals or resources needed (1 min).

## Release note (per version)

Version · date · what changed · who is affected · risk impact · test evidence · known
limits · approver.
