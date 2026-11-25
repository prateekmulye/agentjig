# Workforce data: who can work, when, on what

A schedule that ignores people is fiction. Machines are only half the capacity; the other
half is **qualified people on shift**. This reference defines the data the engine needs, the
sources it can come from, and the privacy line.

## The minimum the engine needs (and nothing more)

| Field | Example | Why |
|---|---|---|
| `worker_key` | `W-0137`, a pseudonymous ID, not a name or employee number | Join across sources without exposing identity |
| `skills` | `{FILL-500ML, PACK-L2, LINE-CLEARANCE}` with an expiry date for certifications | Only qualified people staff a line |
| `availability` | per date and shift: available / PTO / training / unavailable | Capacity per shift |
| `shift_pattern` | `A-days`, `B-nights`, rotation id | Default availability |
| `max_hours` | weekly cap, overtime allowed y/n | Labor rules (hard constraints, from HR) |
| `site_calendar` | plant holidays, shutdowns, short days | Plant-wide capacity |

**Never ingest:** pay, performance ratings, health reasons for absence, home address,
or personal contact data. Absence *type* collapses to `unavailable`.

## Planning level (decide with the scheduler and HR)

1. **Skill-capacity planning (default):** the engine plans "Line 2 night shift needs 3 × FILL-500ML + 1 × LINE-CLEARANCE" and checks enough qualified people are available. **Supervisors still assign named people.** Lowest privacy risk, highest acceptance.
2. **Named crew suggestions (later, only if asked):** proposes who, with fairness constraints: balanced overtime, rest time between shifts, rotation of undesirable shifts, honoring preferences. Needs HR / works-council review. A supervisor always approves.

Never optimize or score *individual* productivity. It's out of scope, by design.

## Sources: adapters behind one port (`WorkforceSource`)

| Adapter | How | Needs | Use when |
|---|---|---|---|
| `ManualWorkbookSource` | A template workbook (`Workforce` + `Skills` + `Calendar` sheets) the supervisor or scheduler maintains, dropped in a synced folder | Nothing | **Start here.** Week 1 |
| `ReportExportSource` | A scheduled custom report from the HR or time system (e.g. Workday, or a time-and-attendance system) delivered as CSV/XLSX to a SharePoint library | HR/IT to build the report and delivery | Once the manual flow proves value |
| `ApiSource` | Direct API (e.g. Workday REST/RaaS, a time-system API) via an integration account | Formal IT integration project, security review | Only with results in hand, and only if export is too slow |

All adapters output the same validated tables. Contract tests run each adapter against the
same fixtures, so switching manual → export → API changes no engine code. The pseudonymization
mapping (`worker_key` ↔ employee) lives only in the source system or a restricted local
file, never in the engine's database or logs.

Integration specifics (Workday report types, time-system export formats, available fields)
vary by tenant and change. **Verify with your HR/IT systems owners. Don't design from memory.**

## Validation the input builder must do (and show as warnings)

- Certification expires inside the horizon → warn ("W-0137 FILL-500ML expires Dec 12")
- Shift with zero qualified people for a scheduled line → **staffing gap** (hard warning)
- Same worker double-booked across lines in one shift (in named mode)
- Calendar holidays vs SAP orders due on a holiday
- Data staleness: workforce file older than N days → warn before planning

## How it enters the CP-SAT model

- Per (shift, skill): capacity = count of available qualified workers.
- Each operation interval demands `crew[skill]` → `AddCumulative` per skill over shift-segmented time (capacity changes between shifts → model it with fixed "unavailable" dummy intervals that consume capacity).
- Labor rules (max hours, rest time) are **hard** constraints, and HR confirms them. Preferences are soft.
- Staffing gaps the solver can't close come back as an explanation ("Line 2 Tue night: needs 3 FILL-500ML, 2 available"), *not* silently dropped orders.

## Stays human

Who actually works where, overtime requests, swaps, and anything involving a conversation
with a person. The tool surfaces gaps early. People solve them.
