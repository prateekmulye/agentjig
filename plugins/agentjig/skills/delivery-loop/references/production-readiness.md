# Production Definition of Done

"Production-ready" here means: another engineer could run, operate, debug, and roll it back
without asking you, and an auditor could follow what it does. Tick every line or write
**N/A + why** in the PR.

## Correctness
- [ ] Acceptance criteria for each touched REQ have passing tests (REQ id in the test name)
- [ ] Negative paths tested: bad input, missing data, permission denied, dependency down
- [ ] Mutation spot-check: breaking the key guard makes a test fail
- [ ] Deterministic: same input gives same output (seeded randomness, sorted output, UTC time)

## Robustness
- [ ] Input validated at every trust boundary (files, forms, API bodies, env vars)
- [ ] Errors are handled where they can be acted on; nothing swallowed silently; user-facing messages say what to do
- [ ] Idempotent operations where re-runs can happen (syncs, jobs, retries, webhooks)
- [ ] Timeouts on every external call; bounded retries with backoff
- [ ] Resource limits: file size caps, pagination, no unbounded memory

## Security & privacy
- [ ] No secrets in code, logs or tests (guard + CI scan pass)
- [ ] Least privilege: service account/app permissions, file permissions, ports on 127.0.0.1 unless approved
- [ ] Dependencies approved, pinned, hash-locked; no known high/critical vulnerabilities (`$oss-supply-chain`)
- [ ] Personal data minimized, pseudonymized where possible, retention defined
- [ ] Threat model updated if the data flow changed

## Operability
- [ ] Config via env/config file with `.env.example`; no hard-coded paths or hosts
- [ ] Structured logs (JSON) with a correlation id; no PII
- [ ] Health endpoint or a health file; a failure alert reaches a human (the team's alerting or chat channel)
- [ ] Runbook: start, stop, logs, backup, restore, rollback, common failures
- [ ] Backup and **restore tested** (if it stores data)
- [ ] Rollback path written and tried once

## Maintainability
- [ ] Ports and adapters: domain code has no infrastructure imports
- [ ] Lint/format clean; types checked where the stack supports it (pyright/mypy, `tsc --noEmit`)
- [ ] README: what it is, how to run, how to test, where the docs are
- [ ] ADR for every hard-to-reverse decision

## Users
- [ ] UX review done for any screen (`ux_reviewer`), including empty, loading and error states
- [ ] Accessibility basics (contrast, labels, keyboard) checked
- [ ] Performance budget met (set in requirements.md, e.g. page interactive < 2 s on the target device; batch job finishes inside its window)

## Regulated (only if AGENTS.md says the project is regulated)
- [ ] Audit trail, attributable users, server timestamps (`$regulated-software`)
- [ ] URS / risk assessment / test evidence updated; release approved by the named approver

## Release
- [ ] SemVer version bumped; CHANGELOG entry; release notes in user language
- [ ] Tag + GitHub Release created **by a human**
- [ ] Post-release check done and recorded
