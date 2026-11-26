# Security

## Reporting a vulnerability

Please **don't** open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/prateekmulye/agentjig/security/advisories/new).
Guard bypasses count: a command that should be blocked but isn't is a valid report. Expect an
acknowledgement within 7 days. Fixes ship as a patch release with credit, unless you prefer otherwise.

Supported versions: the latest release.

---

## Statement for IT / InfoSec reviewers

agentjig is a set of instructions (Markdown), agent definitions and a few small, auditable
Python/PowerShell tools that guide AI coding agents (OpenAI Codex, Claude Code) toward safe engineering
practice. It contains **no company data and no credentials**.

### Contents (exhaustive)

| Type | Files | Executes? |
|---|---|---|
| Instructions | `**/*.md`, `templates/**` | No |
| Plugin/marketplace manifests | `plugins/*/.codex-plugin/plugin.json`, `plugins/*/.claude-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `.claude-plugin/marketplace.json` | No (metadata) |
| Subagent definitions | `agents/**/*.toml`, and `plugins/agentjig/agents/*.md` generated from them by `tools/build_agents.py` | No. Text prompts. Codex makes them inherit the parent session's sandbox and approvals; instructions such as "don't edit" are not a separate sandbox |
| Knowledge extractor | `plugins/agentjig/skills/knowledge-intake/scripts/intake.py` | Only when run. Stdlib only, **no network**, never modifies its sources. Refuses XML with DTD/entity declarations in any encoding, and archives over 2 GB uncompressed. Never copies spreadsheet data rows. Pseudonymizes speakers in `.vtt`/`.srt`; `.docx` transcripts keep names and are flagged with a warning |
| Session primer hook | `plugins/agentjig/hooks/` | On session start while the `agentjig` plugin is enabled. Node reads `skills/using-agentjig/SKILL.md` and prints it as session context. Read-only: no network, no file writes |
| Guard hook (opt-in) | `plugins/agentjig-guard/` | Codex: only after `install.ps1 -Guard` **and** a person trusts it (`/hooks`). Claude Code: only while the `agentjig-guard` plugin is installed and enabled. See below |
| Hardware probe | `plugins/agentjig/skills/local-models/scripts/hw_probe.py` | Only when run (`install.ps1` runs it unless `-NoProbe`). Stdlib only, no network, no downloads. Calls local system tools (e.g. `sysctl`, `nvidia-smi`, PowerShell CIM queries) to read hardware details |
| Installer | `tools/install.ps1` | Only when run. Local copy; no network, elevation or registry. Same-name skills move to a `.agentjig-backups/<timestamp>/` folder beside the skills folder; other same-name files are renamed `.bak-<timestamp>`. Nothing is deleted. `-WhatIf` executes nothing. Never overwrites an existing `hooks.json` without `-ReplaceHooks` |
| Tests/lint | `tools/*.py` | Only when run. Stdlib + `git`; synthetic data only |
| CI | `.github/workflows/*`, `templates/github/**` | On GitHub only. Actions pinned to full commit SHAs, least-privilege `permissions`, no untrusted event input in `run:` |

### The guard: what it is, and what it is not

`plugins/agentjig-guard/scripts/agentjig_guard.py` runs on the agent's `SessionStart`, `UserPromptSubmit` and `PreToolUse` (shell
commands and file patches). It blocks or allows. It never makes network calls, and does not let the
repository it inspects choose programs for its own git calls: fsmonitor, hooks and external diff are off,
attributes come from an empty tree, and every configured clean/smudge/process filter is disabled. Writes to
`.git/config`, `.git/hooks`, `.git/info` and `.gitattributes` are blocked, as are risky `git config` keys (filters,
diff drivers, aliases, pager/editor, protocols, credentials, proxies) and `ext::`-style remote helpers.

It blocks the **mistakes an AI agent plausibly makes**:

- TLS-verification bypasses, piping downloads into a shell, and weakening Defender, the firewall or execution policy
- downloads, clones and pushes outside allowlisted hosts. Plain git commands are checked: push defaults, every push URL, `--repo`, URL rewrites, chained `-C`, `cd`/`Set-Location`/`pushd`/`popd`. Git aliases, unrecognised subcommands carrying push/commit/config verbs, and pushing plumbing (`send-pack`, `http-push`, `subtree push`) are refused. Git commands that push, commit, add or change config/remotes are **refused** when wrapped (`bash -c`, `cmd /c`, `timeout`, `env`, `sudo`, `xargs`…), given `GIT_*` environment variables, or pointed elsewhere with `--git-dir`/`--work-tree`/`--config-env`. The agent is told to run git plainly, so it never has to guess every disguise
- packages not on the allowlist (pip, uv, npm, npx, yarn, pnpm, bun, winget); custom indexes; `pip -r` without hashes
- staging or committing secrets, raw data, media or model files, or knowledge sources, checking what will *actually* be committed (`-a`, pathspecs, `add -f`)
- recursive deletes of drive roots or home (including via `find -delete`); `git clean -x`; security-relevant `git config` writes
- any change to the guard, its allowlist, `hooks.json`, Codex config, `CODEX_HOME`, or Codex config overrides on the command line
- prompts containing known secret shapes

For tool calls it fails **closed**: on internal error, unreadable input, a malformed allowlist, or when its own
20-second budget runs out or git doesn't answer in time (the hook timeout is 30 s). For prompts, an internal error lets the prompt through with a warning, so a broken guard can't lock you out of Codex. The policy is **user-level only**, so a cloned
repository cannot widen it. The allowlist is read from `~/.agentjig/guard.allow.json`, or, for Codex installs made by `install.ps1`, from
`agentjig_guard.allow.json` next to the installed script. Every decision is appended to `~/.agentjig/audit/`
(or `$AGENTJIG_HOME/audit/`), with
known secret shapes, URL credentials and `password=` values redacted.

**It is not an enforcement boundary.** It reads command *text*. A deliberately obfuscated command
can evade it, and it only covers the shell and file-patch tools. Codex's own documentation calls
hooks "a useful guardrail, not a complete enforcement boundary". Use it alongside endpoint security,
the Codex sandbox and managed configuration, never instead of them.

### Not included, by design

No MCP servers, no binaries, model weights, dependencies or telemetry. The only plugin-bundled hooks are
the two listed above (`plugins/agentjig/hooks/hooks.json`, `plugins/agentjig-guard/hooks/hooks.json`);
`check_kit.py` fails if any other hook file appears or if a hook runs anything but its one named script.

### Verify these claims

```powershell
python tools\check_kit.py              # forbidden components, guard-file allowlist, hooks run only the guard, secret patterns
python tools\check_kit.py --self-test  # each check proven able to fail (seeded defects)
python tools\test_guard.py             # blocks, allows, fail-closed paths, audit redaction, shell rendering
python tools\test_intake.py            # DTD rejection (UTF-8 and UTF-16), no data rows, size caps, parsing
python tools\test_hw_probe.py          # hardware probe sizing and recommendations
```

Secret detection matches known token shapes: it's a tripwire, not proof of absence. The repository
is small enough to read in full, and that reading is the real review.
