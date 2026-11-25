# CP-SAT skeleton (starting point, not the product)

`ortools` is Apache-2.0 (PyPI metadata + GitHub, checked 2026-11-24). Get it approved
and pin the version. This skeleton was run on ortools 9.15.

Design choices that matter:
- The `horizon` is where work *may start*. Ends can run past it, so an overloaded week or an
  already-late order produces a **late schedule, not INFEASIBLE**. The engine must always
  return something the scheduler can act on.
- Bad input (unknown predecessor, a lock on an ineligible resource) **raises**. It must never be silently dropped.

```python
from dataclasses import dataclass
from ortools.sat.python import cp_model

@dataclass(frozen=True)
class Op:
    id: str
    job: str
    duration: dict[str, int]   # resource -> minutes (eligible resources only)
    due: int                   # minutes from horizon start; may be negative (already late)
    priority: int = 1
    after: str | None = None   # predecessor op id
    lag: int = 0

def solve(ops: list[Op], horizon: int, blocked: dict[str, list[tuple[int, int]]],
          locks: dict[str, tuple[str, int]] | None = None, seconds: float = 30.0):
    locks = locks or {}
    ids = {o.id for o in ops}
    for op in ops:                                               # validate, never drop silently
        if op.after is not None and op.after not in ids:
            raise ValueError(f"{op.id}: unknown predecessor {op.after!r}")
        if op.id in locks and locks[op.id][0] not in op.duration:
            raise ValueError(f"{op.id}: locked to ineligible resource {locks[op.id][0]!r}")
    # latest possible end: every op serialized after the horizon and all blocked windows
    max_end = horizon + sum(max(o.duration.values()) + o.lag for o in ops) \
        + sum(b - a for w in blocked.values() for a, b in w)
    max_late = max_end - min(0, min(o.due for o in ops))

    m = cp_model.CpModel()
    start, end, pres, by_res = {}, {}, {}, {}
    for op in ops:
        start[op.id] = m.NewIntVar(0, max_end, f"s_{op.id}")
        end[op.id] = m.NewIntVar(0, max_end, f"e_{op.id}")
        lits = []
        for r, d in op.duration.items():
            p = m.NewBoolVar(f"p_{op.id}_{r}")
            iv = m.NewOptionalIntervalVar(start[op.id], d, end[op.id], p, f"i_{op.id}_{r}")
            by_res.setdefault(r, []).append(iv)
            pres[op.id, r] = p
            lits.append(p)
        m.AddExactlyOne(lits)                                    # R-001 one resource
        if op.id in locks:                                       # scheduler pinned it
            r, s = locks[op.id]
            m.Add(pres[op.id, r] == 1)
            m.Add(start[op.id] == s)
    for r, windows in blocked.items():                           # R-002 downtime/shifts
        for a, b in windows:
            by_res.setdefault(r, []).append(m.NewFixedSizeIntervalVar(a, b - a, f"blk_{r}_{a}"))
    for ivs in by_res.values():
        m.AddNoOverlap(ivs)                                      # R-003 one op at a time
    for op in ops:
        if op.after is not None:
            m.Add(start[op.id] >= end[op.after] + op.lag)        # R-004 precedence + lag
    late = []
    for op in ops:
        t = m.NewIntVar(0, max_late, f"late_{op.id}")
        m.AddMaxEquality(t, [0, end[op.id] - op.due])
        late.append(op.priority * t)
    m.Minimize(sum(late))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return solver.StatusName(status), []
    rows = [(op.id, r, solver.Value(start[op.id]), solver.Value(end[op.id]))
            for op in ops for r in op.duration if solver.Value(pres[op.id, r])]
    return solver.StatusName(status), sorted(rows, key=lambda x: (x[1], x[2]))

if __name__ == "__main__":
    ops = [Op("A1", "A", {"L1": 60, "L2": 90}, due=120),
           Op("A2", "A", {"PK": 30}, due=40, after="A1", lag=10),   # due early: lag binds
           Op("B1", "B", {"L1": 45}, due=60, priority=3)]
    status, rows = solve(ops, horizon=480, blocked={"L1": [(0, 30)]}, locks={"B1": ("L1", 200)})  # non-optimal on purpose
    assert status in ("OPTIMAL", "FEASIBLE"), status
    s = {r[0]: r for r in rows}
    assert s["A2"][2] == s["A1"][3] + 10, f"lag must bind exactly: {s}"
    assert s["B1"][1:3] == ("L1", 200), f"lock not respected: {s['B1']}"
    assert all(not (r[1] == "L1" and r[2] < 30) for r in rows), "ran during downtime"

    # overload / already-late orders must yield a late schedule, not INFEASIBLE
    status, rows = solve([Op("X", "X", {"L1": 300}, due=-30), Op("Y", "Y", {"L1": 300}, due=100)],
                         horizon=480, blocked={})
    assert status in ("OPTIMAL", "FEASIBLE") and len(rows) == 2, status

    for bad in ([Op("Z", "Z", {"L1": 10}, due=0, after="typo")],):
        try:
            solve(bad, 480, {})
            raise AssertionError("unknown predecessor must raise")
        except ValueError:
            pass
    try:
        solve([Op("Q", "Q", {"L1": 10}, due=0)], 480, {}, locks={"Q": ("L2", 0)})
        raise AssertionError("ineligible lock must raise")
    except ValueError:
        pass
    print("all skeleton checks passed")
```

Next steps, in order: changeovers (`AddCircuit` per resource), crews (`AddCumulative`:
capacity is fixed, so model per-shift headcount changes as fixed dummy intervals that
consume the difference), a lexicographic objective (solve stage k, fix its value with a
constraint, then solve stage k+1, and record the status of **each** stage), rule-tagged
assumptions for infeasibility explanations, and the independent validator.
