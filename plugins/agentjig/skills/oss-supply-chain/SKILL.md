---
name: oss-supply-chain
description: Use before adding, upgrading, or approving any open-source package, GitHub Action, container image, VS Code extension, model weights, or tool, and when setting up lockfiles, CI pinning, SBOMs or vulnerability scans. Picks open source that is safe to run inside a company, regulated or not. Pairs with the agentjig guard allowlist.
---

# Open source, securely sourced

Open source is the default here: it's auditable, it has no vendor lock-in, and it's usually already
approved in spirit. But "it's on PyPI/npm/GitHub" is not a security review. Every dependency is
code you run with your permissions on a laptop that holds company data.

## 1. Need it at all? (ponytail)

Stdlib, then an already-approved dependency, then a few lines of your own code, then a new package.
Every new dependency is a permanent maintenance and security cost.

## 2. Selection checklist (record it in `docs/dependencies.md`, one row per dependency)

| Check | Pass when | How |
|---|---|---|
| License | MIT, BSD-2/3, Apache-2.0, ISC, PSF, Zlib. MPL/LGPL need Legal OK. **AGPL, SSPL, BUSL, "non-commercial", or none: reject** | Package metadata *and* the LICENSE file in the repo (they can differ) |
| Provenance | Official repo linked from the registry; the name matches (typosquats: `requets`, `python-dateutils`) | Compare the registry page, repo URL and maintainers |
| Maintenance | A release in the last ~12 months, issues answered, more than one maintainer for critical deps | Repo activity |
| Security posture | No open critical CVEs; a security policy exists; OpenSSF Scorecard reviewed if available | OSV database, `pip-audit`, `npm audit`, Scorecard |
| Install behavior | No install scripts that download things (npm `postinstall`, setup.py network) | Read them; use `npm ci --ignore-scripts` where possible |
| Footprint | Transitive dependency count is acceptable | `uv tree`, `npm ls --all` |
| Freshness | The version chosen has been out **at least 14 days** (cooling-off for compromised releases) | Release date on the registry |

Output an **APPROVAL NEEDED** block (`$enterprise-guardrails`) with these results, and stop there.
A human approves it and adds the package to the guard allowlist
(`agentjig_guard.allow.json`, `packages.pypi` / `packages.npm`).

## 3. Lock and verify

- **Python:** `uv` with a committed `uv.lock` (it records hashes); CI runs `uv sync --frozen`. When exporting for pip: `uv export --format requirements-txt > requirements.txt`, and install with `pip install --require-hashes -r requirements.txt`.
- **Node:** committed `package-lock.json`; CI runs `npm ci --ignore-scripts`; pin an exact version (`--save-exact`) for anything security-relevant.
- **GitHub Actions:** pinned to a **full commit SHA** with the tag in a comment (see `templates/github/.github/workflows/ci.yml`). Dependabot proposes updates after a 14-day cooldown.
- **Containers:** pin by digest (`postgres:16@sha256:...`) once chosen; prefer official images.
- **Models:** pin by SHA-256; keep the license and model card snapshot with the ADR; store in an approved location; load offline.
- **Internal mirror:** if the company has one (Artifactory/Nexus/Azure Artifacts), it's the only source. Configure it in `uv`/`npm` config, never on the command line.

## 4. Scan continuously

| What | Tool (open source unless noted) | When |
|---|---|---|
| Known vulnerabilities | `pip-audit` (Python), `npm audit`, OSV-Scanner | CI on every PR + weekly |
| New-dependency review | GitHub dependency review action (license-dependent) | Every PR |
| Secrets | GitHub push protection (license-dependent) + the agentjig guard + `check_kit`-style patterns | Pre-commit (guard) + server-side |
| SBOM | CycloneDX generators for Python and npm | Every release; attach the SBOM to the GitHub Release |
| Code scanning | CodeQL (license-dependent for private repos), Ruff security rules (`S`) | Every PR |

Each tool is itself a dependency: run it through this checklist before adopting it. Check
licenses and current versions on the day you choose. Don't rely on this table's memory of them.

## 5. Upgrades

Weekly: review Dependabot PRs that are green, past the cooldown, and with changelogs read for
breaking or security notes. Monthly: `pip-audit` / `npm audit` plus removing unused deps. Every
upgrade is a normal PR through CI and the `verifier`.

## Red flags: stop and ask

A new maintainer just took over; a release at an odd hour with an obfuscated diff; an install
script making network calls; a package name one character from a popular one; a README asking
you to `curl | sh`; a dependency that wants admin rights.
