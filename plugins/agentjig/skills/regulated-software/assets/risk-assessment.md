# Risk assessment: <System> v<x.y>

Purpose: decide how much assurance each requirement needs. High risk gets scripted and
automated tests plus review. Low risk gets an exploratory test plus vendor or framework reliance.

| URS | Failure mode | Impact on product quality / patient / data integrity | Likelihood | Risk | Mitigation | Assurance activity |
|---|---|---|---|---|---|---|
| URS-001 | Observation saved without user identity | Record not attributable | L | H | Identity from platform auth; field required server-side | Automated test + negative test |
| URS-002 | History editable or deletable | Undetected record alteration | L | H | Append-only table; no UPDATE/DELETE grant | Automated test attempts UPDATE, expects failure |
| URS-003 | AI category saved as final without review | Wrong categorization drives wrong action | M | H | Separate suggestion entity; UI requires decision | Automated test + usability check |

Risk = f(impact, likelihood). Document the rule you used (e.g. impact H ⇒ risk H).

## Residual risks accepted

| Risk | Why accepted | Accepted by | Date |
|---|---|---|---|
