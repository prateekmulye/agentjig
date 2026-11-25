# Gemba Walk & Actions platform: design

## Where it is today

A Power Apps canvas app guides a walk through predefined questions, takes answers and
photos, stores photos in a SharePoint library and responses in a SharePoint list. It's
"barely working". The data it has already collected is **the asset**: it's the labelled
training and evaluation set for everything AI.

## What "far more impressive" means (the north star)

> A walker captures an observation in under 10 seconds (photo + voice). Within about half an hour (sync both ways plus a batch cycle; faster once an always-on host or Graph access exists)
> the system suggests a category, severity, and owner; the area owner confirms with one
> tap; the action is tracked to closure with reminders; and every Monday leadership gets
> a trend report. Every step is attributable and audit-ready.

## Capabilities by release

| Release | Capability | Tech | Needs approval? |
|---|---|---|---|
| **R1: Solid core** (Dec) | Rebuilt capture app: guided *and* free-flow walks; photo + voice note + text; offline queue; areas/routes from a list; actions with owner/due/status; Teams reminders | Power Apps canvas + SharePoint + Power Automate (standard) | No |
| **R1** | Data model fixed: proper IDs, indexed columns, versioning, audit list | SharePoint | Site owner only |
| **R1** | Weekly report: counts, trends, overdue actions, top categories by area | Local worker → HTML/PDF into a library + Teams post | Container runtime (or plain Python) |
| **R2: AI assist** (Jan) | Voice-note transcription; category/severity suggestion from photo + text; duplicate detection ("same issue as last week") | Local worker, open-weight models, P2 bridge | Model downloads (#4), maybe GPU (#5) |
| **R2** | Human confirmation UX: suggestion chips with confidence; accept/edit/reject | Power Apps | No |
| **R3: Platform** (Q1) | Templates per walk type (5S, safety, quality, leader standard work); multi-site; CAPA link-out; KPI dashboard | React UI for desk users; Power BI if licensed | Hosting decision |

## Data model (SharePoint lists; all with an `ExternalId` ULID, indexed + unique)

| List | Key columns |
|---|---|
| `Areas` | Name, Site, Owner (Person), Active |
| `WalkTemplates` | Name, Type (5S/Safety/Quality/LSW), Version, Active |
| `TemplateQuestions` | TemplateId, Order, Text, AnswerType, Required |
| `Walks` | TemplateId, TemplateVersion, Area(s), Walker (Person), StartedAtUtc, SubmittedAtUtc, Mode (guided/free) |
| `Observations` | WalkId, AreaId, QuestionId (nullable for free-flow), Text, Transcript, Category, Severity, Status, CreatedBy |
| `Actions` | ObservationId, Title, Owner (Person), DueDate, Status, ClosedAtUtc, ClosedBy, ClosureNote, CapaRef |
| `AiFindings` | ObservationId, Kind (category/severity/duplicate/transcript), Value, Confidence, ModelId, ModelVersion, PromptVersion, Decision (pending/accepted/edited/rejected), DecidedBy, DecidedAtUtc |
| `AuditEvents` | Entity, EntityId, Action, Actor, AtUtc, BeforeJson, AfterJson, Reason |
| Library `Evidence` | Photo/audio files + metadata: ObservationId, Sha256, CapturedAtUtc, CapturedBy, Kind (original/derived) |

Indexes: `ExternalId`, `WalkId`, `ObservationId`, `Status`, `AreaId`, `DueDate` on the
lists that are filtered by them. Do this *before* data grows past the view threshold.

## AI pipeline (R2)

```
Evidence library (new original) ──sync──> worker polls
   1. hash check, skip if processed (idempotent)
   2. privacy: face-blur → derived image (if policy requires)
   3. transcribe voice note → transcript
   4. classify: photo + text + question context → {category, severity} + confidence
   5. duplicate search: embeddings vs. open observations in the same area (cosine > θ)
   6. gate: suppress classes below the agreed precision threshold
   7. write AiFindings envelopes to Outbox → flow → list
Area owner sees chips in the app → accept/edit/reject → Decision recorded
```

Evaluation before R2 goes live (see `$vision-ai-local`): export all historical observations
with the categories humans assigned; split by date; baseline = keyword rules on
text+question; ship only the classes that beat the baseline at the agreed precision.
**Showing that the model withholds when unsure is a feature**, especially to Quality.

## Compliance position

- Ask Quality (IT pack #9) whether Gemba records feed CAPA or other QMS processes. If yes, this is GxP-relevant: follow `$regulated-software` and produce the URS + risk assessment (templates in that skill).
- Even if non-GxP: attributable users, an append-only audit list, server timestamps (Power Automate `utcNow()`, never device time), and versioning on.
- People in photos: follow HR's answer (pack #10). Default: blur faces in derived images, restrict originals.

## Why not a PWA first?

Camera access in browsers requires HTTPS; serving that from a laptop to floor tablets needs
an IT-issued certificate, a firewall rule, and an always-on host. Power Apps gives camera,
microphone, identity, offline and device management **today**. Keep the domain logic in
the worker and the lists so the capture UI can be swapped later (React PWA or a Power Apps
code app) without touching the data or the AI.

## Definition of done for R1

- [ ] Existing app exported via `pac` into git; new app is in git too
- [ ] Walk → observation → action works offline and syncs on reconnect (tested in airplane mode)
- [ ] Every record has a Person column and UTC timestamps set by the server
- [ ] Audit list populated by the flow on every change to Observations and Actions
- [ ] Teams reminder for due/overdue actions
- [ ] Weekly report generated from list data, with numbers that match a manual count on one week
- [ ] `ux_reviewer` and `compliance_reviewer` findings resolved or accepted in writing
