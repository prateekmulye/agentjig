# Changelog

All notable changes. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org/).

## [Unreleased]

## [0.3.0-beta.2] - 2026-11-30

### Added
- GitHub Copilot and Cursor install presets: `install_skills.py --agent copilot` (`~/.copilot/skills`, or
  `.github/skills` with `--project`) and `--agent cursor` (`~/.cursor/skills`, or `.cursor/skills`). Folder names
  from each vendor's docs (see `docs/sources.md`). Neither tool gets agentjig's Stop hook yet, so the installer
  prints the `AGENTS.md` lines that make the agent run `gate.py status` before it says "done". New
  `tools/test_install.py`.

### Fixed
- Guard launcher: a crashed guard (any exit other than 0 or 2) now denies `PreToolUse` instead of letting the tool
  run, and Python gets `PYTHONUTF8=1` so non-ASCII input can't crash it on Windows. `NotebookEdit` (`notebook_path`)
  is checked instead of always denied. `fast-import` is denied only when git runs it, not when a commit message or
  grep mentions it. Patched paths are also checked after resolving symlinks, against the event's working directory.
- Docs: regulated-software scopes Part 11 to FDA predicate rules and lists EU frames per product type; the
  local-models probe path, the delivery-artifact folder and the allowlist fallback are stated precisely.
- Guard: `install.ps1` and the guard's docstring pointed at `<codex home>/hooks/audit`; the audit log is in
  `$AGENTJIG_HOME/audit` (default `~/.agentjig/audit`). CI: the Windows hook test now calls `cmd` the way hook
  runners do (it had passed a mangled command and was hidden by the old 15-minute timeout).
- Reliability score: a SIGTERM during the mutation stage left a mutant in your source file (the signal handler
  covered only the base run). It now covers the whole run and Ctrl-C too, and git can't be killed mid-checkout:
  it runs in its own process group, the score waits for a checkout in progress, and the clean-checkout check uses
  `git status --no-optional-locks` instead of `git diff`, which rewrote the index under `.git/index.lock` (a
  killed git left that lock, so the way back failed). A rerun waits while that lock exists, and a git that rejects
  the option no longer reads as a clean checkout.
- Reliability score: a hard kill (SIGKILL, a cancelled Windows CI job) left a mutant or the base commit behind
  with no way back. A restore journal in `.git/agentjig-score.json` lets the next run undo it with a plain
  `git checkout` (git carries edits made since along, or refuses; a file deleted without `git rm` comes back if
  it differs between the two commits); it refuses, and says what to check, if a mutated file was edited, HEAD
  moved or the branch is gone or moved. Recovery runs before `--base` is read, so `HEAD~1`
  means the scored commit's parent.
- Reliability score: an uncommitted edit to a tracked file with a generated-looking name (`junit-*.xml`, anything
  under `.tox/`) passed the clean-checkout check and was overwritten by the base checkout. Staged or not, it now
  blocks the run.

### Changed
- Tests are grouped by behaviour (`InterruptedRuns`, `GitPlumbing`, `BaseCheckoutSafety`, ...) instead of by
  review round; new tests pin four fixes that had none (branch named like a tag, hooks off, overlay errors, git's
  error text).
- Windows CI job limit raised to 30 minutes (the suites outgrew 15 there).

## [0.3.0-beta.1] - 2026-11-25

First beta of the production-readiness layer. See `docs/threat-model.md` for what it does and doesn't defend against.

### Added
- **Reliability score** (`score.py`, stdlib): hard gates for fail-to-pass and pass-to-pass (per test, from the
  JUnit report), test tampering (test definitions removed alongside a non-test change; edits to files named in the
  test command; test-detection tricks in production code; skips, selection-like config and other edits are listed
  for the reviewer),
  pseudo-tested functions (extreme mutation) and stability; then a one-sided Clopper-Pearson lower bound on the
  kill rate of tool-chosen mutants on changed lines, combined by minimum with held-out tests when given. The CI
  template computes it on every PR.
  Tests are matched by class and name across files, so moving a test or renaming its file is a review item and a
  dropped test still blocks; removals in changes that touch only tests and docs are review items. Operators inside
  string literals aren't mutated. In CI, review items become annotations and the report goes to the job summary.
  `--kill-exit-codes` sets which exit codes mean "a test failed" (add 2 for `make test`).
  `--junit` is required: fail-to-pass and pass-to-pass are always per test, for code, config, data and build
  changes alike, and pattern matches on test files and configs (skips, selection flags) are review notes.
  The base commit runs in the same checkout (installed and ignored dependencies apply), with a separate Python
  bytecode cache per version of the code, no git hooks, a SIGTERM handler that restores the branch, and a refusal
  when base tracks an ignored local file or directory, including non-ASCII names (it would be lost). The CI template is
  advisory in this beta (`ENFORCE=1` makes it fail the job); known limits are listed in `docs/threat-model.md`.
  A command that times out is killed with its whole process tree (on Windows it used to hang the run), and
  `gate.py seal` shows git's error when writing the note fails. The guard's git-notes rule no longer backtracks
  exponentially on crafted input.
- `jig`: one entry skill that runs the whole loop from any idea or document, with three checkpoints, and adapts
  to plan mode, `/goal`, Codex subagents, Superpowers, Ponytail, caveman and STE skills (`docs/interop.md`).
- **Production gates** (`production-gates` skill, `gate.py`, stdlib): profiles `cli` / `service` / `web-app` fix the
  required gates at intake; an evidence ledger records command, exit code, output hash and a working-tree fingerprint;
  verdicts PASS / FAIL / STALE / NOT-CHECKED / WAIVED; `mutate` proves a broken line fails a test; `report` prints
  the ledger as markdown for the PR. Waive and pause need an interactive terminal (people only).
- **Stop hook** (Claude Code and Codex, same file): refuses "done" after file changes while gates are open; gives up
  after 3 attempts and says the feature is NOT production-ready. Proven in a real Codex session.
- Hidden working state in `.agentjig/`, auto-added to `.gitignore` (created in git repos that lack one).
- Native plugins for both Claude Code and Codex: `.claude-plugin/` + `.codex-plugin/` manifests, Superpowers and
  Ponytail as Claude Code dependencies, a `using-agentjig` session primer mapping each stage to Superpowers and
  Ponytail skills, generated Claude Code agents (`tools/build_agents.py`), and the guard as its own plugin
  (`agentjig-guard`). Hook commands run through Node, so one string works under bash, PowerShell and cmd.
- **Seal and verify:** `gate.py seal` attaches the evidence to the commit as an in-toto Statement in
  `refs/notes/agentjig`, hash-chained to the previous seal; `gate.py verify <sha> --rerun` re-checks commit, tree,
  chain and input digests and re-runs the deterministic gates and tests. CI template `agentjig-verify.yml`.
- Research-derived mechanisms: per-gate input digests (files + command + interpreter + policy); `mutants` chooser on
  changed, non-arid lines; a mutant register where every survivor blocks; green-baseline and no-verdict rules for
  mutation; test reruns (`runs`); worst-of-N review (`reviewers`); expiring waivers; Assurance 2.0 doubt reporting;
  STPA `threat.json` linter; JUnit XML result checks (DTDs refused); SLSA-style verification summary in seals;
  `stats` for block and waiver counts per gate.
- `docs/design/production-loop.md`: the design and its sources (eliminative argumentation, proof-carrying code,
  verifying traces, separation of duty).

### Changed
- `verify --rerun` no longer re-applies the agent's recorded mutants; CI measures mutation with `score.py`.
- **Industry-generic public edition.** The manufacturing and Microsoft 365 packs, scheduling agents and domain
  examples moved to the private edition; core skills and agents were rewritten for any software team.
- Delivery artifacts moved from `docs/delivery/` to the hidden `.agentjig/features/`.
- Codex manifests moved from root `plugin.json` to `.codex-plugin/plugin.json`: Codex CLI 0.153.4 ignores plugin
  hooks while a root `plugin.json` exists (tested). `check_kit.py` rejects the old layout.

### Fixed
- Final pre-release review: weakened tests in blank-line-separated files went unflagged; edited lines counted as
  deletions; docstrings were mutated; fixtures, dependency bumps, `__eq__`, CLI exits, test renames and new tests for
  existing code were blocked; `pytest.toml` and other runner configs were unknown; `.mjs` and other languages were
  reported as "no code change"; PRs without a seal failed CI; mutation ran after a gate had already failed.
- Fifth review and the reliability score's adversarial review:
  - CI re-runs now start from a clean state, tests first and twice. (Later in this release, `verify --rerun`
    stopped re-applying sealed mutants; the reliability score measures mutation instead.)
  - The Stop hook defers only for running subagents (at most 3 times), still checks plan-mode turns that changed
    files, and follows CLAUDE_PROJECT_DIR or the nearest folder with an active feature (a nested repo can't escape).
  - Secrets: any encoding (UTF-16), NUL bytes, non-ASCII paths; files too large to scan are reported.
  - Committed `.agentjig/` in any letter case fails verify; verify never reads repo policy.
  - Guard: `notes/agentjig` short refs, wildcard refspecs, `packed-refs`, `fast-import`, fetches from other remotes,
    `cpSync`.
  - Reliability score v2: changed lines the tool can't measure (no operator, duplicated, deleted, no verdict) now
    count against the score; operators work without spaces and add condition negation, return-value and statement
    deletion mutants; mutants are spread across files; edited existing tests and tests that read or hash files are listed for the reviewer (not blocking);
    files named in the test command and wider harness/skip/test-aware patterns block; one-line functions are emptied too; a failing base suite can't satisfy fail-to-pass; no threshold gives
    MEASURED instead of PASS; docs-only changes give NO_CODE_CHANGE; log-space statistics; bounds are floored.
  - Workflow: fresh, SHA-checked agentjig copy per step; merge base instead of the PR base; MIN_SCORE required;
    small changes warn instead of failing.
- Fourth independent review: service/web-app seals crashed in CI; secrets were scanned only in known file types;
  test reports written during CI looked like tampering; the workflow's protection was overstated; seal-ref guard
  variants (`git -C`, quoted `--ref`, `core.notesRef`, `symbolic-ref`, file copies); trivial "import/raise" mutants;
  waivers allowed 91 days; odd config crashed. The Stop hook now stays quiet in plan mode and while background
  work runs.
- Third independent review: CI could take the test command from PR content (now only from the workflow, which also
  sets the profile; committed `.agentjig/` fails); mutants in non-source files or runner errors counted as kills;
  tracked files under build/dist/target were invisible; the guard blocked `threat.json`; garbled or far-future
  waiver expiries counted; seal-ref writes slipped past the guard; JUnit UTF-16 DTDs, all-skipped and negative
  counts passed; more exact-pin cases; STPA linter gaps; crashes on odd config.
- Second independent review: `verify` trusted the gate list, waivers and summary in the seal (now: gates from the
  profile, whole-chain walk, tests and sealed mutants re-run in CI, waivers only via `--allow-waived`, hostile seals
  fail closed); `mutants --base` option injection and unquoted suggestions; `run mutation` erased survivors;
  non-compiling mutants and `conftest.py` counted; reviews without a parseable verdict and copied reviews counted;
  more guard write routes (`write_text`, `writeFileSync`, `git notes`/`update-ref` on the seal ref); exact-pin checks.
- Independent review findings: an environment variable bypassed the people-only check (removed); mutation recorded
  PASS on timeouts, missing commands, red suites and test-file edits (now no verdict or refused); `touch` and
  path traversal through `.md` could reach protected gate state; bytecode and coverage files made evidence stale
  forever; plan-doc edits didn't re-open review/traceability; an agent could swap its own profile; `hook-stop`
  crashed on bad state.
- Guard audit log was never written on a fresh machine (`~/.agentjig` missing; now created).
- Guard did not protect its allowlist when `AGENTJIG_HOME` pointed elsewhere.
- Guard now protects repo gate state (evidence, waivers, gate config, pause switch) while letting agents write plan docs.

## [0.2.0] - 2026-11-25

First public release, as **agentjig** (previously developed privately as "shopfloor-forge").

### Added
- **Packs:** `agentjig` (core), `agentjig-microsoft365`, `agentjig-manufacturing`, published as a 3-plugin Codex marketplace.
- **delivery-loop** skill: 10-stage production loop with gates, a production Definition of Done, and copy-ready stage prompts.
- **knowledge-intake** skill + stdlib extractor for docs, transcripts, slide decks, exported VBA and Excel workbooks (formula census; rules hidden in validation and formatting). Offline; never copies data rows; pseudonymizes `.vtt`/`.srt` speakers.
- **oss-supply-chain** skill: license, provenance, 14-day cooling-off, hash-locking, SBOM, scanning.
- **agentjig guard**: opt-in Codex hook that stops risky agent actions and writes a redacted local audit log; fails closed; user-level policy only.
- 13 agents across delivery, independent review and manufacturing scheduling.
- Scheduling guidance: workforce data (HR/time-system exports or a manual workbook, with a privacy line), and small AI models only where they beat a rule.
- GitHub: kit CI on Windows + Linux with an end-to-end hook test, CodeQL, OpenSSF Scorecard, dependency review, tag-driven release with checksum, Dependabot with cooldown, branch and tag rulesets, issue forms, PR template, CODEOWNERS; project templates for the same.
- CONTRIBUTING, Code of Conduct, private vulnerability reporting.
- **Local models:** `tools/hw_probe.py` (stdlib, read-only; runs at the end of install) + `tools/model_catalog.json` (~45 sourced open-weight models incl. System-One decision models Laya and Jev-style) + `local-models` skill; vLLM only where supported, otherwise Ollama/MLX/llama.cpp; Copilot Chat wiring.
- **Multi-agent support:** Claude Code plugin marketplace (`.claude-plugin/`, validated), `tools/install_skills.py` (any OS; presets for Codex, Claude Code, Copilot; `--dest` for any Agent-Skills tool), root `AGENTS.md` + `CLAUDE.md`.

### Security
- An independent review found guard bypasses (wrapped commands, `commit -a`/pathspecs, push defaults, URL rewrites), Windows hook quoting, false positives, XXE via UTF-16, and audit-redaction gaps. All are fixed with regression tests, and claims are now stated as "guardrail, not enforcement boundary".

## [0.1.0] - 2026-11-24

### Added
- Initial private kit: 10 skills, 4 agents, plugin marketplace manifest, a reference architecture and example designs, Windows setup, IT request pack, `install.ps1`, `check_kit.py`.
