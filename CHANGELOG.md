# Changelog

All notable changes. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org/).

## [Unreleased]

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
- Initial private kit: 10 skills, 4 agents, plugin marketplace manifest, M365 + local-compute reference architecture, Gemba and scheduling designs, Windows setup, IT request pack, `install.ps1`, `check_kit.py`.
