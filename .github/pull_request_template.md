## What and why

<!-- One paragraph. Link the issue: Closes #___ -->

## Checks (paste the output)

```
python tools/check_kit.py
python tools/check_kit.py --self-test
python tools/test_guard.py
python tools/test_intake.py
```

- [ ] New behaviour has a test, and I broke the code once to confirm the test fails (mutation check)
- [ ] Guard rule changes include **both** commands that must be blocked and look-alikes that must stay allowed
- [ ] Every external fact I added (product limit, license, version, API) has a source + date in `docs/sources.md`
- [ ] No company data, names, internal hostnames or secrets anywhere in the diff
- [ ] CHANGELOG.md updated under `[Unreleased]`

## Not checked

<!-- What you could not verify (e.g. no Windows machine, no Codex runtime). Silence reads as approval. -->
