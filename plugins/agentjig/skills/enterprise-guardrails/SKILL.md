---
name: enterprise-guardrails
description: Use BEFORE adding any dependency, package, model download, external API, connector, data flow, credential, or file that leaves the laptop, and whenever a task touches company data. Enforces locked-down enterprise data policy for an M365-only, no-cloud environment. Not for pure refactors inside existing code.
---

# Enterprise guardrails

The environment: managed Windows laptop, Microsoft 365, SharePoint/Power Platform, local
Docker, Codex as a *development* tool. There is no approved cloud (AWS/Azure) for app
hosting. Treat "approved" as a closed list: anything not on it is **blocked until a human
gets it approved**.

## Hard stops: never do these, and say so if asked

1. Send company data (records, photos, audio, schedules, SAP exports, names) to any external service, including public LLM APIs, pastebins, or personal accounts.
2. Put secrets in code, config committed to git, prompts, logs, test fixtures, or commit messages.
3. Disable TLS verification (`verify=False`, `NODE_TLS_REJECT_UNAUTHORIZED=0`, `sslVerify false`) to get past a proxy. Fix the trust store instead (the kit's `docs/getting-started/windows-setup.md`, section 5).
4. Push work code or work-derived content to a personal repository.
5. Make Codex (or any LLM API) a *runtime* dependency of the app. Codex builds the app; the app runs on approved components only.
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
- Any new SharePoint site, list, flow, connector, or app registration.
- Any premium Power Platform connector (commonly HTTP, custom connectors, Dataverse, SQL; check the connector's "Premium" badge in Microsoft's connector reference). These need Power Apps/Automate Premium licenses.
- Any listening network port beyond localhost.

## Secrets

- Local dev: a `.env` that is git-ignored, loaded at startup. Ship a `.env.example` with placeholder values.
- Long-lived on Windows: the Windows Credential Manager (`keyring` for Python, `node-keytar` alternatives are a dependency decision). Never store secrets in plain files in OneDrive.
- Add `.env`, `*.pfx`, `*.pem`, `secrets.*` to `.gitignore` before the first commit.

## Data classification quick check

Before designing any flow, answer in writing:
1. What data, and who appears in it? (Photos and audio often contain employees.)
2. Where does it rest? It must be company storage: SharePoint/OneDrive or a local encrypted disk.
3. Is it a GxP record? If unsure, yes. Load `$regulated-software`.
4. Retention: whose policy applies? Use the SharePoint site's retention label. Don't invent your own.

## Facts about the outside world

Product limits, licenses, model names and versions change. Never state them from memory:
fetch the vendor doc and write the URL and date next to the claim, or mark it `[UNVERIFIED]`.
