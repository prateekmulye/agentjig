# Work GitHub org setup (you're the org admin)

Your work GitHub org is the **approved home** for both the projects and this kit. It turns
"a personal repo on a work laptop" into "a repo in the company's own GitHub
org", which is a much easier approval. Check first that the org and its settings are within
your company's GitHub enterprise policy. Being admin of the org doesn't override enterprise rules.

## 1. Bring the kit into the org (one-way, personal → work)

```powershell
# on the work laptop
git clone <personal-repo-url> agentjig     # or copy a zip that IT has scanned
cd agentjig
python tools\check_kit.py
python tools\test_guard.py
python tools\test_intake.py
python tools\test_hw_probe.py
gh repo create YOUR-ORG/agentjig --private --source . --remote origin --push
```

From then on, improve the kit **in the org repo**. Codex can use it as a company-hosted marketplace:

```powershell
codex plugin marketplace add YOUR-ORG/agentjig --ref main
```

Never push from the work repo back to the personal one.

## 2. Org settings (Settings → ...), all as checkable items

- [ ] **Authentication:** 2FA required for members
- [ ] **Member privileges:** base permission *No permission* or *Read*; repo creation limited to private/internal; forking of private repos off
- [ ] **Actions → General:** allow only GitHub-authored actions plus a short allowlist (`astral-sh/setup-uv@*`). If the page offers an option to require actions pinned to a full-length commit SHA, turn it on (availability varies; check your settings page)
- [ ] **Actions → Workflow permissions:** default *Read repository contents*; don't allow Actions to create or approve PRs
- [ ] **Code security:** Dependabot alerts + security updates on for all repos; secret scanning + push protection and code scanning where your license includes them (private/internal repos need GitHub's paid security features; check what your enterprise has)
- [ ] **Teams:** `app-maintainers` (you; later a second engineer); for regulated projects, `quality-reviewers` (read + review on `docs/validation/`)
- [ ] **Audit log:** know where it is. It's your evidence that changes went through review

## 3. Every project repo: templates + ruleset

```powershell
# from the project repo root
Copy-Item -Recurse <kit>\templates\github\.github .\ -Force    # CI, Dependabot, PR template, issue forms, CODEOWNERS
Copy-Item <kit>\templates\AGENTS.project.md .\AGENTS.md
```

Then replace `YOUR-ORG` in CODEOWNERS, delete the ecosystems you don't use from
`dependabot.yml`, and delete `codeql.yml` / the dependency-review job if your license doesn't cover them.

Ruleset for the default branch (save as `ruleset.json`, then apply it with `gh api`):

```json
{
  "name": "main-protection",
  "target": "branch",
  "enforcement": "active",
  "conditions": { "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] } },
  "rules": [
    { "type": "deletion" },
    { "type": "non_fast_forward" },
    { "type": "required_linear_history" },
    { "type": "pull_request",
      "parameters": {
        "required_approving_review_count": 0,
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": false,
        "require_last_push_approval": false,
        "required_review_thread_resolution": true } },
    { "type": "required_status_checks",
      "parameters": {
        "strict_required_status_checks_policy": true,
        "required_status_checks": [ { "context": "ci" } ] } }
  ]
}
```

```powershell
gh api -X POST repos/YOUR-ORG/<repo>/rulesets --input ruleset.json
```

- `required_approving_review_count: 0` is deliberate while you're the only engineer: GitHub doesn't count your own approval. The independent review is the `verifier` subagent plus CI, recorded in the PR. **Raise it to 1** and turn on `require_code_owner_review` the day a second engineer or a Quality reviewer joins.
- The status-check name must match the job name exactly (`ci`). Push one PR first so the check exists.
- Field names follow GitHub's REST "rules" docs (checked 2026-11-24). If the API rejects a field, the error names it; compare with the live docs.

## 4. Install the guard and prove it runs

```powershell
.\tools\install.ps1 -Guard
```

That installs the guard for Codex. For Claude Code, install the `agentjig-guard` plugin instead
(its hooks, in `plugins/agentjig-guard/hooks/hooks.json`, run `scripts/run-guard.js`, which runs
`scripts/agentjig_guard.py`). It reads `%USERPROFILE%\.agentjig\guard.allow.json`
and writes the same audit folder as below.

Edit the allowlist (a human edits this, never the agent; repositories cannot widen it). The guard
reads `%USERPROFILE%\.agentjig\guard.allow.json` if it exists; otherwise it reads the copy that
`install.ps1` created next to the guard, `%USERPROFILE%\.codex\hooks\agentjig_guard.allow.json` (installer-based Codex
installs only: the plugin's guard doesn't read that file, so if you use both, keep the policy in `.agentjig`).
Keep only one, so you always know which file is in force:

```json
{ "git_hosts": ["github.com/YOUR-ORG"], "download_hosts": ["your-mirror.example.com"],
  "packages": { "pypi": ["pydantic", "pytest", "ruff"], "npm": [], "winget": [] } }
```

Then in Codex: `/hooks` (CLI) or **Settings → Hooks** (app), review, and **trust** the three agentjig hooks.

**Prove it runs** (don't skip this; an untrusted or mis-quoted hook silently does nothing):

1. Start a new Codex session. The first context should mention "agentjig guard is active".
2. Ask Codex: *run `curl -k https://example.com`*. It must be **blocked** with an "agentjig guard blocked this" reason.
3. Check the audit trail: `Get-Content $HOME\.agentjig\audit\*.jsonl -Tail 3`, which must show a `"deny"` line.

If step 2 runs the command, the guard is not active: check that it's trusted in `/hooks`, and that
`hooks.json` points at a real Python (`py -3` by default).

## 5. The working rhythm in GitHub

- An issue (feature form) is stage 0 of the delivery loop. The `.agentjig/features/<feature>/` folder holds the artifacts. Small PRs are stage 6. A tag plus GitHub Release (made by you) is stage 8.
- Use a GitHub Project board with columns = loop stages. This is your **visible velocity**: count loops completed, PRs merged with verifier PASS, and REQs traced to tests.
- Weekly: merge Dependabot PRs that pass CI (after the cooldown), and review the security alerts.
