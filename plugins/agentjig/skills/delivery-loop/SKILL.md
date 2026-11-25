---
name: delivery-loop
description: Use at the start of any new feature, app, service, or major change, and whenever asked "where are we" or "what's next". Runs the production delivery loop (intake, research, requirements, design, review, redesign, build, test, release, learn) with entry/exit gates, named agents, and required artifacts, so Codex ships production-ready systems instead of prototypes. Works alongside Superpowers and Ponytail if installed.
---

# Production delivery loop

AI makes building fast. That makes it easy to ship a prototype and call it a product. This
loop keeps the speed and adds the **gates** that make work production-ready and *visibly*
senior: every stage leaves an artifact a reviewer, auditor, or promotion committee can read.

## How it fits with your other skills

- **Superpowers** (brainstorming, plans, TDD, subagent execution): use its process *inside* stages 0, 3 and 6. This loop decides *when* a stage is done; Superpowers decides *how* to work inside it.
- **Ponytail** (minimalism): applies in stages 3 and 6. Build the smallest design that meets the **production Definition of Done** (`references/production-readiness.md`). Minimal never means skipping validation, error handling, security, tests, or the runbook. Ponytail agrees.
- **Data skill / knowledge-intake**: stages 1–2.

## The loop

| # | Stage | Agent(s) | Output artifact (`docs/delivery/<feature>/`) | Exit gate (all must be true) |
|---|---|---|---|---|
| 0 | **Intake** | main thread | `brief.md`: problem, users, value, success metric + baseline, constraints, out of scope | Owner agrees in writing; the metric is measurable |
| 1 | **Research & data** | main + `$knowledge-intake` | `knowledge/` updated; `research.md` (internal sources + external facts with URL + date) | Open questions listed with owners; every external fact has URL + date, or is marked [UNVERIFIED] and listed as an open question |
| 2 | **Requirements** | `requirements_analyst` | `requirements.md`: REQ-ids, user stories, Given/When/Then acceptance criteria, NFRs (perf, security, privacy, a11y, compliance) | Each REQ testable + traced to a source; stakeholder sign-off |
| 3 | **Design** | `architect` (+ domain agents) | `design.md` + ADRs: context diagram (Mermaid), data model, interfaces/ports, threat model (STRIDE-lite), test strategy, rollout + rollback | Every REQ mapped to a design element; risks named |
| 4 | **Review** | `verifier`, `compliance_reviewer`, `ux_reviewer` (+ `scheduler_advocate` for scheduling) | `review.md`: findings with severity | No BLOCKER open |
| 5 | **Redesign** | `architect` | updated `design.md`; decisions in ADRs | All findings fixed or accepted *with a reason*; max 2 loops 3→5, then escalate to the human |
| 6 | **Build** | main thread (+ `data_integrator`, `scheduling_modeler`...) | Small PRs, one vertical slice each, TDD | Each PR: tests first, CI green, `verifier` PASS, DoD checklist ticked |
| 7 | **Test** | `test_engineer` (+ `schedule_validator`) | `test-report.md`: unit/integration/contract/e2e results, negative paths, mutation spot-check, perf smoke, a11y check, traceability REQ→test→result | Every REQ has a passing test; mutation spot-check caught; known limits written |
| 8 | **Release** | `release_manager` | `release.md`: SemVer version, changelog, release notes, runbook, rollback, evidence links; git tag + GitHub Release | Human approves; rollback tested; runbook dry-run done |
| 9 | **Learn** | main + `$delivery-evidence` | metrics vs baseline in `impact-log.md`; retro (3 keep / 3 change); new backlog items | Next loop's intake is written |

Then repeat at stage 0 with the next slice. Aim for **1–2 week** loops, not quarters (a first loop that includes intake of a large backlog of sources may run longer).

## Rules that keep it production-grade

1. **No stage skipping.** A "quick fix" still gets a 5-line brief, a test and a release note. Small work means small artifacts, not missing ones.
2. **Reviews happen in separate contexts.** The agent that designed or built something never approves it.
3. **Traceability is generated**, not hand-kept: REQ ids in test names (`test_REQ_014_...`); a script lists REQ → tests → last result.
4. **Synthetic data only** in tests and CI. Real data stays in company storage.
5. **Everything through PRs** in the work GitHub org (`docs/getting-started/github-org-setup.md`): rulesets, CI, Dependabot, CODEOWNERS.
6. **One status file**: `docs/delivery/STATUS.md`, with one row per feature (stage, owner, next gate, blocker). Update it at every gate. This is what you show your manager.
7. **Surprise = stop.** A surprising number, a failing assumption, or a reviewer BLOCKER goes back one stage. It never gets patched forward.

## Kick-off prompt (paste into Codex)

```
$delivery-loop Start feature "<name>". Create docs/delivery/<name>/brief.md from my notes below,
add a row to docs/delivery/STATUS.md, and list what you need from me to pass the stage-0 gate.
Do not design or code yet.
<notes>
```

Copy-ready prompts for each stage: `references/stage-prompts.md`.
