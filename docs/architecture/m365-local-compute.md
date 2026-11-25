# Reference architecture: "M365 + local compute", cloud-ready

## The constraint, stated plainly

- **Approved:** M365 (SharePoint, OneDrive, Teams, Excel), Power Apps / Power Automate (standard connectors for sure; premium to be confirmed), Copilot 365 for people, Codex for building, and a Windows machine that can run containers (pending approval).
- **Not approved (yet):** any cloud hosting (Azure/AWS), external APIs, inbound network exposure.
- **Likely later:** Azure. The design must make that move an adapter swap.

## Four tiers

```
┌────────────────────── CAPTURE / UI ──────────────────────┐
│ Power Apps (mobile, floor)   Excel (scheduler)   React UI│  ← people touch these
└───────────────┬───────────────────┬──────────────────────┘
                │ SharePoint conn.  │ files
┌───────────────▼───────────────────▼──────────────────────┐
│ SYSTEM OF RECORD: SharePoint lists + libraries            │  ← retention, versioning,
│ (versioning on, retention + sensitivity labels)           │    permissions, backup by M365
└───────────────┬───────────────────────────────────────────┘
                │ Power Automate ⇄ synced Outbox/Inbox libraries (P2 bridge)
┌───────────────▼───────────────────────────────────────────┐
│ LOCAL COMPUTE NODE (laptop now → plant PC/VM → Azure)      │
│  worker: AI inference, optimization, report generation    │
│  api + web: rich UI (localhost / later LAN with IT cert)  │
│  Postgres: working store and cache, nightly dump to SP    │
└───────────────┬───────────────────────────────────────────┘
                │ notify files → flow → Teams
┌───────────────▼───────────────────────────────────────────┐
│ PEOPLE LOOP: Teams alerts, approvals, Copilot-drafted     │
│ narrative on top of the computed numbers (human-edited)   │
└───────────────────────────────────────────────────────────┘
```

## Decisions (each becomes an ADR in the project repo)

| ADR | Decision | Why | Revisit when |
|---|---|---|---|
| 001 | **SharePoint is the system of record**; local Postgres is a working store | M365 already provides retention, permissions, backup, and audit (versioning). The laptop is not a record-keeper | Azure SQL/Dataverse approved |
| 002 | **Local ⇄ SharePoint via the OneDrive-sync bridge** + Power Automate, behind `RecordStore`/`FileStore` ports | Needs zero new approvals; idempotent file envelopes make it reliable enough at minutes-scale latency | Entra app registration (`Sites.Selected`) granted → Graph adapter |
| 003 | **Capture UI in Power Apps** for phase 1; React for desk users on localhost | Phones and tablets get the camera and a managed identity without hosting or certs | HTTPS hosting on a plant server, or Power Apps code apps approved |
| 004 | **Compute is batch, not real-time** (every 5–15 min, or on demand) | A laptop sleeps; batch tolerates it and is honest about limits | Always-on host available |
| 005 | **AI = suggestion entities + human decision**; models local, weights pinned | Data never leaves; auditability; regulated context | Never relax the human decision for GxP records |
| 006 | **Codex and Copilot are tools for people, never runtime dependencies** | Credits are a dev budget; runtime must not depend on an external LLM | An approved enterprise LLM endpoint exists *and* an ADR justifies it |

## How "move to Azure" works later (the leadership slide)

| Today | Azure equivalent | Change needed |
|---|---|---|
| Sync-folder adapters | Graph adapter with managed identity | New adapter class + config |
| Local Postgres (Docker) | Azure Database for PostgreSQL | Connection string |
| Worker on laptop (Task Scheduler) | Container Apps job / Functions | Same container image |
| React on localhost | Static Web Apps / App Service with Entra auth | Build output + auth config |
| Local models | Same models in a container on GPU VM, or an approved Azure AI endpoint | `ModelRunner` adapter |

Because `domain/` never imports infrastructure, none of the business logic changes.

## Where Copilot 365 fits (use the tools you're paid for)

- Copilot in Excel: help the scheduler explore the proposed schedule workbook ("why are there 3 changeovers on Line 2 Tuesday?"). The `Why` sheet makes this work well.
- Copilot in Word/Outlook: draft the weekly Gemba summary from the computed report. A human edits and sends.
- Copilot in Teams: meeting recap for the rules-catalog interviews (with consent).
- Copilot never writes to records. People do.
