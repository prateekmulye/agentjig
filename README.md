<p align="center">
  <img src="docs/assets/banner.svg" alt="agentjig: the jig for AI coding agents. Evidence, not promises, before done." width="100%">
</p>

<p align="center">
  <a href="https://github.com/prateekmulye/agentjig/actions/workflows/kit-ci.yml"><img alt="kit-ci" src="https://github.com/prateekmulye/agentjig/actions/workflows/kit-ci.yml/badge.svg"></a>
  <a href="https://github.com/prateekmulye/agentjig/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/prateekmulye/agentjig/actions/workflows/codeql.yml/badge.svg"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/prateekmulye/agentjig"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/prateekmulye/agentjig/badge"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2da44e?style=flat-square"></a>
  <a href="CHANGELOG.md"><img alt="version" src="https://img.shields.io/badge/version-0.3.0--beta.1-0969da?style=flat-square"></a>
  <br>
  <img alt="Claude Code + Codex" src="https://img.shields.io/badge/Claude%20Code%20%2B%20Codex-same%20plugin-1f2328?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B%20stdlib%20only-3776ab?style=flat-square&logo=python&logoColor=white">
  <img alt="Network" src="https://img.shields.io/badge/network%20calls-none-2da44e?style=flat-square">
  <img alt="Actions" src="https://img.shields.io/badge/actions-SHA--pinned-2da44e?style=flat-square&logo=githubactions&logoColor=white">
  <a href="https://ko-fi.com/U0M42B9H2A"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-3e8094?style=flat-square&logo=kofi&logoColor=white"></a>
</p>

---

AI coding agents are good at code that is *almost* right. 66% of developers cite AI answers that are "almost right,
but not quite" as a frustration ([Stack Overflow 2025](https://survey.stackoverflow.co/2025/ai)), and 29.6% of
SWE-bench patches that pass the tests behave differently from the reference fix
([arXiv:2503.15223](https://arxiv.org/abs/2503.15223)).
[Superpowers](https://github.com/obra/superpowers) gives agents a real process. [Ponytail](https://github.com/DietrichGebert/ponytail)
keeps their code small. Neither checks whether the result is ready to run in production. Neither stops an agent
from calling a prototype "done".

**agentjig adds that layer.** Before an agent can call a feature done, it has to produce evidence: what the
commands returned, recorded against the exact files each check read. agentjig re-checks that evidence itself and
ignores the agent's summary. The finished evidence is sealed onto the commit as a git note, so it travels with your
branch and CI can re-check it.

```text
 you ──► Superpowers (process) ──► Ponytail (least code) ──► agentjig (evidence) ──► a person ships
                                                               │
              Stop hook: "feature 'checkout' is not production-ready yet (3 gates open):
                - mutation: NOT-CHECKED   - traceability: REQ-4 has no test   - tests: STALE"
```

## ⚡ Quick start

Same plugin, same hooks, in Claude Code and Codex. Copilot and Cursor get the same skills. Superpowers and Ponytail install alongside it.

**Claude Code**
```bash
claude plugin marketplace add anthropics/claude-plugins-official && claude plugin marketplace add DietrichGebert/ponytail && claude plugin marketplace add prateekmulye/agentjig && claude plugin install agentjig@agentjig
```
The `agentjig` plugin declares Superpowers and Ponytail as dependencies, so Claude Code installs both.

**OpenAI Codex** (CLI, IDE extension and app share `~/.codex`)
```bash
codex plugin marketplace add obra/superpowers && codex plugin marketplace add DietrichGebert/ponytail && codex plugin marketplace add prateekmulye/agentjig && codex plugin add superpowers@superpowers-dev && codex plugin add ponytail@ponytail && codex plugin add agentjig@agentjig
```
Then open Codex and run `/hooks` once to review and trust the hooks. Codex skips untrusted hooks.

Optional guard (blocks risky actions, see below): add `agentjig-guard@agentjig` the same way.

**GitHub Copilot** (CLI, cloud agent, and agent mode in VS Code, Visual Studio, JetBrains) and **Cursor**
```bash
git clone https://github.com/prateekmulye/agentjig && cd agentjig
python tools/install_skills.py --agent copilot     # or: --agent cursor
python tools/install_skills.py --agent copilot --project /path/to/repo   # per-repo; the cloud agent reads this one
```
Skills load the same way as in Claude Code and Codex. There is no agentjig Stop hook for these two yet, so the
installer prints three lines for your project's `AGENTS.md` that make the agent run `gate.py status` before it
says "done". That is an instruction, not a block: check the output yourself.

**Requirements:** Node (runs the hooks) and Python 3.11+ (stdlib only).

## ▶️ One command

```text
/agentjig:jig add CSV export to the reports page            (Claude Code)
$jig docs/spec-billing.md                                   (Codex)
```

Give it an idea, a spec, a ticket or a folder of notes. It works like a small senior team: it understands the
request, writes the brief, plans, designs, builds test-first, proves the result with gates, gets an independent
review, and seals the evidence. It stops only at three points that are yours: **approve the brief**, **approve an
irreversible design choice** (skipped when there isn't one), and **ship**.

## 🔁 How a feature goes

| Step | What happens | Who |
|---|---|---|
| Start | `gate.py init "checkout" --profile service` picks the required gates | agent |
| Plan | Superpowers brainstorm and plan; requirements as `REQ-1…` in `.agentjig/features/checkout/` | agent + you |
| Build | TDD (Superpowers), least code (Ponytail), each REQ named in a test | agent |
| Prove | `gate.py mutants` picks changed lines to break; `gate.py mutate` checks a test fails for each; `gate.py run` records every gate | agent |
| Review | a separate-context `verifier` writes `review.md` ending in `VERDICT: PASS/FAIL` | another agent |
| Finish | the Stop hook blocks until every gate passes or **you** waive one; commit, `gate.py seal`, push `refs/notes/agentjig` | agent + you |
| Check | CI runs `gate.py verify <sha> --rerun` with the test command and profile set in the [workflow](templates/github/.github/workflows/agentjig-verify.yml); `gate.py report` goes in the PR | CI + reviewer |

Working state lives in a hidden `.agentjig/` folder that agentjig adds to `.gitignore` (creating `.gitignore` in a
git repo that has none). The evidence itself is sealed to the commit as an
[in-toto Statement](https://github.com/in-toto/attestation) in `refs/notes/agentjig`, hash-chained to the previous
seal. It never shows up in your diff, and CI fetches it with one `git fetch`.

## 🚦 Gates

| Gate | `cli` | `service`, `web-app` | Passes when |
|---|:-:|:-:|---|
| tests | ✓ | ✓ | the test command exits 0 (on every run, if you ask for reruns) |
| mutation | ✓ | ✓ | every recorded mutant (one broken line each) makes the passing suite fail |
| secrets | ✓ | ✓ | no known secret shapes (keys, tokens, private-key headers) in any text file git doesn't ignore |
| supply-chain | ✓ | ✓ | every manifest has a non-empty lockfile; `requirements.txt` uses `==` (git deps pin a commit); no `*`/`latest` npm ranges |
| traceability | ✓ | ✓ | every `REQ-n` is named in a test |
| review | ✓ | ✓ | enough separate-context reviews, and the worst one says PASS |
| docs · health · runbook · threat-model | | ✓ | README covers setup, use and config; a health endpoint exists; the runbook covers deploy, monitor and rollback; the threat model is an STPA `threat.json` whose every hazard is mitigated by a tested REQ (or, weaker, a markdown file naming assets, threats and mitigations) |
| lint · typecheck · audit | if set | if set | that command exits 0 |

Each result is **PASS**, **FAIL**, **STALE** (a file changed after it passed), **NOT-CHECKED** or **WAIVED**.
Waiving a gate (it expires), pausing the check and changing the profile are people's decisions. Locally that's a
speed bump: those commands need an interactive terminal and the guard blocks agents from calling them, but an agent
that fakes a terminal can get past it. The binding control is CI: `verify` rejects every waiver unless the
workflow lists that gate in `--allow-waived`. That binds only if a PR can't rewrite the workflow on its own: GitHub
runs a `pull_request` workflow from the PR itself, so protect `.github/workflows/` with CODEOWNERS and required
code-owner review (the template does), or use a required workflow from your default branch.
Details: [production-gates skill](plugins/agentjig/skills/production-gates/SKILL.md).

## 📏 Reliability score: measured, not claimed

AI agents are known to make tests pass instead of making code work:
- In ImpossibleBench, GPT-5 cheated in 76% of one task set, and most of the Claude models' cheating (over 79%)
  was editing test cases ([arXiv:2510.20270](https://arxiv.org/abs/2510.20270)).
- METR saw o3 reward-hack in 30% of RE-Bench runs ([METR, 2025](https://metr.org/blog/2025-06-05-recent-reward-hacking)).

So CI computes a score from the code itself, never from what the agent says. It runs on a clean checkout, with a
pinned copy of agentjig, against the merge base. **In the 0.3 beta the CI score is advisory**: it reports and
annotates but doesn't fail the job unless you set `ENFORCE=1`. Known limits:
[threat model](docs/threat-model.md#what-ci-catches-and-what-still-needs-a-person).

**1. Hard gates.** Any failure means BLOCKED, with no score:

| Gate | It catches | Basis |
|---|---|---|
| Fail-to-pass | a code change with no new test that fails on the old code and passes on the new | SWE-bench task validation ([ICLR 2024](https://arxiv.org/abs/2310.06770)) |
| Pass-to-pass | per test (JUnit report required): any test that passed on base and doesn't pass on HEAD, however it was removed, skipped or deselected (in a tests-only change, a review note instead) | SWE-bench |
| No tampering | test definitions removed alongside a code, config or data change; edits to a file named in the test command; "am I under test?" checks in production code | ImpossibleBench: most Claude-model cheating edited tests |
| Not pseudo-tested | a changed Python function whose body can be emptied while every test still passes | Pseudo-tested methods: 9% of 28,808 methods across 21 projects ([EMSE 2019](https://arxiv.org/abs/1807.05030)) |
| Stable | tests that pass only some of the time | TestGen-LLM's five-run rule ([FSE 2024](https://arxiv.org/abs/2402.09171)) |

Edited, renamed or newly skipped tests, config lines that look like test selection, tests that read files, new
fixtures, dependency bumps, `__eq__` overrides and exit calls don't block on their own. They're listed "for the reviewer", because honest work does those too.

**2. The score.** The tool, not the agent, breaks each changed line once and counts how many breaks the tests
catch. It flips an operator, negates a condition, replaces a returned value or deletes a statement, in the spirit of
[Google's mutation testing](https://arxiv.org/abs/2102.11378), with mutants spread across files. In Just et al.,
73% of 357 real faults were coupled to mutants ([FSE 2014](https://homes.cs.washington.edu/~mernst/pubs/mutation-effectiveness-fse2014.pdf)).
Changed lines the tool *can't* break count as not demonstrated (no operator, duplicated, deleted, or no verdict),
so hiding logic from it lowers the score. Coverage isn't used: it correlates only weakly with how well tests find
faults ([ICSE 2014](https://cs.ubc.ca/~rtholmes/papers/icse_2014_inozemtseva.pdf)).

Real output on the scorer's own test fixture (`tools/test_score.py`, "honest change"), abridged:

```text
agentjig reliability score: PASS  (score 0.860)
  PASS no-tampering · PASS stable · PASS fail-to-pass · PASS pass-to-pass · PASS not-pseudo-tested
We broke the changed code 20 ways (tool-chosen, one per changed line); the tests caught 20.
0 changed line(s) couldn't be measured and count as not demonstrated.
  Lower bound 0.860 on 20/20 (one-sided Clopper-Pearson, 95%, treating the mutants as a sample).
```

- The score is a one-sided Clopper–Pearson 95% lower bound, so catching 20 of 20 still gives 0.86, not 1.0.
- With held-out tests, the score is the *lower* of the two bounds, never an average
  ([EU JRC](https://knowledge-for-policy.ec.europa.eu/composite-indicators/10-step-guide/step-7-aggregating-indicators_en)).
- Fewer than 10 measured lines gives INSUFFICIENT_EVIDENCE (a CI warning, not a failure).
- **CI time:** the suite runs about `RUNS + 3 + changed functions + MAX_MUTANTS` times (default up to ~80), so
  it fits fast unit suites. Tune `MAX_MUTANTS` to your suite's speed. Docstrings and string-only lines are never mutated.
- With no threshold set, the result is MEASURED, never PASS.

**What it is not.**
- It isn't a probability that the code is correct. A NASA review found such numbers "can deliver implausible
  results" ([Graydon & Holloway, 2016](https://ntrs.nasa.gov/citations/20160006526)).
- It catches careless and shortcut-taking agents. It doesn't stop a determined one that controls both code and
  tests: code that special-cases particular inputs, tests that assert the wrong behaviour, and wrong requirements
  still need a person.
- The [threat model](docs/threat-model.md) says exactly which layer binds and which is only feedback.

## 🧱 Why it's built this way

Every mechanism adapts published work. Each claim below states what the cited research found, not a measurement of
agentjig. Full mapping: [design note](docs/design/production-loop.md). Claim support, licences and patents:
[research and licensing](docs/research-and-licensing.md).

| Mechanism | Adapted from |
|---|---|
| Each gate removes one named doubt; the case closes when none is active | Eliminative argumentation (SEI 2012/2015); Assurance 2.0 defeaters (Bloomfield, Netkachova & Rushby 2024) |
| The agent brings evidence and the host re-checks it cheaply | Proof-carrying code (Necula, POPL 1997) |
| Evidence is valid only while the files it read are unchanged (STALE) | Verifying traces ("Build systems à la carte", ICFP 2018); Ekstazi (ISSTA 2015); Bazel action keys |
| Mutants on changed, non-trivial lines; every survivor needs a test | Google, "Practical Mutation Testing at Scale" (2021); Meta ACH (2025); Just et al. (FSE 2014) |
| A suite must pass before mutating; tests must pass on every rerun | Meta TestGen-LLM (FSE 2024); Assured LLM-based SE (2024) |
| Review comes from a separate context; every reviewer needs a parseable verdict and the worst one wins | Clark–Wilson separation of duty (1987); LLM evaluators favour their own output (2024) and struggle to self-correct without external feedback (ICLR 2024); SWE-bench Verified labelling (2024) |
| Seals as in-toto Statements in git notes, hash-chained; waivers expire | in-toto (USENIX Security 2019); git-appraise; TUF |
| Full-suite tests, never only the touched tests | PatchDiff: 29.6% of plausible SWE-bench patches diverge (ICSE 2026) |
| Test results read from JUnit XML, not just exit codes; stale, empty or all-skipped reports fail (locally via `junit`, in CI via `--junit`) | UTBoost (ACL 2025): a broken log parser mislabelled 79 SWE-bench Verified results |
| Threat model as losses → hazards → unsafe control actions → tested requirement, linted | STPA Handbook (Leveson & Thomas, 2018) |
| Seal carries a SLSA-style verification summary (result + policy) | SLSA v1.2 Verification Summary Attestation |
| `gate.py stats` shows which gates block or get waived most (false-alarm candidates) | Parasuraman & Riley, "misuse, disuse, abuse" (1997) |

## 🤝 Works with what you already use

agentjig adds evidence to your workflow and replaces nothing in it. It checks the session's mode and the tools you
have installed:

- **Superpowers** does the process inside each step, and **Ponytail** keeps designs and diffs small. agentjig never
  counts Ponytail's benchmark figures as evidence.
- **Plan mode:** the brief and design checkpoints fit the plan. Plan mode can still run commands, so the Stop hook
  still checks any turn that changed files.
- **`/goal`** (Claude Code or Codex): use "gate.py status prints READY" as the goal. The gates still decide.
- **Codex:** `jig` starts its reviewer and other roles explicitly, because Codex starts subagents only when asked.
  Each role's instructions ship in `agents/`.
- **Subagents:** in Claude Code the Stop hook defers judging (up to three turns) while a subagent runs.
- **Terse modes (caveman)** apply to chat only. Briefs, reviews and runbooks are written in full sentences, with exact
  `VERDICT:` lines.
- **A Simplified Technical English (ASD-STE100) skill**, if you have one, is used for runbooks. agentjig never claims
  compliance with that standard.

Details: [interop notes](docs/interop.md).

## 🛡️ The guard (optional plugin)

`agentjig-guard` is a PreToolUse hook. It blocks TLS bypass, piping downloads to a shell, pushes or downloads to
hosts you haven't allowed, secrets in commits, destructive deletes, and edits to its own config or to the gate
evidence, and agent attempts to waive or pause gates. Every decision is logged, with secrets redacted, to
`~/.agentjig/audit/`. Tool calls are denied when the guard errors or Python is missing (fail-closed); prompts are
not checked without Python, and nothing runs if Node or the plugin folder is missing (fail-open). It is a guardrail,
not a security boundary: an agent can still write files through routes it doesn't recognise.

## 🧰 What's inside

| Plugin | Contents |
|---|---|
| `agentjig` | Skills: `jig` (the entry point), `production-gates`, `delivery-loop`, `build-verify`, `knowledge-intake` (your docs, transcripts and spreadsheets, offline), `oss-supply-chain`, `enterprise-guardrails`, `regulated-software`, `delivery-evidence`, `local-models`, and a `using-agentjig` primer loaded at session start. Agents: `verifier`, `requirements_analyst`, `architect`, `test_engineer`, `ux_reviewer`, `compliance_reviewer`, `release_manager`. |
| `agentjig-guard` | The guard hook, an allowlist example, and a template for Codex user-level hooks. |

Plain skill folders work in other Agent-Skills tools too: `python tools/install_skills.py --dest <skills dir>`.

## 🔍 Honest limits

- Read the [threat model](docs/threat-model.md): CI and code review bind; everything on the agent's machine is a guardrail.

- Gates check that evidence exists and commands succeed. They don't prove the software is correct.
- Pattern gates (secrets, health, runbook) can be satisfied by thin work. The review gate is there to catch that,
  but an agent can write its own review file. A person reading `review.md` is the real check.
- Seals are hash-chained but not signed. CI's `verify --rerun` takes the required gates from the profile, re-checks
  commit, tree, the whole chain and file digests, re-runs the deterministic gates and your tests, and never runs a
  command from the seal. Mutation is measured fresh by the reliability score, not re-run from the seal. Someone who can push notes can still replace the whole chain
  consistently; that's caught only by re-running, which is why CI always re-runs. Signing (gitsign) is on the roadmap.
- Files ignored by git aren't evidence inputs (tracked files are, wherever they live).
- Tested in real Codex CLI 0.153.4 sessions (before seal/verify existed): hooks load, the Stop hook blocks, and the
  agent works through to READY.
  Claude Code was validated with `claude plugin validate` and an isolated install; a full model-driven Claude Code
  session hasn't been recorded yet.

## ☕ Support

agentjig is free and MIT-licensed. If it saves you a rollback, you can support it:

<a href='https://ko-fi.com/U0M42B9H2A' target='_blank'><img height='36' style='border:0px;height:36px;' src='https://storage.ko-fi.com/cdn/kofi3.png?v=6' border='0' alt='Buy Me a Coffee at ko-fi.com' /></a>

Issues with real-world feedback and PRs help just as much: [CONTRIBUTING.md](CONTRIBUTING.md).

## 🙏 Credits

Built on and inspired by [Superpowers](https://github.com/obra/superpowers) (MIT, Jesse Vincent) and
[Ponytail](https://github.com/DietrichGebert/ponytail) (MIT, Dietrich Gebert). The Stop-hook pattern follows the
[Claude Code best-practices docs](https://code.claude.com/docs/en/best-practices). agentjig is not affiliated with
Anthropic, OpenAI or those projects. "Claude Code" and "Codex" are trademarks of their owners.

## 📄 License

[MIT](LICENSE) © 2026 Prateek Mulye.

<p align="center"><sub>AI proposes, people decide.</sub></p>
