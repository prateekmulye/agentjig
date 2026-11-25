# User Requirements Specification: <System> v<x.y>

| Field | Value |
|---|---|
| System owner | <name/role> |
| Quality contact | <name/role> |
| GxP classification | <GxP / non-GxP>, decided by <who> on <date> |
| Intended use | <one paragraph: who uses it, for what decision, what it does NOT do> |

## Requirements

Rules: each requirement is testable, has one idea, and states *what*, not *how*.
Priority: M = must, S = should, C = could.

| ID | Requirement | Priority | Risk (from risk-assessment) | Verified by |
|---|---|---|---|---|
| URS-001 | The system shall record the identity of the user who submits each observation. | M | H | test_URS_001_* |
| URS-002 | The system shall keep an append-only history of every change to a submitted record, including who, when, what changed, and why. | M | H | test_URS_002_* |
| URS-003 | The system shall display AI-generated categories as suggestions that a named user must accept, edit, or reject. | M | H | test_URS_003_* |
| URS-0xx | ... | | | |

## Out of scope

- <explicit non-goals, e.g. "does not replace the CAPA system; links to it">

## Approval

| Role | Name | Date | Decision |
|---|---|---|---|
