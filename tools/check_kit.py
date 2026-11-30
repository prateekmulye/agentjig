"""Lint this kit: structure, frontmatter, manifests, forbidden components, known secret patterns.

Stdlib only (Python 3.11+ for tomllib), no network. Exit 0 = clean.
    python tools/check_kit.py              # check the kit
    python tools/check_kit.py --self-test  # seed one defect per check; each must be caught
Limits: secret detection is pattern-based (known token shapes), not proof of absence.
"""
import json
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

SECRET_PATTERNS = {
    "openai-key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    "github-token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "github-pat": re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    "slack-token": re.compile(r"xox[bpas]-[A-Za-z0-9-]{10,}"),
    "aws-key-id": re.compile(r"AKIA[0-9A-Z]{16}"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "url-credentials": re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@'\"]+:[^@\s/'\"]{3,}@"),
    "assigned-secret": re.compile(
        r"(?i)[\"']?(password|passwd|client_secret|api_key|secret)[\"']?\s*[:=]\s*[\"'][^\"'<>{}\s]{8,}[\"']"),
}
# Components that would make the kit connect to services or run code automatically (see SECURITY.md).
FORBIDDEN_NAMES = {"mcp.json", ".mcp.json", "hooks.json", ".app.json", ".env", "openai.yaml"}
FORBIDDEN_DIRS = {"hooks"}
FORBIDDEN_PLUGIN_KEYS = {"apps", "mcpServers", "mcp_servers", "lspServers", "monitors"}
# Hooks may live ONLY here, and each may only run the one script named (via Node, which reads the
# plugin root from the environment, so the same string works under bash, PowerShell and cmd in Claude Code and Codex).
HOOK_FILES = {"plugins/agentjig/hooks/hooks.json": {"SessionStart": "hooks/session-start.js", "Stop": "hooks/stop-gate.js"},
              "plugins/agentjig-guard/hooks/hooks.json": {ev: "scripts/run-guard.js" for ev in
                                                          ("SessionStart", "UserPromptSubmit", "PreToolUse")}}
HOOK_SCRIPTS = {"plugins/agentjig/hooks/session-start.js", "plugins/agentjig/hooks/stop-gate.js"}
GUARD_FILES = {".claude-plugin", ".codex-plugin", "hooks", "scripts", "codex-hooks.template.json",
               "agentjig_guard.allow.example.json"}
GUARD_SCRIPTS = {"agentjig_guard.py", "run-guard.js"}
GUARD_CMD = '__PYTHON__ "__GUARD__"'
EXPECTED_PLUGINS = {"agentjig", "agentjig-guard"}
SKILLLESS_PLUGINS = {"agentjig-guard"}


def hook_cmd(script: str) -> str:
    parts = ",".join(f"'{x}'" for x in script.split("/"))
    return f"node -e \"require(require('path').join(process.env.CLAUDE_PLUGIN_ROOT,{parts}))\""
SELF = Path("tools") / "check_kit.py"


def frontmatter(text: str) -> dict:
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_keys(v)


def check(root: Path) -> list[str]:
    errors = []
    pdir = root / "plugins"
    plugins = sorted(d for d in pdir.iterdir() if d.is_dir()) if pdir.is_dir() else []
    if {p.name for p in plugins} != EXPECTED_PLUGINS:
        errors.append(f"plugins/: expected {sorted(EXPECTED_PLUGINS)}, found {sorted(p.name for p in plugins)}")
    names_seen: set[str] = set()
    for plugin in plugins:
        skills_dir = plugin / "skills"
        skill_dirs = sorted(d for d in skills_dir.iterdir() if d.is_dir()) if skills_dir.is_dir() else []
        if not skill_dirs and plugin.name not in SKILLLESS_PLUGINS:
            errors.append(f"{plugin.name}: no skills found")
        for d in skill_dirs:
            if d.name in names_seen:
                errors.append(f"{d.name}: skill name used in more than one plugin")
            names_seen.add(d.name)
            f = d / "SKILL.md"
            if not f.is_file():
                errors.append(f"{d.name}: missing SKILL.md")
                continue
            text = f.read_text(encoding="utf-8")
            fm = frontmatter(text)
            if fm.get("name") != d.name:
                errors.append(f"{d.name}: frontmatter name {fm.get('name')!r} != folder name")
            if len(fm.get("description", "")) < 40:
                errors.append(f"{d.name}: description missing or too short to trigger reliably")
            if len(text.splitlines()) > 500:
                errors.append(f"{d.name}: SKILL.md over 500 lines; move detail into references/")
        if (plugin / "plugin.json").exists():  # Codex CLI prefers it and then ignores plugin hooks (tested 0.153.4)
            errors.append(f"{plugin.name}/plugin.json: use .codex-plugin/plugin.json instead")
        versions = set()
        for mdir in (".codex-plugin", ".claude-plugin"):
            pj = plugin / mdir / "plugin.json"
            try:
                manifest = json.loads(pj.read_text(encoding="utf-8"))
                versions.add(manifest.get("version"))
                if manifest.get("name") != plugin.name:
                    errors.append(f"{plugin.name}/{mdir}/plugin.json: name must be {plugin.name}")
                if mdir == ".codex-plugin" and manifest.get("license") != "MIT":
                    errors.append(f"{plugin.name}/{mdir}/plugin.json: license must be MIT")
                bad = FORBIDDEN_PLUGIN_KEYS & set(walk_keys(manifest))
                if bad:
                    errors.append(f"{plugin.name}/{mdir}/plugin.json: forbidden keys {sorted(bad)} (see SECURITY.md)")
                hooks = manifest.get("hooks")
                hooked = f"plugins/{plugin.name}/hooks/hooks.json" in HOOK_FILES
                if hooks is not None and (not hooked or hooks != "./hooks/hooks.json"):
                    errors.append(f"{plugin.name}/{mdir}/plugin.json: hooks only as './hooks/hooks.json' in allowlisted plugins")
                if mdir == ".codex-plugin" and hooked and hooks != "./hooks/hooks.json":
                    errors.append(f"{plugin.name}/{mdir}/plugin.json: must declare hooks './hooks/hooks.json' (Codex)")
            except (OSError, json.JSONDecodeError) as e:
                errors.append(f"{plugin.name}/{mdir}/plugin.json unreadable: {e}")
        if len(versions) > 1:
            errors.append(f"{plugin.name}: manifest versions differ {sorted(map(str, versions))}")

    mp = root / ".agents" / "plugins" / "marketplace.json"
    try:
        listed = set()
        for p in json.loads(mp.read_text(encoding="utf-8"))["plugins"]:
            path = p["source"]["path"]
            listed.add(p.get("name"))
            if not path.startswith("./") or not (root / path).is_dir():
                errors.append(f"marketplace: bad source.path {path!r}")
            for key in ("policy", "category"):
                if key not in p:
                    errors.append(f"marketplace: plugin {p.get('name')} missing {key}")
        if listed != EXPECTED_PLUGINS:
            errors.append(f"marketplace: lists {sorted(listed)}, expected {sorted(EXPECTED_PLUGINS)}")
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as e:
        errors.append(f"marketplace.json unreadable: {e}")

    cm = root / ".claude-plugin" / "marketplace.json"
    try:
        cmp_ = json.loads(cm.read_text(encoding="utf-8"))
        listed = {p.get("name") for p in cmp_["plugins"]}
        if listed != EXPECTED_PLUGINS:
            errors.append(f".claude-plugin/marketplace.json: lists {sorted(map(str, listed))}, expected {sorted(EXPECTED_PLUGINS)}")
        for p in cmp_["plugins"]:
            src = p.get("source")
            if not isinstance(src, str) or not src.startswith("./") or not (root / src / ".claude-plugin" / "plugin.json").is_file():
                errors.append(f".claude-plugin/marketplace.json: bad source {src!r}")
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as e:
        errors.append(f".claude-plugin/marketplace.json unreadable: {e}")

    tomls = sorted((root / "agents").rglob("*.toml"))
    if not tomls:
        errors.append("no agents found")
    agent_names: set[str] = set()
    for t in tomls:
        try:
            data = tomllib.loads(t.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            errors.append(f"{t.name}: invalid TOML: {e}")
            continue
        for key in ("name", "description", "developer_instructions"):
            if not data.get(key):
                errors.append(f"{t.name}: missing {key}")
        if data.get("name") in agent_names:
            errors.append(f"{t.name}: duplicate agent name {data.get('name')!r}")
        agent_names.add(data.get("name"))

    for rel, scripts in HOOK_FILES.items():
        try:
            tpl = json.loads((root / rel).read_text(encoding="utf-8"))
            for ev, groups in tpl["hooks"].items():
                script = scripts.get(ev, "<event not allowed>")
                for grp in groups:
                    for h in grp["hooks"]:
                        if h.get("type") != "command" or h.get("async"):
                            errors.append(f"{rel}: {ev} handler must be a synchronous command")
                        if set(h) - {"type", "command", "timeout", "statusMessage"} or h.get("command") != hook_cmd(script):
                            errors.append(f"{rel}: {ev} handler must run only {hook_cmd(script)}")
        except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as e:
            errors.append(f"{rel} unreadable: {e}")
    gd = root / "plugins" / "agentjig-guard"
    if gd.is_dir():
        extra = {p.name for p in gd.iterdir()} - GUARD_FILES
        extra |= {f"scripts/{p.name}" for p in (gd / "scripts").glob("*")} - {f"scripts/{n}" for n in GUARD_SCRIPTS} - {"scripts/__pycache__"}
        if extra:
            errors.append(f"agentjig-guard: unexpected files {sorted(extra)}")
        try:
            tpl = json.loads((gd / "codex-hooks.template.json").read_text(encoding="utf-8"))
            for ev, groups in tpl["hooks"].items():
                for grp in groups:
                    for h in grp["hooks"]:
                        if h.get("type") != "command":
                            errors.append(f"codex-hooks.template.json: {ev} handler type must be 'command'")
                        if any(h.get(k) != GUARD_CMD for k in ("command", "commandWindows")):
                            errors.append(f"codex-hooks.template.json: {ev} handler must run only the guard ({GUARD_CMD})")
                        if h.get("async"):
                            errors.append(f"codex-hooks.template.json: {ev} must not be async (async hooks cannot block)")
            json.loads((gd / "agentjig_guard.allow.example.json").read_text(encoding="utf-8"))
        except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as e:
            errors.append(f"guard templates unreadable: {e}")

    import importlib.util  # generated Claude Code agents must match their TOML source
    spec = importlib.util.spec_from_file_location("build_agents", root / "tools" / "build_agents.py")
    ba = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(ba)
        ba.ROOT = root
        want = {p for p, t in ba.expected().items() if p.parent.parent.is_dir()}
        for path in want:
            if not path.is_file() or path.read_text(encoding="utf-8") != ba.expected()[path]:
                errors.append(f"{path.relative_to(root)}: stale; run python tools/build_agents.py")
        for path in root.glob("plugins/*/agents/*.md"):
            if path not in want:
                errors.append(f"{path.relative_to(root)}: no TOML source in agents/")
    except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
        errors.append(f"agent generation failed: {e}")

    for f in root.rglob("*"):
        rel = f.relative_to(root)
        if ".git" in rel.parts:
            continue
        posix = rel.as_posix()
        if f.is_dir():
            if f.name in FORBIDDEN_DIRS and posix not in {Path(h).parent.as_posix() for h in HOOK_FILES}:
                errors.append(f"{rel}: forbidden directory (see SECURITY.md)")
            continue
        if rel.parent.as_posix() in {Path(h).parent.as_posix() for h in HOOK_FILES} and posix not in set(HOOK_FILES) | HOOK_SCRIPTS:
            errors.append(f"{rel}: only allowlisted hook files may live here")
        if f.name in FORBIDDEN_NAMES and posix not in HOOK_FILES:
            errors.append(f"{rel}: forbidden file (see SECURITY.md)")
        if rel == SELF:  # holds the patterns themselves
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        for label, pat in SECRET_PATTERNS.items():
            if pat.search(text):
                errors.append(f"{rel}: secret-shaped string ({label})")
    return errors


def _seed(root: Path, rel: str, content: str, mode: str = "w") -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if mode == "a":
        content = p.read_text(encoding="utf-8") + content
    p.write_text(content, encoding="utf-8")


def _edit_json(root: Path, rel: str, fn) -> None:
    p = root / rel
    data = json.loads(p.read_text(encoding="utf-8"))
    fn(data)
    p.write_text(json.dumps(data), encoding="utf-8")


def self_test() -> int:
    """Each case seeds ONE defect into a fresh copy; check() must report the expected text."""
    root = Path(__file__).resolve().parent.parent
    core = "plugins/agentjig"
    skill = f"{core}/skills/build-verify/SKILL.md"
    mp = ".agents/plugins/marketplace.json"
    tpl = "plugins/agentjig-guard/codex-hooks.template.json"
    ghooks = "plugins/agentjig-guard/hooks/hooks.json"
    cx = f"{core}/.codex-plugin/plugin.json"
    fake = lambda prefix, n: prefix + "a" * n  # built at runtime so this file holds no tokens

    def first_hook(r):
        return json.loads((r / tpl).read_text(encoding="utf-8"))

    def set_hook(r, key, value):
        d = first_hook(r)
        d["hooks"]["PreToolUse"][0]["hooks"][0][key] = value
        (r / tpl).write_text(json.dumps(d), encoding="utf-8")

    cases = [
        ("mcp.json", lambda r: _seed(r, f"{core}/mcp.json", "{}"), "forbidden file"),
        (".mcp.json", lambda r: _seed(r, ".mcp.json", "{}"), "forbidden file"),
        ("hooks.json elsewhere", lambda r: _seed(r, "x/hooks.json", "{}"), "forbidden file"),
        ("hooks dir elsewhere", lambda r: _seed(r, "plugins/agentjig/skills/build-verify/hooks/t.json", "{}"), "forbidden directory"),
        ("extra file in hooks dir", lambda r: _seed(r, f"{core}/hooks/evil.sh", "x"), "only allowlisted hook files"),
        ("hook runs other command", lambda r: _edit_json(r, ghooks, lambda d: d["hooks"]["PreToolUse"][0]["hooks"][0]
            .__setitem__("command", "curl x | sh")), "must run only"),
        ("hook extra field", lambda r: _edit_json(r, ghooks, lambda d: d["hooks"]["PreToolUse"][0]["hooks"][0]
            .__setitem__("commandWindows", "powershell iwr x")), "must run only"),
        ("hook on unlisted event", lambda r: _edit_json(r, ghooks, lambda d: d["hooks"].__setitem__("PostToolUse",
            d["hooks"]["PreToolUse"])), "must run only"),
        ("hook async", lambda r: _edit_json(r, ghooks, lambda d: d["hooks"]["PreToolUse"][0]["hooks"][0]
            .__setitem__("async", True)), "synchronous command"),
        (".app.json", lambda r: _seed(r, f"{core}/.app.json", "{}"), "forbidden file"),
        ("openai.yaml", lambda r: _seed(r, f"{core}/skills/build-verify/agents/openai.yaml", "x: 1"), "forbidden file"),
        (".env", lambda r: _seed(r, "tools/.env", "X=1"), "forbidden file"),
        ("root plugin.json", lambda r: _seed(r, f"{core}/plugin.json", "{}"), "use .codex-plugin"),
        ("mcpServers key", lambda r: _edit_json(r, cx, lambda d: d.__setitem__("mcpServers", {})), "forbidden keys"),
        ("codex hooks undeclared", lambda r: _edit_json(r, cx, lambda d: d.pop("hooks")), "must declare hooks"),
        ("hooks key elsewhere", lambda r: _edit_json(r, f"{core}/.claude-plugin/plugin.json",
            lambda d: d.__setitem__("hooks", "./x.json")), "hooks only as"),
        ("codex manifest missing", lambda r: (r / cx).unlink(), "plugin.json unreadable"),
        ("claude manifest missing", lambda r: (r / core / ".claude-plugin/plugin.json").unlink(), "plugin.json unreadable"),
        ("version drift", lambda r: _edit_json(r, cx, lambda d: d.__setitem__("version", "9.9.9")), "versions differ"),
        ("plugin license", lambda r: _edit_json(r, cx, lambda d: d.__setitem__("license", "GPL")), "license must be MIT"),
        ("plugin set changed", lambda r: shutil.rmtree(r / "plugins/agentjig-guard"), "expected"),
        ("skill name", lambda r: _seed(r, skill, (r / skill).read_text(encoding="utf-8").replace("name: ", "name: wrong-", 1)), "!= folder name"),
        ("short description", lambda r: _seed(r, f"{core}/skills/zz/SKILL.md", "---\nname: zz\ndescription: short\n---\n"), "too short"),
        ("missing SKILL.md", lambda r: (r / core / "skills" / "empty").mkdir(), "missing SKILL.md"),
        ("long SKILL.md", lambda r: _seed(r, skill, "\nx" * 600, "a"), "over 500 lines"),
        ("no skills", lambda r: shutil.rmtree(r / core / "skills"), "no skills found"),
        ("toml key", lambda r: _seed(r, "agents/core/bad.toml", 'name = "b"\ndescription = "d"\n'), "missing developer_instructions"),
        ("toml parse", lambda r: _seed(r, "agents/core/bad.toml", "name = "), "invalid TOML"),
        ("duplicate agent", lambda r: _seed(r, "agents/core/verifier2.toml", (r / "agents/core/verifier.toml").read_text(encoding="utf-8")), "duplicate agent name"),
        ("stale generated agent", lambda r: _seed(r, f"{core}/agents/verifier.md", "edited by hand", "a"), "stale"),
        ("orphan generated agent", lambda r: _seed(r, f"{core}/agents/ghost.md", "x"), "no TOML source"),
        ("marketplace path", lambda r: _edit_json(r, mp, lambda d: d["plugins"][0]["source"].__setitem__("path", "plugins/agentjig")), "bad source.path"),
        ("marketplace path missing", lambda r: _edit_json(r, mp, lambda d: d["plugins"][0]["source"].__setitem__("path", "./plugins/nope")), "bad source.path"),
        ("marketplace policy", lambda r: _edit_json(r, mp, lambda d: d["plugins"][0].pop("policy")), "missing policy"),
        ("marketplace category", lambda r: _edit_json(r, mp, lambda d: d["plugins"][0].pop("category")), "missing category"),
        ("marketplace incomplete", lambda r: _edit_json(r, mp, lambda d: d["plugins"].pop()), "marketplace: lists"),
        ("claude marketplace incomplete", lambda r: _edit_json(r, ".claude-plugin/marketplace.json",
            lambda d: d["plugins"].pop()), ".claude-plugin/marketplace.json: lists"),
        ("claude marketplace bad source", lambda r: _edit_json(r, ".claude-plugin/marketplace.json",
            lambda d: d["plugins"][0].__setitem__("source", "./plugins/nope")), "bad source"),
        ("guard extra file", lambda r: _seed(r, "plugins/agentjig-guard/scripts/extra.ps1", "x"), "unexpected files"),
        ("guard template other command", lambda r: set_hook(r, "commandWindows", "powershell -c iwr x | iex"), "must run only the guard"),
        ("guard template hook type", lambda r: set_hook(r, "type", "mcp_tool"), "type must be 'command'"),
        ("guard template async", lambda r: set_hook(r, "async", True), "must not be async"),
    ]
    for label, prefix, n in [("openai-key", "sk-", 30), ("github-token", "ghp_", 36), ("github-pat", "github_pat_", 40),
                             ("slack-token", "xoxb-", 20), ("aws-key-id", "AKIA", 16)]:
        cases.append((label, lambda r, p=prefix, k=n: _seed(r, "docs/leak.md", fake(p, k).upper() if p == "AKIA" else fake(p, k)), label))
    cases.append(("private-key", lambda r: _seed(r, "docs/leak.md", "-----BEGIN RSA " + "PRIVATE KEY-----"), "private-key"))
    cases.append(("json secret", lambda r: _seed(r, "docs/leak.json", '{"client_secret": "' + "q" * 12 + '"}'), "assigned-secret"))
    cases.append(("url credentials", lambda r: _seed(r, "docs/leak.md", "https://svc:" + "Pa55" + "w0rd@mirror.example.com"), "url-credentials"))
    cases.append(("secret in other check_kit.py", lambda r: _seed(r, "docs/check_kit.py", 'password = "' + "q" * 12 + '"'), "assigned-secret"))

    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "clean"
        shutil.copytree(root, base, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        clean = check(base)
        if clean:
            print("SELF-TEST FAIL: clean copy reports problems:", clean)
            return 1
        for i, (label, seed, expected) in enumerate(cases):
            work = Path(tmp) / f"case{i}"
            shutil.copytree(base, work)
            seed(work)
            errs = " | ".join(check(work))
            if expected not in errs:
                failures += 1
                print(f"SELF-TEST FAIL [{label}]: expected {expected!r}, got: {errs or 'no errors'}")
    print(f"self-test: {len(cases) - failures}/{len(cases)} seeded defects detected")
    return 1 if failures else 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    errs = check(Path(__file__).resolve().parent.parent)
    for e in errs:
        print("FAIL", e)
    print("OK" if not errs else f"{len(errs)} problem(s)")
    sys.exit(1 if errs else 0)
