# Working alongside other harnesses and skills

agentjig adds evidence to whatever the user already runs, and replaces nothing. These rules come from each tool's
documentation, checked on 2026-11-25. Sources are listed in [`sources.md`](sources.md).

## Compatibility

| Tool or mode | How agentjig behaves | Basis |
|---|---|---|
| Claude Code plan mode | The Stop hook treats it like any other mode: it judges a turn only if files changed. In `jig`, checkpoints 1–2 are the plan. | Plan mode can still run shell commands, and edits can run with bypass permissions (code.claude.com/docs/en/permission-modes) |
| Claude Code auto / acceptEdits / bypassPermissions | Gates and the Stop hook run as usual. In bypass mode, the guard is the only brake on risky commands. | permission-modes docs |
| Claude Code `/goal` | `jig` suggests the goal "gate.py status prints READY". The `/goal` evaluator reads only the transcript; our Stop hook re-runs and re-hashes. | code.claude.com/docs/en/goal |
| Codex approval and sandbox modes, `codex exec` | Same gates. A Stop `decision: block` becomes a continuation prompt in Codex. | learn.chatgpt.com/docs/hooks |
| Codex `/goal` | Same suggestion as Claude Code. | learn.chatgpt.com/docs/long-running-work |
| Subagents | Our Stop hook runs for the main agent only. In Claude Code, while a `subagent` background task runs, it defers judging (at most 3 times); background shells don't defer. Codex's Stop input has no background-task field, so there it always judges. | Stop vs SubagentStop; `background_tasks` in Claude Code's Stop input (hooks docs); Codex hooks docs |
| Codex custom agents | `jig` starts each role explicitly. If a role isn't registered, it passes that role's `agents/<name>.md` to a new subagent. | Codex starts subagents only when asked (agent-configuration/subagents) |
| Superpowers 7.x | Complementary: its skills are the "how" in each step. It has a SessionStart hook and no Stop hook. | Its hooks.json |
| Ponytail | Complementary. 5.x also injects into subagents, so the verifier runs in Ponytail mode; that's harmless for review. `ponytail-gain` benchmark figures are never evidence. | Its plugin.json and skills |
| caveman (terse mode) | Chat only. Plan and evidence files are written in full sentences, and `VERDICT:` lines are parsed strictly. | Its SKILL.md |
| ASD-STE100 skills | Used for runbooks and user docs when installed. We never claim compliance. "ASD-STE100" and "Simplified Technical English" are referenced by name only (ASD holds the trademark). | asd-ste100.org |

## Which project the Stop hook checks

The folder in `CLAUDE_PROJECT_DIR` (set by Claude Code), else the nearest folder above the session's working
directory that has an active feature. `cd` into a nested repository doesn't escape it.

## Hook coexistence

- **Claude Code:** hooks on the same event run in parallel. Every SessionStart `additionalContext` is kept; each is
  capped at 10,000 characters, and longer context spills to a file. Our primer stays well under that.
- **Codex:** command hooks start concurrently. A Stop `continue: false` from any hook overrides the others.
- **Not documented:** how several Stop `decision: block` results combine in Claude Code, and whether `/goal` shares
  Claude Code's 8-continuation cap. agentjig keeps its own cap of 3 so it never traps a session.

## Still unknown

- How a plugin can detect that a `/goal` is active.
- Whether a Codex Stop hook also fires for subagents.
- Whether Codex plugins can bundle custom agents.
- Whether hooks load under `codex exec`.
