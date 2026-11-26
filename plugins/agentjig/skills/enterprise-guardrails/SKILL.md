---
name: enterprise-guardrails
description: Use BEFORE adding any dependency, package, model download, external API, connector, data flow, credential, or file that leaves the developer machine, and whenever a task touches company data. Enforces a locked-down enterprise data policy where only approved systems and services may be used. Not for pure refactors inside existing code.
---

# Enterprise guardrails

The environment: a managed developer machine, the organization's approved platforms and
services (listed in the project's `AGENTS.md`), and the coding agent as a *development*
tool. Company data stays in company-approved systems. Treat "approved" as a closed list:
anything not on it is **blocked until a human gets it approved**.

## Hard stops: never do these, and say so if asked

1. Send company data (records, customer data, photos, audio, exports, names) to any external service, including public LLM APIs, pastebins, or personal accounts.
2. Put secrets in code, config committed to git, prompts, logs, test fixtures, or commit messages.
3. Disable TLS verification (`verify=False`, `NODE_TLS_REJECT_UNAUTHORIZED=0`, `sslVerify false`) to get past a proxy. Fix the trust store instead (the kit's `docs/getting-started/windows-setup.md`, section 5).
4. Push work code or work-derived content to a personal repository.
5. Make the coding agent (or any LLM API) a *runtime* dependency of the app unless that service is approved for runtime use. The agent builds the app; the app runs on approved components only.
6. Use real production data in tests. Generate synthetic fixtures.

## Approval gate: stop and flag before

Write a short **APPROVAL NEEDED** block in your answer, then continue only with the fallback:

```
APPROVAL NEEDED: <thing>
Why: <one line>
License: <SPDX id, verified from source>
Data it touches: <none / which>
Fallback used meanwhile: <...>
```

This applies to:
- Any new package not already in the lockfile. Prefer the stdlib, then what's already installed.
- Any model weights download. Check the license: AGPL and "research-only" licenses are usually unusable for internal production.
- Any new external service, SaaS tool, connector, integration, or app registration.
- Any new paid tier, license, or feature that may need one (check the vendor's current pricing page; never assume).
- Any listening network port beyond localhost.

## Secrets

- Local dev: a `.env` that is git-ignored, loaded at startup. Ship a `.env.example` with placeholder values.
- Long-lived: the approved secret store (a vault service, or the OS credential store such as Windows Credential Manager or macOS Keychain via `keyring` for Python). Never store secrets in plain files in synced folders.
- Add `.env`, `*.pfx`, `*.pem`, `secrets.*` to `.gitignore` before the first commit.

## Data classification quick check

Before designing any flow, answer in writing:
1. What data, and who appears in it? (Photos and audio often contain employees.)
2. Where does it rest? It must be company-approved storage: an approved system of record, database, or a local encrypted disk.
3. Is the project regulated (see `AGENTS.md`), and is this a regulated record? If the project is regulated and you are unsure, yes. Load `$regulated-software`.
4. Retention: whose policy applies? Use the organization's retention policy for that storage. Don't invent your own.

## Facts about the outside world

Product limits, licenses, model names and versions change. Never state them from memory:
fetch the vendor doc and write the URL and date next to the claim, or mark it `[UNVERIFIED]`.
