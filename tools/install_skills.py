"""Install agentjig skills for any Agent-Skills-compatible coding agent, on any OS.

Python 3.11+ stdlib only. Local copy only: no network. Existing same-name skills are moved to
<parent of skills dir>/.agentjig-backups/<timestamp>/, never deleted. Use --dry-run first.

    python tools/install_skills.py --agent codex             # ~/.agents/skills
    python tools/install_skills.py --agent claude            # ~/.claude/skills
    python tools/install_skills.py --agent copilot           # ~/.copilot/skills (Copilot CLI, VS Code, JetBrains, Visual Studio agent mode)
    python tools/install_skills.py --agent copilot --project PATH   # PATH/.github/skills (also used by Copilot cloud agent)
    python tools/install_skills.py --agent cursor            # ~/.cursor/skills
    python tools/install_skills.py --agent cursor --project PATH    # PATH/.cursor/skills
    python tools/install_skills.py --dest /any/skills/dir    # any other tool that reads SKILL.md folders
    python tools/install_skills.py --agent claude --packs agentjig --dry-run

Paths come from each vendor's docs (see docs/sources.md). If your tool uses a different folder, use --dest.
Codex agents (.toml) and the Codex guard hook are installed by tools/install.ps1 (Windows).
"""
import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ["agentjig"]
USER_PRESETS = {
    "codex": Path.home() / ".agents" / "skills",
    "claude": Path.home() / ".claude" / "skills",
    "copilot": Path.home() / ".copilot" / "skills",
    "cursor": Path.home() / ".cursor" / "skills",
}
PROJECT_PRESETS = {
    "codex": Path(".agents/skills"),
    "claude": Path(".claude/skills"),
    "copilot": Path(".github/skills"),
    "cursor": Path(".cursor/skills"),
}

# ponytail: no Stop-hook wiring for these yet (their hook formats differ); the instruction below is the stand-in.
NO_STOP_HOOK = {"copilot", "cursor"}
NO_STOP_HOOK_NOTE = """
This tool has no agentjig Stop hook, so nothing blocks "done" automatically. Add this to the project's AGENTS.md
(Copilot and Cursor both read it):

  Before you say a task is done, run `python "{gate}" status` and paste its output.
  The task is done only when its output starts with "READY:" ("NOT READY" means gates are open: fix them or say
  which are open)."""


def target_dir(agent: str | None, project: Path | None, dest: Path | None) -> Path:
    if dest:
        return dest
    if project:
        return project / PROJECT_PRESETS[agent]
    if agent in USER_PRESETS:
        return USER_PRESETS[agent]
    raise SystemExit(f"--agent {agent} needs --project PATH (it reads skills from the repository)")


def install(target: Path, packs: list[str], dry: bool) -> list[str]:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    done = []
    for pack in packs:
        src = ROOT / "plugins" / pack / "skills"
        if not src.is_dir():
            raise SystemExit(f"unknown pack: {pack}")
        for skill in sorted(p for p in src.iterdir() if (p / "SKILL.md").is_file()):
            dst = target / skill.name
            if dst.exists():
                # backups live OUTSIDE the skills folder, so agents never load duplicate skills
                bak = target.parent / ".agentjig-backups" / stamp / target.name / skill.name
                print(f"{'would back up' if dry else 'backup'} {dst} -> {bak}")
                if not dry:
                    bak.parent.mkdir(parents=True, exist_ok=True)
                    dst.rename(bak)
            print(f"{'would copy' if dry else 'skill'}  -> {dst}")
            if not dry:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copytree(skill, dst, ignore=shutil.ignore_patterns("__pycache__"))
            done.append(skill.name)
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agent", choices=sorted(set(USER_PRESETS) | set(PROJECT_PRESETS)))
    ap.add_argument("--project", type=Path, help="install into this repository instead of your user profile")
    ap.add_argument("--dest", type=Path, help="explicit skills directory (any Agent-Skills tool)")
    ap.add_argument("--packs", nargs="+", default=PACKS, choices=PACKS)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-probe", action="store_true", help="skip the read-only hardware/model fit report")
    a = ap.parse_args(argv)
    if not (a.agent or a.dest):
        ap.error("pass --agent or --dest")
    target = target_dir(a.agent, a.project, a.dest)
    skills = install(target, a.packs, a.dry_run)
    print(f"\n{len(skills)} skills {'would be ' if a.dry_run else ''}installed in {target}. Start a new agent session to load them.")
    if a.agent in NO_STOP_HOOK:
        print(NO_STOP_HOOK_NOTE.format(gate=target / "production-gates" / "scripts" / "gate.py"))
    if not a.no_probe:
        print("\n--- Local model fit for this machine (read-only; nothing is downloaded) ---")
        sys.path.insert(0, str(ROOT / "plugins" / "agentjig" / "skills" / "local-models" / "scripts"))
        import hw_probe
        hw_probe.main([])
    return 0


if __name__ == "__main__":
    sys.exit(main())
