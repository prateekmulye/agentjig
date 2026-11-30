# Stage prompts (copy into Codex, fill the <...>)

Reasoning effort: **medium** for stages 0, 2, 6 and 8; **high** for 3, 4, 5 and 7. Name the files Codex
should read instead of saying "look at the repo".

## 0 · Intake
```
$delivery-loop Stage 0 for "<feature>". From the notes below write .agentjig/features/<feature>/brief.md
(problem in the user's words, users, value, success metric with how we'll measure the baseline,
constraints, out of scope). Ask me up to 5 questions that block the gate. No design, no code.
<notes>
```

## 1 · Research & data
```
$knowledge-intake Run intake on knowledge/sources into knowledge/extract, then distill only the
sources relevant to "<feature>" into knowledge/notes with citations. Write
.agentjig/features/<feature>/research.md: what we know (cited), external facts (URL + date, or
[UNVERIFIED]), and open questions with a proposed owner each.
```

## 2 · Requirements
```
Spawn requirements_analyst. Inputs: .agentjig/features/<feature>/brief.md, research.md, knowledge/rules.md.
Output: .agentjig/features/<feature>/requirements.md with REQ ids, user stories, Given/When/Then
acceptance criteria, and NFRs. Every REQ cites its source. Flag any REQ with no source as
"assumption: needs confirmation".
```

## 3 · Design
```
Spawn architect. Inputs: requirements.md and AGENTS.md constraints. Output:
.agentjig/features/<feature>/design.md (Mermaid context diagram, data model, ports/adapters,
threat model STRIDE-lite, test strategy, rollout + rollback) and ADRs for irreversible choices.
Include a REQ→design-element table. Apply ponytail: the smallest design that meets the production DoD.
```

## 4 · Review (run in parallel, each in its own context)
```
Spawn verifier, compliance_reviewer and ux_reviewer (plus any project-specific reviewers) on .agentjig/features/<feature>/design.md and
requirements.md. Each writes its findings to .agentjig/features/<feature>/review.md under its own
heading, with severity BLOCKER/MAJOR/MINOR. Do not fix anything.
```

## 5 · Redesign
```
Spawn architect. Address every finding in review.md: fix it, or accept it with a written reason.
Update design.md and the ADRs. Then list what changed. If any BLOCKER remains after this pass, stop and tell me.
```

## 6 · Build (one slice per PR)
```
Build slice "<slice>" of <feature> on branch feat/<feature>-<slice>. Write the failing tests for
REQ-<ids> first and show them failing, then implement the minimum to pass them, following
references/production-readiness.md. Run lint + tests and paste the output. Then spawn verifier
on `git diff main...HEAD` against the acceptance criteria. Open the PR using the template.
```

## 7 · Test
```
Spawn test_engineer for <feature>. Produce .agentjig/features/<feature>/test-report.md: results by
level (unit/integration/contract/e2e), negative paths, a mutation spot-check on the 3 key guards,
a performance smoke against the budget, an a11y check, and the REQ→test→result table.
List the gaps honestly.
```

## 8 · Release
```
Spawn release_manager for <feature> v<x.y.z>. Prepare release.md, the CHANGELOG entry, release
notes in user language, the runbook diff and the rollback steps, plus the evidence links. Do NOT tag,
publish, or deploy. Give me the exact commands to run myself.
```

## 9 · Learn
```
$delivery-evidence Compare <metric> after release to the baseline in brief.md (state n and period).
Append to impact-log.md, write a 3-keep / 3-change retro in .agentjig/features/<feature>/retro.md, and
draft the next loop's brief.
```

## "Where are we?"
```
$delivery-loop Read .agentjig/STATUS.md and each feature's latest artifact. Give me: stage,
next gate, blockers, and what I should do today. Max 10 lines.
```
