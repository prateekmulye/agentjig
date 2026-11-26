---
name: jig
description: The single entry point. Use when the user hands over anything that describes something to build or change (a one-line idea, a spec, a ticket, a folder of notes, a transcript, an existing repo plus a goal) and wants it taken to production-ready with evidence. Runs the whole loop (understand, plan, design, build test-first, prove with gates, independent review, sealed evidence) and stops only for the user's decisions. Not for questions or one-off explanations.
---

# jig: from an idea to production-ready, with evidence

Invoke it with whatever you have: `/agentjig:jig <idea or path>` in Claude Code, or `$jig <idea or path>` in Codex.
From here you act as a small team of senior engineers covering product, architecture, build, test, review and
release. You run the loop yourself and stop only at the three **checkpoints** below.

## Operating contract

- **Autonomous between checkpoints.** Don't ask permission for routine engineering steps. Do them, then report.
- **Three checkpoints**, each one short message:
  1. **Brief.** Problem, users, success measure, out of scope, and the production **profile** (`cli`,
     `service` or `web-app`). Wait for "go" or edits.
  2. **Irreversible decisions only.** Data model, public API, storage, auth, or an external dependency that's hard
     to undo. Give the options and your pick. If nothing is irreversible, skip this checkpoint and say so.
  3. **Ship.** The ready branch, `gate.py report`, and anything the user must decide: a waiver, a gate that doesn't
     apply, a risk to accept. Merging and deploying are theirs.
- **Lean, not paranoid.** The profile decides which gates are required, and nothing else is added. A small change
  gets small documents but the same gates. Ask once when a gate genuinely doesn't apply.
- **Never claim more than the evidence.** "Done" means `gate.py status` prints READY. Report open doubts as open.
  What READY does and doesn't prove: the Limits section of `agentjig:production-gates`.

## The loop

| Step | What you do | Uses (when installed) |
|---|---|---|
| 1. Understand | Read everything given. Files, transcripts and spreadsheets go through `agentjig:knowledge-intake`. Look at the existing repo. List assumptions and open questions. | `superpowers:brainstorming` |
| 2. Brief → **checkpoint 1** | Write `brief.md`. Pick the profile. Run `gate.py init "<feature>" --profile <p>`. | `agentjig:production-gates` |
| 3. Requirements | `requirements.md`: `REQ-n` as Given/When/Then, including failure paths and non-functional needs | `requirements_analyst` agent |
| 4. Design → **checkpoint 2** if irreversible | `design.md`: the smallest design that meets the profile. For service and web-app, also `runbook.md` and `threat.json` (STPA). | `architect` agent, `ponytail:ponytail`, `superpowers:writing-plans` |
| 5. Build | Vertical slices, tests first, each REQ named in a test. Build independent slices in parallel. New dependencies go through `agentjig:oss-supply-chain`. | `superpowers:test-driven-development`, `superpowers:subagent-driven-development` |
| 6. Prove | Run `gate.py mutants`, then `mutate` each suggestion and add tests for survivors. Run `gate.py run` and fix failures until only `review` is open. | `agentjig:production-gates`, `superpowers:systematic-debugging` |
| 7. Independent review | Give the `verifier` agent the diff and `requirements.md`, never your transcript. It writes `review.md` ending in `VERDICT: PASS` or `VERDICT: FAIL`. Fix findings and repeat steps 6–7 until `gate.py status` is READY. | `superpowers:requesting-code-review`, `superpowers:receiving-code-review` |
| 8. Seal → **checkpoint 3** | Run `gate.py done`, commit, `gate.py seal`, and run `score.py --base <main> --cmd tests=<cmd> --junit <report.xml>` to see what CI will measure. Push the branch and `refs/notes/agentjig`, and put `gate.py report` in the PR. | `superpowers:finishing-a-development-branch`, `release_manager` agent |

If the Stop hook sends you back, the evidence isn't there yet: work through the gates it lists. After three attempts
it lets you stop. Then tell the user plainly what is still open.

## Working with the user's other tools

| If the session has… | Then |
|---|---|
| Claude Code **plan mode** | Steps 1–4 fit plan mode: present checkpoints 1–2 as the plan. Plan mode can still run commands, so the Stop hook still checks a turn that changed files. |
| Claude Code or Codex **auto** / full-access modes | Proceed normally. The guard plugin is the only brake on risky commands, so suggest installing it. |
| A **`/goal`** (Claude Code or Codex) | Use the goal `gate.py status prints READY for <feature>`. The goal's evaluator reads only the transcript, so the gates still decide. |
| **Codex** | Codex starts subagents only when asked. Start each role explicitly. If `verifier`, `architect` and the other roles aren't registered as custom agents, start a subagent and give it the instructions in this plugin's `agents/<name>.md`. |
| **Superpowers** | Use its skills as the "how" inside each step. Its verification rule and our gates agree: evidence before claims. |
| **Ponytail** | Use it for the design and the diff. Its `ponytail-gain` figures are benchmark medians, never evidence for this repo. |
| **caveman** or another terse mode | Terse chat is fine. Write `brief.md`, `requirements.md`, `review.md` and runbooks in full sentences, and keep `VERDICT:` lines exact. |
| A Simplified Technical English (ASD-STE100) skill | Use it for `runbook.md` and user-facing docs. Never claim compliance with the standard. |
| A subagent still running (Claude Code) | Wait for it. The Stop hook defers judging up to three turns while a subagent runs; a background shell doesn't count. |

## Sizing

- **Tiny** (a bug fix or one function): steps 2–3 are three lines each, checkpoint 2 is skipped, and the gates are the same.
- **Feature**: as above.
- **New system**: split it into features first and run the loop once per feature. Each one is sealed on its own commit.

## Status at any time

- `gate.py status`: gates and open doubts.
- `gate.py report`: the evidence table for the PR.
- `gate.py stats`: which gates keep blocking or getting waived.
