# Research basis, claims and licensing

Checked 2026-11-25 against the live sources linked here. **This page is not legal advice.** Where it says a lawyer
should look, that's a real gap, not modesty.

## What the research supports, and what agentjig claims from it

Each line states what the *cited research* found. None of them is a measured result for agentjig.

| Claim in our docs | Source | Status |
|---|---|---|
| Passing tests isn't proof: 29.6% of plausible SWE-bench patches behaved differently from the ground-truth fix ("different" isn't proven wrong) | [arXiv:2503.15223](https://arxiv.org/abs/2503.15223) | Supported |
| Mutant detection correlates with real-fault detection (357 real faults, 5 programs) | [Just et al., FSE 2014](https://homes.cs.washington.edu/~rjust/publ/mutants_real_faults_fse_2014.pdf) | Supported |
| LLM evaluators favour their own generations (shown for GPT-4 and Llama 2) | [arXiv:2404.13076](https://arxiv.org/abs/2404.13076) | Supported, narrow scope |
| LLMs struggle to self-correct without external feedback | [arXiv:2310.01798](https://arxiv.org/abs/2310.01798) | Supported |
| Google mutates only changed code during review, skips arid nodes, caps mutants at 7× the files in the change | [arXiv:2102.11378](https://arxiv.org/abs/2102.11378) | Supported |
| A generated test counts only if it passes on every one of five runs (Meta TestGen-LLM) | [arXiv:2402.09171](https://arxiv.org/abs/2402.09171) | Supported |
| SWE-bench Verified took the highest-severity label across three annotators | [OpenAI](https://openai.com/index/introducing-swe-bench-verified/) | Supported |
| 66% of developers cite AI answers that are "almost right, but not quite" (Stack Overflow 2025) | [survey.stackoverflow.co/2025/ai](https://survey.stackoverflow.co/2025/ai) | Supported |
| A broken log parser mislabelled SWE-bench results (64 Lite, 79 Verified); most of UTBoost's 345 findings come from insufficient tests | [arXiv:2506.09289](https://arxiv.org/abs/2506.09289) | Partly: we cite only the parser finding |

| GPT-5 cheated in 76% of ImpossibleBench's one-off tasks; most Claude-model cheating (over 79% of it) modified test cases | [arXiv:2510.20270](https://arxiv.org/abs/2510.20270) | Supported (a second reader could not locate a read-only-tests reduction figure we had quoted, so we removed it) |
| o3 reward-hacked in 39 of 128 RE-Bench runs (30.4%) | [METR 2025](https://metr.org/blog/2025-06-05-recent-reward-hacking) | Supported |
| SWE-bench keeps a task only if a test goes from fail to pass | [arXiv:2310.06770](https://arxiv.org/abs/2310.06770) | Supported |
| 2,540 of 28,808 methods (9%) were pseudo-tested across 21 projects | [arXiv:1807.05030](https://arxiv.org/abs/1807.05030) | Supported |
| 73% of 357 real faults were coupled to mutants | [Just et al. 2014](https://homes.cs.washington.edu/~mernst/pubs/mutation-effectiveness-fse2014.pdf) | Supported |
| Coverage correlates only low-to-moderately with effectiveness once suite size is controlled | [Inozemtseva & Holmes 2014](https://cs.ubc.ca/~rtholmes/papers/icse_2014_inozemtseva.pdf) | Supported |
| Additive aggregation is fully compensatory; non-compensatory rules aren't | [EU JRC guide](https://knowledge-for-policy.ec.europa.eu/composite-indicators/10-step-guide/step-7-aggregating-indicators_en) | Supported |
| Quantitative confidence techniques "can deliver implausible results" | [NASA TM-2016-219195](https://ntrs.nasa.gov/citations/20160006526) | Supported |

The reliability score combines published signals. We found single-signal tools (mutation on AI-written tests,
weakened-test detection) but no tool that combines them by minimum of lower bounds. That's an absence in five
searches, not proof that none exists.

**What agentjig claims about itself:** it records which commands ran and what they returned. It ties each result to
the exact files it read, and lets CI re-run them before a merge. It does not claim that this makes software correct,
and it has not yet published its own measurements. A reproducible benchmark is on the roadmap.

## Formats and ideas we reuse

| What | Licence / status | What we owe |
|---|---|---|
| in-toto Attestation (Statement v1) | Apache-2.0 | Nothing for implementing the format; credit as a courtesy |
| SLSA v1.2, Verification Summary fields | Community Specification License 1.0 | Nothing for implementations; attribution only if we reproduce spec text (we don't) |
| TUF (waiver expiry idea) | Community Specification License 1.0 | Same as SLSA |
| git notes (as git-appraise uses them) | git-appraise is Apache-2.0; we copy no code | Nothing |
| STPA method | Handbook © Leveson & Thomas, all rights reserved | We use the method and cite it. We don't reproduce handbook text or figures |
| GSN | Site content CC BY 4.0 | Attribution if we reuse GSN material (we don't) |
| Superpowers, Ponytail | MIT; no trademark notices in either repo | Credit by name; we copy no code |
| Claude Code, Codex | Trademarks of Anthropic and OpenAI | Plain-text references only, no logos, and an explicit "not affiliated" line |

## Patents

- **Proof-carrying code**, US 6,128,774 (Necula & Lee). Filed 1997-10-28, subject to the 20-year term, so it
  expired in 2017 by our reading. Its claims also require a formal "safety proof", which agentjig doesn't produce.
  A lawyer should confirm there are no continuations.
- **Mutation testing.** Two US patents surfaced:
  - US 11,119,902 (IBM) covers creating *higher-order* mutants; agentjig makes only single-line mutants.
  - US 11,797,429 (State Farm) covers mutation testing *in parallel threads*; agentjig runs mutants one at a time,
    and keeping it sequential is deliberate.
  Neither patent's claims were read in full.
- **Patent searches couldn't be done.** Google Patents, Justia and Espacenet were unreachable from our environment,
  so nothing was searched for Google's changed-line mutation method, Meta's test filters or Ekstazi-style
  dependency tracking. "None found" means none found in web searches. Before a commercial release, have a patent
  lawyer run a freedom-to-operate search.
