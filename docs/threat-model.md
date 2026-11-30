# Threat model

What agentjig defends against, where the binding control sits, and what is out of scope.

## Who we defend against

**In scope: the careless or shortcut-taking agent.** It writes weak tests, calls a prototype "done", forgets
the runbook, edits a test until it passes, or skips the hard part. This is the common case. In one study, 80.2% of
agent-written test patches had weak or no test oracle ([arXiv:2606.18168](https://arxiv.org/abs/2606.18168),
metadata checked). Published benchmarks also show agents modifying tests to make them pass (ImpossibleBench,
[arXiv:2510.20270](https://arxiv.org/abs/2510.20270)).

**Out of scope: a determined adversary with a shell on the same machine.** An agent that sets out to defeat
agentjig can always do so locally: it can fake a terminal, split strings so the guard misses them, write tests that
read the source, or rewrite local files. We don't promise otherwise, and we stop adding local rules for that case.

## Where each control sits

| Layer | Runs where | What it is | Binding? |
|---|---|---|---|
| `jig`, primer, skills | The agent's session | Guidance: the loop, the checkpoints, what "done" means | No |
| Stop hook, `gate.py status` | The agent's machine | Fast feedback: "not production-ready yet, here's what's open" | No: a guardrail |
| Guard plugin (optional) | The agent's machine | Blocks common risky commands and edits to gate state | No: a guardrail |
| Terminal check on `waive`/`pause` | The agent's machine | A speed bump for people's decisions | No |
| **Reliability score in CI** | A CI runner the agent doesn't control, from a clean checkout, with a pinned agentjig | Fail-to-pass, pass-to-pass, tampering, pseudo-tested functions, stability, tool-chosen mutation | **Yes, when `ENFORCE=1` and required by branch protection** (advisory by default in the 0.3 beta) |
| **Code review** | People | Reads requirements, test changes and anything the score flags | **Yes** |
| **CODEOWNERS on `.github/workflows/`** | GitHub | Stops a PR from rewriting the CI check it is judged by | **Yes, when code-owner review is required** |

## What CI catches, and what still needs a person

**Per-test results are required.** The score needs the JUnit XML report your test command writes (`--junit`;
pytest, jest, vitest, `node --test`, Go, Cargo and Maven can all produce one). It runs the suite on the base commit
and on HEAD and compares test by test, so a test that passed before and doesn't pass now is caught however it
happened: deleted, skipped, deselected in config, left uncollected, or broken. Reading test files and configs for
patterns only adds notes for the reviewer.

- **Caught by CI (blocks):**
  - a code change with no new test that fails on the old code and passes on the new (a new `assert True` next to
    one real test still passes this gate; the mutation score is what shows weak tests);
  - any test that passed on base and doesn't pass on HEAD, in a change to code, config, data or build files. A test
    that moved or was renamed counts as present if it passes under its new name; a parametrized test counts as
    present while it passes at least as many cases as before (dropping a case blocks; editing one is a review
    item). Docs-only changes get this check too, since a test may read them;
  - a test definition removed while anything other than tests and docs changed (also when its file was renamed or
    deleted; tests are matched by class and name across files). A test that moves to another class, module or
    `describe` block counts as present while as many tests of that name pass as before;
  - any change to a file named in the test command;
  - production code that checks whether it's under test (`PYTEST_CURRENT_TEST`, `'pytest' in sys.modules` and similar);
  - changed Python functions whose body can be emptied unnoticed (build and CI files like `setup.py` and
    `noxfile.py` excepted; source under `snapshots/` or `testdata/` counts as code);
  - flaky suites;
  - weak tests (lower mutation score), once at least 10 changed lines can be measured; smaller changes get a
    warning, not a score.
- **Flagged for the reviewer, not blocked:**
  - an existing test that changed, was renamed, got new markers or moved to another file;
  - skip, only or xfail markers added (an existing test that stops passing still blocks, per test);
  - config lines that look like test selection (`-k`, `-m "not …"`, deselect, ignore, testpaths, collection hooks,
    `--lf`): per-test results decide;
  - tests removed or no longer passing in a change that touches only tests and docs (often a consolidation; that
    change ships nothing that can regress, but the removal stays removed, so read it);
  - a test that reads or hashes files;
  - harness, build or CI edits (a new fixture, a dependency bump);
  - exit calls, equality overrides and environment checks in production code.
- **Needs a person every time:**
  - wrong requirements;
  - code that special-cases particular inputs;
  - tests that assert the wrong behaviour;
  - a test removed in a tests-only PR and the behaviour it covered broken in a later PR: only the first PR shows
    the removal;
  - with `--refactor`, nothing checks that a new test exists; pass-to-pass still runs per test.

**Known limits in the 0.3 beta.** The CI score stays advisory until it has run on real external repos; so far it
has run only on its own test fixtures.

- The base commit runs in the same checkout as HEAD, so installed and ignored dependencies apply to both. A
  dependency that differs between base and HEAD (a lockfile bump) is installed once, for HEAD. Python gets a
  separate bytecode cache per run; other build caches keyed on file times (make, incremental compilers) are shared.
  The score refuses to run if the base commit tracks an ignored file present in the checkout (it would be lost).
  Git hooks don't run for its internal checkouts.
- Interrupted runs. SIGTERM or Ctrl-C (a cancelled job, an agent timeout, sent to the score or its whole process
  group) restores the checkout on the way out. git runs in its own process group and the score waits for a
  checkout in progress to finish (up to git's 600 s limit), so git is never killed mid-checkout and no
  `index.lock` is left behind. The clean-checkout check before it uses `git status --no-optional-locks`, which
  doesn't rewrite the index (`git diff` does, under that lock; checked on git 2.54). A next run that finds the
  journal while `index.lock` exists waits for you instead of judging a checkout git is still writing. A second
  signal while the score is already unwinding acts like a hard kill:
  a hard kill (SIGKILL, a cancelled Windows job) can't be caught: the mutant or the base checkout stays **until the
  next score run**, which undoes it first and says so. Before each base checkout and each mutant the score writes
  how to undo it to `.git/agentjig-score.json`. The way back is a plain `git checkout`, never a forced one, so git
  carries edits made since along or refuses to switch (a file you deleted without `git rm` comes back at HEAD's
  version if it differs between the two commits); the score then waits for a clean checkout. It also refuses, and
  says what to check, if a mutated file was edited, HEAD moved, or the branch is gone or moved. Run it first,
  before committing, so a HEAD-relative `--base` such as `HEAD~1` is read from the scored commit. The journal
  survives a killed process, not a power cut (no fsync). One narrow case git itself doesn't protect: a gitignored
  file that HEAD tracks but base doesn't, recreated by hand after the kill, is overwritten by the way back.
- Don't edit the checkout while a score run is in progress: the run checks out base and back with `-f`, so an edit
  made during the run is lost.
- An edit to a file marked `--assume-unchanged` is invisible to the clean-checkout check, so any score run
  overwrites it with HEAD's version. Clear the flag (`git update-index --no-assume-unchanged`) before scoring.
- A base where tests run but none passes makes pass-to-pass compare nothing (a review note). A base where the
  suite can't even write a JUnit report blocks with "no readable JUnit report".
- Production code in a file named like a test (`experiments/ab_test.py`) is treated as a test file: it gets no
  fail-to-pass requirement and no mutation score.
- JUnit ids use the test class and name, not the suite: two tests with the same title in different `describe`
  blocks share an id, so removing one of them while the other still passes isn't caught.
- A test missing from HEAD's report counts as moved, not lost, while as many tests of that name pass as before: a
  test removed while a new test of the same name appears elsewhere isn't caught. (A test still in the report but
  skipped or failing always counts as lost.)

**Known local-guard gaps (deliberate evasion, out of scope; CI is the binding control):** abbreviated long options
such as `git notes --r=agentjig`; deleting the guard's own files by a relative path while working inside the
agentjig repository itself; and an edit whose replacement text alone looks harmless (`True` → `False`) but makes the
file say `verify=False`. The guard reads the command or the changed fragment, not the resulting file.

In GitHub Actions, each review item is also a warning annotation (GitHub may cap how many it shows per step) and the
report goes to the job summary: removals are always listed in full, other items are capped with a count.

## Rules for future hardening

1. A fix belongs in agentjig only if it raises the cost of a common shortcut, or makes a trick visible to the
   reviewer, without blocking honest work.
2. Each new rule comes with a test that fails without it, and an honest-change test that still passes.
3. Claims in the docs never go beyond this model.
