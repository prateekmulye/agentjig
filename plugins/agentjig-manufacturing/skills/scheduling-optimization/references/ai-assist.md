# Where small AI models help a scheduler, and where they don't

**The optimizer is not AI guesswork.** CP-SAT is exact, explainable, and deterministic given its
inputs. Models are added *around* it, only where a decision rule below says so, and always as
suggestions the scheduler confirms.

## Decision rule (apply to every proposed AI feature)

1. Can a rule, lookup, or template do it? → **Do that.** (Most "AI" asks end here.)
2. Is it a **number from history** (run time, changeover minutes, yield, delay risk)? → **Classical ML** (median by group → gradient boosting / quantile regression). It's cheap, CPU-friendly and explainable. No LLM.
3. Is it **messy text → a category or structure** (order remarks, shift-handover notes, the scheduler's free-text requests)? → **Small classifier or small local LLM** with schema-validated output.
4. Ship only if it **beats the step-1/2 baseline on a frozen, date-split test set** (`$vision-ai-local` evaluation rules), and the scheduler finds it useful in shadow mode.
5. A model's output **never becomes a hard constraint** without the scheduler confirming it.

## Candidate uses, ranked by value ÷ risk

| Use | Model type | Input → output | Baseline to beat | Human step |
|---|---|---|---|---|
| Better durations and changeovers | Quantile regression / GBM on run history | product, line, crew, batch size → P50/P90 minutes | Standard times from the routing | Scheduler accepts updated standards per family |
| Order-remark triage | Small text classifier (e.g. a fine-tuned small model or embeddings + logistic regression) | SAP remark text → {rush, material hold, QA hold, customer change, none} | Keyword rules | Flags appear as suggestions on the order |
| What-if from plain language | Small local LLM, JSON-schema output | "Line 3 down Tue 6–14, rush 4711" → `{"blocked":[...],"priority":[...]}` | A form with dropdowns | The scheduler sees the parsed scenario **before** it runs |
| Question routing | Small router (keyword vs fine-tuned classifier) | the scheduler's question → which report/view/function | Keyword router | None. Wrong route = no harm; show alternatives |
| Plain-language summary of a schedule | Template first; small LLM optional to smooth wording | engine's `Why` rows → paragraph | Template text | Scheduler edits before publishing |
| Delay-risk warning | Classifier on history | order features → late-risk score | "Late last time on same line" rule | Warning only |

## Using your own fine-tuned small model (e.g. a router or classifier)

A small fine-tuned router or classifier is a good fit for the **routing** and **remark-triage** rows.
Before using any model at work, including your own:
- Check its license, base model, and training-data terms (the base model's license often governs). Write them in an ADR.
- It must run locally (`127.0.0.1`), with weights pinned by hash and stored in an approved location.
- **Retrain or fine-tune only on company data inside company systems.** The resulting weights are company data: never push them to a personal hub account.
- Evaluate it against the keyword baseline on the company's own held-out examples, and report n and intervals. "Matched the baseline" is an acceptable, honest result. Then ship the baseline.
- Get it through model approval (IT pack item #4).

## Never

- An LLM choosing assignments or sequences (that's the solver's job, with rules the human confirmed).
- A model silently changing standard times, capacities, or rules.
- Scoring individual workers.
- Sending any schedule, order, or workforce data to an external model API.

## Logging (so you can prove value)

For every model suggestion: input hash, model id/version, output, confidence, and the scheduler's
decision (accepted/edited/rejected). The acceptance rate per feature is the metric that
decides whether a model stays.
