## What and why

<!-- One paragraph. Paste the output of `gate.py report` below (agentjig evidence ledger). -->

- Feature / stage: <feature> · stage 6 (build) · slice <name>
- REQs covered: REQ-___, REQ-___

## Evidence

- [ ] Tests written first; output of the test run pasted below
- [ ] `verifier` subagent verdict: PASS / FAIL / BLOCKED (paste the summary)
- [ ] Mutation spot-check: <guard broken> → caught by <test>

```
<paste test + lint output>
```

## Production DoD (delivery-loop references/production-readiness.md)

- [ ] Validation at trust boundaries · errors handled · timeouts and retries
- [ ] No secrets / real data in code, tests or logs · deps approved and locked
- [ ] Logs, health, runbook updated · config via env · rollback noted
- [ ] UX / a11y checked (if UI) · audit trail (if a record changes)
- [ ] Docs/ADR updated for any decision that's hard to reverse

## Not checked / known limits

<!-- Say what you did not verify and why. Silence reads as approval. -->
