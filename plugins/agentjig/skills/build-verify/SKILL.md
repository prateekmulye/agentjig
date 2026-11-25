---
name: build-verify
description: Use for any non-trivial code change (a feature, bug fix, refactor, or anything going to users) to run the plan, target, build, independent-verify, mutate-tests loop. Use when about to say "done", "works", "fixed", or "ready", and before every merge or demo.
---

# Build → verify loop

A model that reviews its own work misses its own mistakes. Verification happens in a
**separate context** (the `verifier` subagent), and a PASS means "could not break it",
not "correct".

## 1. Plan (non-trivial work only)

Write 5–10 lines before code: goal, the verifiable target, files to touch, risks, and what
is explicitly out of scope. If there are two readings of the request, list both and ask.

## 2. Verifiable target first

One of:
- a failing test that will pass when done (preferred);
- a screenshot or mock the UI must match;
- a falsifiable sentence: "Uploading a 12 MB photo on 3G completes in < 30 s or queues offline".

## 3. Build: smallest change that meets the target

- Match the existing style. Don't refactor neighbors.
- No new dependency without `$enterprise-guardrails`.
- Run the tests and the linter. Paste the actual command output, not a summary.

## 4. Verify: spawn `verifier` on the diff

Prompt: *"Spawn the verifier agent. Review `git diff main...HEAD` against this target:
<target>. Do not trust my summary."* Give it the target and the diff, **not your
reasoning**.

## 5. Mutate the tests (the verifier does this; you can too)

Break the implementation on purpose (remove a guard, flip a comparison, return early) and
confirm at least one test fails. If no test fails, the tests don't cover it; add one.
Revert the mutation.

## 6. Report honestly

```
DONE: <what>
Evidence: <test command + result>, <verifier verdict>
Not checked: <what you didn't test and why>
Known limits: <...>
```

## Anti-patterns that have shipped bugs

- Verified a weaker property than claimed ("the endpoint returns 200", claimed as "the upload works").
- Counted an environment failure (proxy, timeout) as a product failure, or the reverse.
- A test asserting against the same constant the code uses. Assert literals.
- A metric with no denominator or sample size.
- A surprising number reported instead of investigated.
