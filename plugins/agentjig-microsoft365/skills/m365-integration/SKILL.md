---
name: m365-integration
description: Use when an app must read or write SharePoint lists or libraries, OneDrive, Excel files on SharePoint, Power Apps, Power Automate, Teams notifications, or Microsoft Graph, especially without admin-consented app registrations or premium licenses. Covers the integration patterns, their limits, and how to choose between them.
---

# Microsoft 365 integration

## Pick the pattern by what IT has granted (cheapest-to-get first)

| # | Pattern | Needs | Latency | Use for |
|---|---|---|---|---|
| P1 | **Power Apps / Power Automate + SharePoint connector** | Standard license (included with M365) | Seconds | Capture UI, approvals, notifications |
| P2 | **OneDrive-sync bridge**: local service ⇄ synced SharePoint library ⇄ Power Automate | Nothing extra | ~1–5 min | Local compute (AI, optimization) exchanging data with SharePoint |
| P3 | **Office Scripts (TypeScript) in Excel on SharePoint**, run by Power Automate | Standard (verify in your tenant) | Seconds–minutes | Reshaping Excel workbooks without VBA |
| P4 | **Microsoft Graph from a local service** with an Entra app registration scoped `Sites.Selected` | Admin consent | Seconds | Direct, transactional read/write |
| P5 | **Power Apps code app** (React/TS hosted by Power Platform) | Premium + environment enablement; check current status | Seconds | Rich custom UI with connector access, without hosting a web server |

Default to **P1 + P2** until IT grants P4/P5. Design behind an interface (`RecordStore`,
`FileStore`) so upgrading P2 → P4 is an adapter swap, not a rewrite. See
`references/patterns.md`.

## P2: the OneDrive-sync bridge (no admin needed)

```
local worker ──writes──> <synced Outbox library folder>\<id>.json
                         (find the real local path in OneDrive settings → Account → the synced library)
                                           │ OneDrive sync
                                           ▼
          Power Automate: "When a file is created (properties only)" in Outbox
              → Parse JSON → Create/Update item in SharePoint list → Move file to /Processed
Inbound is the mirror image: a flow exports changed list items as JSON into an Inbox library
(file name starts with the change time, see references); the local worker polls the synced Inbox folder.
```

Rules that make it reliable:
1. **Atomic writes**: write `<id>.json.tmp`, then rename. Flows must ignore `*.tmp`.
2. **Idempotent IDs**: the file name is the business key (a ULID or UUID). Re-processing the same file must upsert, never duplicate.
3. **Envelope**: `{"schema":"observation.v1","id":...,"sha256":...,"payload":{...}}`. Flows reject unknown schema versions.
4. **Dead letter**: failures move to `/Failed` with an error file. Nothing is silently dropped.
5. **Not a database.** Sync can lag or conflict. Never use it for real-time locks or counters.

## SharePoint list design rules

- Index every column you filter or sort on *before* the list grows. The list view threshold is 5,000 items (verify the current limit). Unindexed filters break past it.
- Prefer **one list per entity** with a text `ExternalId` column (indexed, enforce unique) over lookup chains. Lookups are capped per view.
- Photos and files go in a **library**, with metadata columns (`ObservationId`, `CapturedBy`, `CapturedAt`, `Sha256`) linking back to the list.
- Enable **versioning** on lists and libraries. It is your cheapest audit trail.
- Never store a person as free text. Use a Person column (attributable).
- Use column validation for invariants (e.g. `DueDate >= Created`).

## Power Apps rules (canvas)

- Delegation: filters on SharePoint must be delegable or you silently get the first 500–2,000 rows. Check every blue delegation warning; never ignore one.
- Offline: `SaveData`/`LoadData` for queued submissions on flaky plant Wi-Fi; submit when `Connection.Connected`.
- Source control: `pac canvas unpack` / solution export into git. Diff-review every change.
- Keep business rules in Power Automate or the list (validation), not scattered across `OnSelect` formulas.

## Teams notifications

"Post message in a chat or channel" (Teams connector, standard) from Power Automate is the
approved way to push alerts. The local worker triggers it via P2 (drop a notify file).

## References

- `references/patterns.md`: adapter interfaces, flow recipes, conflict handling.
