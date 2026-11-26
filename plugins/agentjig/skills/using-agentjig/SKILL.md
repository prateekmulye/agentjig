---
name: using-agentjig
description: Loaded at session start. Explains how agentjig combines Superpowers (process) and Ponytail (minimalism) with production gates, which skill to use at each stage of work, and the rules that apply everywhere. Read again whenever unsure which skill comes next.
---

# Using agentjig

agentjig doesn't replace your process skills. It **adds gates and evidence on top of them**:

- **Superpowers** (obra/superpowers) supplies the *process*: brainstorm, plan, TDD, debug, review, finish.
- **Ponytail** (DietrichGebert/ponytail) supplies *restraint*: the smallest correct design, stdlib first, no speculative code.
- **agentjig** supplies *proof*: `agentjig:production-gates` records what commands returned (tests, a mutation check,
  secrets, supply chain, requirement-to-test tracing, runbook, threat model, independent review) in a ledger, and a
  Stop hook refuses "done" while a required gate is open.

If Superpowers or Ponytail isn't installed, follow the same intent with agentjig's own skills. Never stall.

## Which skill when

| Stage (`$delivery-loop`) | Use | agentjig adds |
|---|---|---|
| 0 Intake | `superpowers:brainstorming` | `gate.py init "<feature>" --profile service\|web-app\|cli` fixes the required gates |
| 1 Research & data | `agentjig:knowledge-intake` | cited, pseudonymized knowledge base; facts have a URL + date |
| 2 Requirements | `requirements_analyst` agent | `.agentjig/features/<f>/requirements.md`: REQ ids, Given/When/Then; each REQ named in a test |
| 3 Design | `superpowers:writing-plans` + `ponytail:ponytail` (smallest design) | ADRs, threat model, rollback; `agentjig:local-models` if AI is involved |
| 4 Review | `superpowers:requesting-code-review` → `verifier`, `compliance_reviewer`, `ux_reviewer` agents | separate contexts; findings recorded with severity |
| 5 Redesign | `superpowers:receiving-code-review` | every finding fixed or accepted with a reason; max 2 rounds |
| 6 Build | `superpowers:test-driven-development` + `superpowers:subagent-driven-development` or `executing-plans`; `ponytail:ponytail-review` on the diff | production DoD (`delivery-loop/references/production-readiness.md`); `agentjig:oss-supply-chain` for any dependency |
| 7 Test | `superpowers:systematic-debugging` for failures; `superpowers:verification-before-completion` | `gate.py mutate`, `gate.py run`, `gate.py status` until READY |
| 8 Release | `superpowers:finishing-a-development-branch` | `gate.py done` (all gates PASS); `release_manager`; **a human ships** |
| 9 Learn | `ponytail:ponytail-audit` (what can be deleted) | `agentjig:delivery-evidence`: metric vs baseline with n and period |

## Always

1. **Company data stays in company systems** (`agentjig:enterprise-guardrails`). Synthetic data in tests.
2. **No model verifies its own work.** Review in a separate context; a PASS means "could not break it".
3. **Every external fact gets a source and date**, or is marked `[UNVERIFIED]`.
4. **AI proposes, people decide**, especially for records an auditor reads (`agentjig:regulated-software`).
5. **Say what you didn't check.** Silence reads as approval.

**Start anything with one command:** `/agentjig:jig <idea, spec or path>` (Claude Code) or `$jig <idea, spec or path>`
(Codex). It runs this whole table and stops only at three checkpoints: brief, irreversible design, ship.
Where things stand: `gate.py status`.
Never call work done, production-ready or shipped unless `gate.py status` prints READY; report NOT-CHECKED and STALE as open.
