---
name: production-gates
description: Use when starting, building or finishing any feature meant for production (a service, web app or CLI). Records machine-checked evidence per gate (tests, mutation, secrets, supply chain, requirement-to-test tracing, independent review, runbook, threat model), seals it to the commit as a git note that CI re-checks, and a Stop hook refuses "done" until every gate passes or a person waives it. Not for throwaway spikes.
---

# Production gates

Superpowers gives you the process and Ponytail keeps the code small. This skill adds the step neither has:
**evidence that the result can run in production, recorded from what commands returned, never from your summary.**

Run everything with `python3 "<this skill's folder>/scripts/gate.py" <command>` (`python` or `py -3` on Windows)
from inside the project. Working state lives in `.agentjig/` at the repo root, which `init` adds to `.gitignore`.
The finished evidence travels with the commit as a git note (`refs/notes/agentjig`), not as a file in your diff.

## The loop

1. **Start:** `gate.py init "<feature>" --profile service|web-app|cli`. The profile fixes the required gates before
   design. Changing the profile or starting another feature while one is active needs a person.
2. **Requirements:** write `.agentjig/features/<feature>/requirements.md` with ids `REQ-1`, `REQ-2`, … as
   Given/When/Then. Name each REQ id in at least one test (test name or comment).
3. **Design and build** with `superpowers:writing-plans`, `superpowers:test-driven-development` and `ponytail:ponytail`.
   For `service` and `web-app`, also write `runbook.md` (deploy, monitor, rollback) and a threat model. Prefer the
   STPA form, `.agentjig/features/<feature>/threat.json`, which the gate lints end to end:
   ```json
   {"losses":  [{"id": "L-1", "text": "customer charged wrongly"}],
    "hazards": [{"id": "H-1", "text": "non-positive amount accepted", "losses": ["L-1"]}],
    "ucas":    [{"id": "UCA-1", "type": "provided", "action": "pay()", "context": "amount <= 0",
                 "hazards": ["H-1"], "mitigation": {"text": "reject", "req": "REQ-1"}}]}
   ```
   `type` is one of `not_provided`, `provided`, `wrong_timing`, `wrong_duration`. Every hazard needs an unsafe control
   action, and every mitigation's REQ must be in requirements.md and named in a test. A markdown `threat-model.md`
   (assets, threats, mitigations) still passes, but only a word check is possible.
4. **Prove the tests bite:** `gate.py mutants` lists changed, non-trivial lines with a ready `mutate` command each
   (imports, logging and comments are skipped). `gate.py mutate --file F --find OLD --replace NEW` first runs the
   suite unchanged (it must pass), then breaks that one line, runs it again and restores the file. A mutant is
   killed when the suite fails. Every mutant you record must be killed: for a survivor, add a test and run the same
   mutate again. Mutating test files (including `conftest.py`, fixtures and setup files) is refused; a timeout, a
   command that can't run, or a Python mutant that doesn't compile records no verdict.
5. **Independent review:** have the `verifier` agent (separate context, given the diff and requirements but not your
   transcript) write `.agentjig/features/<feature>/review.md` ending in `VERDICT: PASS` or `VERDICT: FAIL`. With
   `"reviewers": 2`, a second reviewer writes `review-2.md`; the worst verdict wins.
6. **Run the gates:** `gate.py run`, fix what fails, repeat. `gate.py status` shows PASS, FAIL, STALE (a file that
   gate read changed after it passed), NOT-CHECKED or WAIVED per gate, and how many doubts are still open.
7. **Finish:** `gate.py done` closes the feature only when every gate passes or is waived. Commit, then `gate.py seal` attaches
   the evidence to that commit. Push it with your branch: `git push origin refs/notes/agentjig`. Put
   `gate.py report` in the PR description. CI runs `gate.py verify <sha> --rerun --profile <p> --cmd tests=<command>`
   (template: `templates/github/.github/workflows/agentjig-verify.yml`). The test command and profile come from the
   workflow, never from the repo (protect `.github/workflows/` with code-owner review so a PR can't rewrite it); CI fails if it can't re-run the tests, and rejects waivers and not-applicable
   gates the workflow doesn't list in `--allow-waived`. A person merges and ships.

If you end a turn after files changed while gates are open, the Stop hook sends you back with the list. After 3
attempts it lets the turn end and says the feature is NOT production-ready. Never hide that.

## Reliability score (CI)

`score.py --base <rev> --cmd tests=<command> --junit <report.xml> --min <threshold>` measures, from the code alone, how well this change's
tests hold up. Hard gates come first, and any failure means BLOCKED:
- a new test fails on the base commit and passes on HEAD (per test, from the JUnit report, which is required);
- every test that passed on base still passes on HEAD, under its old or new name (in a change that touches only
  tests and docs, a test that no longer passes is a review note, since that change ships nothing that can regress);
- no test definition removed alongside a code, config or data change, no edit to a file named in the test
  command, and no test-aware tricks in production code; skips, selection-like config and other edits are listed
  for review;
- no changed Python function whose body can be emptied without a test failing;
- the same result on every run.

Edited existing tests and tests that read files are listed for the reviewer instead of blocking. Then the score:
the one-sided 95% Clopper-Pearson lower bound on killed tool-chosen mutants, divided by mutants with a verdict plus
changed lines it couldn't measure. It is not a probability that the code is correct. Threat model:
`docs/threat-model.md`.

## Gates

| Gate | cli | service / web-app | PASS means | Doubt it removes |
|---|---|---|---|---|
| tests | ✓ | ✓ | the test command exits 0 (every run, if `runs` > 1) | the code doesn't do what its tests say |
| mutation | ✓ | ✓ | at least one mutant recorded and every one killed | the tests wouldn't notice a broken line |
| secrets | ✓ | ✓ | no known secret shapes in any text file git doesn't ignore | a credential is committed |
| supply-chain | ✓ | ✓ | each manifest has a lockfile; `requirements.txt` is pinned | a dependency can change under the build |
| traceability | ✓ | ✓ | every `REQ-<n>` in requirements.md is named in a test | a requirement has no test |
| review | ✓ | ✓ | enough reviews, and none says FAIL | only the author has looked at it |
| docs | | ✓ | README covers setup, usage and configuration | nobody else can run it |
| health | | ✓ | the code exposes a health or readiness endpoint | operators can't tell if it's alive |
| runbook | | ✓ | runbook mentions deploy, monitor and rollback | nobody knows how to roll it back |
| threat-model | | ✓ | STPA `threat.json` lints clean (or markdown names assets, threats, mitigations) | obvious attacks weren't considered |
| lint, typecheck, audit | if configured | if configured | that command exits 0 | the tool finds problems |

`.agentjig/gates.json` is policy. People edit it; the guard blocks agent edits. Changing it re-opens affected evidence.
```json
{"commands": {"tests": "uv run pytest -q", "lint": "ruff check .", "audit": "pip-audit"},
 "runs": 3, "reviewers": 2, "timeout": 900, "junit": {"tests": "reports/junit.xml"},
 "not_applicable": ["health"], "required_extra": []}
```
`kill_exit_codes` lists extra exit codes your runner uses for failing tests (1 and 101 always count; other codes
such as pytest's 2–5 mean the run itself broke, so the mutant gets no verdict). Mutants must be in source files.
These settings apply locally; CI uses only what the workflow passes. With `junit`, the tests gate also reads the report: it must be fresh, show more than 0 tests, and none failing,
whatever the exit code says. `gate.py stats` shows which gates block or get waived most.

## Rules

- Never edit `evidence.json`, `waivers.json`, `gates.json`, `active.json` or `paused`. Only `gate.py` writes evidence.
- `waive` (expires after `--days`, default 30; a waiver more than 90 days out never counts), `pause` and profile changes are the user's decisions.
  Never script around the terminal check. If a gate genuinely doesn't apply, say why and ask the user.
- Report results exactly as `status` prints them. NOT-CHECKED, STALE and FAIL are open doubts.

## Limits (say these out loud)

Gates check that evidence exists and commands succeed. They don't prove the software is correct, and "n of m doubts
eliminated" counts the doubts this profile names, not all possible ones. Pattern gates (secrets, health, runbook
words) can be met by thin work, which is why review exists; an agent can still write its own review file, so a
person reading it is the real check. Files ignored by git aren't evidence inputs; tracked files are, wherever they live (including `build/` or `dist/`). The seal is a hash chain without
a signature: CI's `verify --rerun` re-runs the gates, so a rewritten chain still has to survive the re-run. Hooks are guardrails,
not a security boundary.
