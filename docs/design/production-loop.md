# Design: the agentjig production loop

Status: v0.3 built (table below); roadmap after it. Sources for every external claim are in
[`docs/sources.md`](../sources.md) (fetched 2026-11-25).

## The gap

| Tool | What it makes the agent do | Where it stops |
|---|---|---|
| Superpowers | brainstorm, plan, TDD, debug, review, finish the branch | "tests pass, review done" |
| Ponytail | write the least code that works | "minimal and correct" |
| Stop-hook gates (done-gate, doneguard, dod-guard; the pattern Claude Code's best-practices docs describe) | block "done" until tests/lint pass | no record of *what* passed, against *which* files |
| **agentjig** | keep an evidence ledger the host re-checks against the current files, for a gate set fixed by a production profile | a person ships |

The honest claim: **agentjig never accepts an agent's "done". It accepts only evidence it re-checks against the
current files, and it says exactly which doubts are still open and who waived the rest.** It doesn't claim the
code is correct.

## The spine: a defeasible assurance case, checked by the host

Four published ideas, adapted. None is new on its own; we found no coding-agent tool that combines them
(an absence after a search, not a proof).

1. **Eliminative argumentation** (Goodenough, Weinstock & Klein, SEI 2012/2015). Confidence in a claim grows as
   reasons to doubt it ("defeaters") are eliminated. The claim is "feature F is production-ready under profile P".
   Each gate is a defeater to eliminate: *tests fail*, *tests too weak to catch faults*, *requirement untested*,
   *secret committed*, *dependency unpinned*, *no rollback plan*, *not reviewed*. Built: `status` reports
   "n of m doubts eliminated, k accepted by a person, r still active".
2. **Proof-carrying code** (Necula, POPL 1997). The untrusted producer ships evidence; the host checks it cheaply
   against a fixed policy. Here the agent is the producer, the ledger is the evidence, the profile is the policy and
   the Stop hook and `verify` are the checkers. They re-hash files and re-run gates; the gate set comes from the
   profile in code and the summary is recomputed, never read from the seal.
3. **Verifying traces** (Mokhov, Mitchell & Peyton Jones, "Build systems à la carte", ICFP 2018). A stored result
   is valid only while the hashes of its inputs still match. Built: per-gate input digests, so only affected
   evidence goes stale.
4. **Separation of duty** (Clark & Wilson, IEEE S&P 1987) plus the evidence that models favour their own output
   (Huang et al., ICLR 2024; Panickssery, Bowman & Feng 2024). The producer can't certify: review comes from a
   separate context, and only a person can waive a gate (`waive` needs an interactive terminal). ✅

Supporting: mutation testing (DeMillo, Lipton & Sayward 1978; Just et al., FSE 2014) closes the "tests too weak"
doubt ✅. Execution monitors can enforce only "bad thing never happens" properties (Schneider 2000), which is why
the guard blocks actions and the gates judge results ✅.

## What is built (v0.3)

| Mechanism | Command / data | From |
|---|---|---|
| Profiles fix the gate set at intake; changing them needs a person | `init --profile`; `gates.json` is policy | in-toto layouts (default-deny steps); SLSA tracks |
| Gates as named doubts; "n of m eliminated, k accepted, r active" | `status`, `report` | Eliminative argumentation; Assurance 2.0 (arXiv:2405.15800) |
| Per-gate input digests (files read + command + interpreter + policy) → STALE | `evidence.json` `inputs_digest`, `files_digest` | Verifying traces (ICFP 2018); Ekstazi (ISSTA 2015); Bazel action keys |
| Mutant chooser: changed, non-arid lines, one per line, at most 7 × the number of changed files | `mutants` | Google, arXiv:2102.11378 |
| Mutant register; green baseline first; killed = fails after passing; survivors block; no verdict on timeout/127 | `mutate` | Meta ACH, arXiv:2501.12862; Just et al. FSE 2014 |
| Reruns: tests must pass on every run | `"runs": N` | TestGen-LLM, arXiv:2402.09171 |
| Worst-of-N separate-context review | `review*.md`, `"reviewers": N` | SWE-bench Verified labelling; arXiv:2404.13076; Clark–Wilson 1987 |
| Expiring, person-only waivers | `waive --days` (needs a TTY; guard blocks agent calls) | TUF ("never trust an expired file"); Bainbridge 1983 |
| Seal: in-toto Statement v1 on the commit in `refs/notes/agentjig`, chained to the previous seal | `seal` | in-toto (USENIX Sec 2019); git-appraise; Crosby & Wallach 2009 |
| Host re-check: commit, tree, chain, file digests; re-runs deterministic gates and the workflow's test command (mutation is measured fresh by the score) | `verify [sha] --rerun`; CI template | Proof-carrying code (POPL 1997); PatchDiff (full suite, arXiv:2503.15223) |
| Stop hook: blocks "done" after changes while doubts are active; 3-attempt cap | `hook-stop` | Claude Code / Codex Stop hooks; Parasuraman & Riley 1997 (alarm fatigue) |
| STPA-lite threat model: losses → hazards → unsafe control actions (4 types) → mitigation REQ → test, linted | `threat.json` | STPA Handbook (Leveson & Thomas 2018) |
| JUnit XML results must be fresh, non-empty and failure-free (no DTDs parsed) | `"junit": {"tests": path}` | UTBoost (arXiv:2506.09289) |
| Seal carries a verification summary (result, policy, gate list) | `verificationResult`, `policy` | SLSA v1.2 VSA |
| Block and waiver counts per gate, flagging often-waived gates | `stats`, `events.jsonl` | Parasuraman & Riley 1997 |

## Roadmap (next)

| Item | From | Size |
|---|---|---|
| FLAKY-SUSPECT when a failing test didn't execute changed code (needs coverage data) | DeFlaker (ICSE 2018) | M |
| Coverage-aware mutant choice and kill-set deduplication (report raw counts, never a percentage) | Google 2021; Ammann et al. ICST 2014 | M |
| One Statement per gate run referenced from the summary; optional gitsign signature on seals | in-toto; Sigstore gitsign | M |
| Behaviour-preservation gate for refactors (generated tests, parent vs HEAD) | PatchDiff; UTBoost | M |
| Tracker sync: GitHub Issues + sub-issues via `gh`; others only through the user's own connectors | — | M |
| A reproducible benchmark: share of agent "done" claims that had passing evidence | adoption research | M |

Rejected after reading (reasons in the research notes): AlphaCodium and CodeT (generation loops, not gates; CodeT
assumes code and tests are sampled independently), Reflexion (self-feedback isn't an independent oracle), GSN
notation (overhead without gain over JSON doubts), Daikon (multi-language toolchain vs a stdlib core).

## Honest limits

- Gates check that evidence exists and commands succeed, not that the software is correct.
- Pattern gates (secrets, health, runbook words) can be met by thin work; the review gate exists for that, and an
  agent can still write its own review file. A person reading `review.md` is the real check.
- Seals are hash-chained, not signed: CI re-checks them, but anyone who can push notes can rewrite the chain.
- "n of m doubts" counts the doubts a profile names. It is not a probability or a confidence level.
- Hooks are guardrails, not a security boundary. Codex requires each hook to be reviewed and trusted (`/hooks`).
- Not affiliated with Anthropic, OpenAI, or the Superpowers and Ponytail authors.
