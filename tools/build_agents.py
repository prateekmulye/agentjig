"""Generate Claude Code agent files (plugins/<pack>/agents/*.md) from the Codex TOML sources in agents/.

The TOML files are the single source of truth. Run after editing any agent:  python tools/build_agents.py
check_kit.py fails if the generated files are stale.  Stdlib only (Python 3.11+).
"""
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACK_FOR = {"core": "agentjig"}  # editions may add groups, e.g. {"personal": "agentjig-personal"}


def render(data: dict) -> str:
    desc = " ".join(data["description"].split()).replace('"', "'")
    return (f'---\nname: {data["name"]}\ndescription: "{desc}"\n---\n\n'
            "<!-- Generated from agents/*.toml by tools/build_agents.py. Edit the TOML, not this file. -->\n\n"
            + data["developer_instructions"].strip() + "\n")


def expected() -> dict[Path, str]:
    out = {}
    for group, pack in PACK_FOR.items():
        for t in sorted((ROOT / "agents" / group).glob("*.toml")):
            data = tomllib.loads(t.read_text(encoding="utf-8"))
            out[ROOT / "plugins" / pack / "agents" / f"{data['name']}.md"] = render(data)
    return out


def main() -> int:
    files = expected()
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"{len(files)} agent files written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
