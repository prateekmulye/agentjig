---
name: regulated-software
description: Use when building or changing anything that creates, edits, signs, or reports records that FDA, EU GMP, ISO, or other regulators or auditors may inspect, such as Gemba observations feeding CAPA, quality actions, batch or production schedules, or electronic signatures. Covers GxP classification, 21 CFR Part 11, ALCOA+, audit trails, risk-based validation (CSA), and AI-in-the-loop controls.
---

# Regulated software (GxP-aware engineering)

Not legal or quality advice. **Quality/Regulatory owns the decisions.** This skill makes
the software ready for their decisions, and cheap to validate.

## Step 1: classify (write it in the project's AGENTS.md)

First, ask Quality **which regulatory frame applies to this site and product line**. Don't
assume. Sites differ, even inside one company. Common frames (confirm the current text before quoting any):

| Product made at the site | Typical frame |
|---|---|
| Medical / in-vitro diagnostic devices | FDA QMSR (21 CFR 820) / ISO 13485 |
| Drugs / APIs | FDA cGMP 21 CFR 210/211, ICH Q7/Q9/Q10 |
| Food / food-contact | 21 CFR 117 and others |
| Any of the above, EU sites | EU GMP incl. EudraLex Annex 11 (computerised systems) |
| Not product-regulated | Company QMS (often ISO 9001) |

Record the answer in the project's `AGENTS.md`. Then ask: *Does this system create or modify
records required by that frame (a "predicate rule"), or records used to make quality decisions?*

- **Yes → GxP.** Part 11 controls apply to those records. Validation is proportionate to risk.
- **No → non-GxP**, but still build the controls below. They're cheap now and expensive later.
- **Unknown → treat as GxP.**

Context for device sites (verify the current text before quoting it): FDA's QMSR (revised 21 CFR 820)
incorporates ISO 13485:2016 by reference and took effect **2026-02-02** (FDA QMSR page).
FDA's Computer Software Assurance guidance promotes risk-based, critical-thinking assurance
over exhaustive scripted testing. Confirm its current status and scope on fda.gov.

## Step 2: build these controls in from day one

| Control | Implementation |
|---|---|
| **Attributable** | Every write records the authenticated user (Entra identity from Power Apps/SharePoint, or the OS user for local tools). No shared accounts. |
| **Audit trail** | Append-only `audit_event(id, at_utc, actor, action, entity, entity_id, before_json, after_json, reason)`. Never UPDATE/DELETE it. In SharePoint, use list versioning plus an audit list written by the flow. |
| **No silent edits** | Changes to a submitted record need a reason; the original stays visible. Soft-delete only. |
| **Contemporaneous** | Timestamps in UTC from the server or flow, not the client device clock. Show local time in the UI. |
| **Original / accurate** | Store raw photos/audio unmodified with SHA-256; derived files (thumbnails, blurred copies) are separate and linked. |
| **Enduring / available** | Records live in SharePoint (retention label) or a backed-up DB. Restore is tested. |
| **E-signature** (only if required) | Signature = user + meaning ("Reviewed", "Approved") + timestamp, bound to the record hash; re-authentication at signing. Prefer an existing approved e-sign system over building one. |
| **Access control** | Roles (`walker`, `area_owner`, `quality_reviewer`, `admin`) enforced server-side or by SharePoint permissions, not just hidden buttons. |

## Step 3: AI in the loop (non-negotiable pattern)

- AI output is a **suggestion entity** (`ai_finding`), separate from the human record.
- Store `model_id`, `model_version`, `weights_sha256`, `prompt_version`, `confidence`, and `input_sha256`.
- A named human **accepts, edits, or rejects** each one. The record shows the human's decision; the suggestion is kept for audit and for measuring model quality.
- A model change is a **change control** event: re-run the frozen evaluation set, record the results, then deploy.
- Never let AI close an action, assign blame, or make a release decision.

## Step 4: validation artifacts (lightweight, risk-based)

Templates are in this skill's `assets/` folder:
1. `urs.md`: intended use plus numbered requirements (URS-001...).
2. `risk-assessment.md`: per requirement, the failure mode, impact on product quality / patient / data integrity, and an H/M/L rating that drives the test rigor.
3. Tests named by requirement (`test_URS_014_audit_trail_append_only`). Automated tests are your evidence; keep CI or test-run logs.
4. Traceability: generated, not hand-maintained. A script maps URS ids → test names → last result.
5. Release note per version: what changed, risk impact, test evidence link, approver.

## Red flags to raise immediately

- A requirement says "delete" for a submitted record.
- Shared logins on the shop-floor tablet.
- A client-side clock used for record timestamps.
- An AI output written directly into a quality record field.
- Edits possible after approval with no new approval.
