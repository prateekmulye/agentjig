---
name: shopfloor-ux
description: Use when designing or building any screen used on the manufacturing floor or by operations staff, such as tablet/phone capture apps, Power Apps canvas screens, React dashboards, Gantt/schedule views, and reports for managers. Covers glove- and noise-proof interaction, offline states, accessibility, and making a demo that impresses leadership.
---

# Shop-floor UX

## Context to design for

Gloves, PPE, glare, noise, one free hand, walking, interruptions, poor Wi-Fi, shared or
cleaned devices, and users who did not ask for a new app. **Every tap you remove is a feature.**

## Rules

1. **Targets ≥ 48×48 px** (bigger for gloves: aim for 64), spaced ≥ 8 px. Primary action bottom-right, within thumb reach.
2. **One decision per screen** in guided flows. Progress shown ("Area 3 of 7").
3. **Capture first, classify later.** Photo + voice note in two taps. Categories can be suggested (by AI or the walker) afterwards.
4. **Never lose input.** Autosave locally on every change; queue offline; show a persistent sync badge (`3 waiting to upload`). Never block on the network.
5. **Contrast ≥ 4.5:1** (WCAG AA) and do not rely on color alone: icon + text for status. Test in direct light.
6. **Readable at arm's length**: body text ≥ 16 px on tablets, numbers in tabular figures.
7. **Errors say what to do**: "No signal. Saved on this device. It will upload automatically."
8. **Voice notes** are a first-class input. The transcript appears later and is editable.
9. **Defaults from context**: area from the walk route, date and user from the session. Never ask for what the system knows.
10. **Undo beats confirm**, except for submitting a regulated record, where a summary review step is required.

## Information design for managers

- Lead with the answer: "12 open actions, 3 overdue (Packaging)". Detail comes on drill-down.
- Trends over snapshots: show this week against the last 8 weeks.
- Every number links to the records behind it (auditability is UX).
- For schedules: a Gantt per line, changeovers shaded, locked items with a pin icon, and conflicts in a side panel written in the scheduler's rule language.

## Power Apps specifics

- One component library (header, big button, photo tile, sync badge) reused on every screen.
- Responsive containers, not absolute X/Y. Test on the actual floor device model.
- Load data once per screen into collections; never filter large lists inside a gallery's Items.

## React specifics

- Design tokens in CSS variables (`--space-*`, `--color-*`, `--radius-*`), light and dark.
- Accessible primitives (headless component libraries, if approved). Keyboard and screen-reader basics even for floor apps: inspectors and managers use laptops.
- PWA install + offline cache only once it's HTTPS-served (see `$local-stack`).

## Demo craft (the leadership demo)

- Tell it as a story with a real (anonymized) walk: before (paper or the old app, minutes counted) → after (live capture → AI suggestion → human confirms → action assigned → report generated).
- Show the audit trail and the "AI withheld because unsure" behavior. Leadership in regulated industries trusts restraint.
- End on a number: hours saved per week, time from observation to assigned action, or overdue actions down.
