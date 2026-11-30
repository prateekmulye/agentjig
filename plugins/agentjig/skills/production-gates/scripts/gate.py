"""agentjig production gates: record evidence that a feature is production-ready, and refuse "done" without it.

Stdlib only, Python 3.11+. State lives in a hidden, git-ignored folder at the repo root: .agentjig/
    python gate.py init "<feature>" --profile service|web-app|cli   # start a feature (adds .agentjig/ to .gitignore)
    python gate.py run [GATE ...]                                   # run gates, record evidence
    python gate.py mutants                                          # suggest mutants on changed lines (Google 2021)
    python gate.py mutate --file F --find OLD --replace NEW   # prove the test suite catches a broken line
    python gate.py status                                           # what passes, what's missing, what's stale
    python gate.py report                                           # markdown evidence table for the PR description
    python gate.py stats                                            # which gates block or get waived most
    python gate.py done                                             # close the feature (only if every gate passes)
    python gate.py seal                                             # after committing: attach the evidence to HEAD as a git note
    python gate.py verify [REV] [--rerun]                           # CI: check the sealed evidence (and re-run the gates)
    python gate.py waive GATE --reason "..."                        # PEOPLE ONLY: needs an interactive terminal
    python gate.py pause | resume                                   # PEOPLE ONLY: stop/start the Stop-hook check
    python gate.py hook-stop                                        # Stop hook (reads the event on stdin)
Design (sources in docs/sources.md):
  - each gate eliminates one named doubt about "production-ready" (eliminative argumentation, SEI 2012/2015);
  - each result records a digest of exactly the inputs it read and goes STALE when they change
    (verifying traces, Mokhov/Mitchell/Peyton Jones 2018);
  - `seal` stores an in-toto Statement on the commit (git note refs/notes/agentjig), hash-chained to the previous
    seal; `verify` re-checks it on the host and never trusts the agent's summary (proof-carrying code, Necula 1997).
Limits: gates check that evidence exists; they don't prove the software is correct. Pattern checks find known shapes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import signal
import re
import shlex
import subprocess
import sys
from pathlib import Path

STATE = ".agentjig"
PROFILES = {
    "cli": ["tests", "mutation", "secrets", "supply-chain", "traceability", "review"],  # lean by default
    "service": ["tests", "mutation", "secrets", "supply-chain", "traceability", "docs", "health", "runbook",
                "threat-model", "review"],
    "web-app": ["tests", "mutation", "secrets", "supply-chain", "traceability", "docs", "health", "runbook",
                "threat-model", "review"],
}
OPTIONAL = ["lint", "typecheck", "audit"]  # required only when a command is configured for them
NOTES_REF = "refs/notes/agentjig"
PREDICATE = "https://github.com/prateekmulye/agentjig/gates/v1"
VERSION = "0.3.0-beta.2"
DOUBTS = {  # the reason to doubt "production-ready" that each gate eliminates
    "tests": "the code does not do what its tests say",
    "mutation": "the tests would not notice a broken line",
    "secrets": "a credential is committed",
    "supply-chain": "a dependency can change underneath the build",
    "traceability": "a requirement has no test",
    "review": "only the author has looked at it",
    "docs": "nobody else can set it up or run it",
    "health": "operators cannot tell whether it is alive",
    "runbook": "nobody knows how to deploy, watch or roll it back",
    "threat-model": "obvious attacks were never considered",
    "lint": "the linter finds problems", "typecheck": "the type checker finds problems",
    "audit": "a dependency has a known vulnerability",
}
MAX_STOP_BLOCKS = 3  # Codex documents no continuation cap; never trap an agent in a loop
SKIP_DIRS = {".git", STATE, "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox", "target",
             ".pytest_cache", ".mypy_cache", ".ruff_cache", "htmlcov", ".nyc_output", "coverage"}
GENERATED = re.compile(r"\.(pyc|pyo)$|(^|/)(\.coverage(\..*)?|coverage\.xml|junit.*\.xml|\.DS_Store)$")


CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".nyc_output", ".tox", STATE, ".git"}


def generated(rel: str) -> bool:
    """Files tools write while running (bytecode, caches, coverage reports): never evidence inputs.
    Tracked files under build/, dist/, target/ and the like ARE inputs: git already leaves out what you ignore."""
    return bool(GENERATED.search(rel)) or any(part in CACHE_DIRS for part in rel.split("/")[:-1])
SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|"
                    r"xox[bpas]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                    r"\b[a-z][a-z0-9+.-]*://[^/\s:@'\"]+:[^@\s/'\"]{3,}@)")
LOCKFILES = {"package.json": ["package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock"],
             "pyproject.toml": ["uv.lock", "poetry.lock", "pdm.lock", "requirements.txt", "requirements.lock"],
             "go.mod": ["go.sum"], "Cargo.toml": ["Cargo.lock"], "Gemfile": ["Gemfile.lock"],
             "composer.json": ["composer.lock"], "pom.xml": [], "build.gradle": ["gradle.lockfile"]}
DOC_NAME = re.compile(r"[A-Za-z0-9_-]+\.md|threat\.json")  # feature documents a seal may carry: no paths
REVIEW_FILE = re.compile(r"review[A-Za-z0-9_-]*\.md")
TEST_FILE = re.compile(r"(^|/)(tests?|spec|__tests__|fixtures?|testdata)/|(_test|\.test|\.spec|_spec)\.[a-z]+$|"
                       r"(^|/)test_[^/]+$|(^|/)conftest\.py$|(^|/)(setupTests|jest\.setup|vitest\.setup)\.[jt]sx?$")
HEALTH = re.compile(r"""["'/](health|healthz|readyz|livez|ready|readiness|liveness)["'/]""", re.I)
TEXT_SUFFIX = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".cs", ".md",
               ".json", ".yaml", ".yml", ".toml", ".env", ".ini", ".cfg", ".sh", ".ps1", ".sql", ".tf", ".txt", ""}


# ---------------- repo + state ----------------
def repo_root(start: Path) -> Path:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True,
                             timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return start


def is_git(root: Path) -> bool:
    return (root / ".git").exists()


def ensure_gitignored(root: Path) -> bool:
    """Add .agentjig/ to .gitignore (creating it) when the folder is a git repo. Returns True if the file changed."""
    if not is_git(root):
        return False
    gi = root / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.exists() else ""
    if any(line.strip().rstrip("/") in (STATE, "/" + STATE) for line in text.splitlines()):
        return False
    sep = "" if not text or text.endswith("\n") else "\n"
    gi.write_text(text + sep + "# agentjig local working state (plans, evidence)\n/.agentjig/\n", encoding="utf-8")
    return True


def state_dir(root: Path) -> Path:
    return root / STATE


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def active(root: Path) -> dict | None:
    a = load(state_dir(root) / "active.json", None)
    return a if isinstance(a, dict) and a.get("feature") else None


def slug(feature: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", feature.lower()).strip("-")


def feature_dir(root: Path, feature: str) -> Path:
    return state_dir(root) / "features" / (slug(feature) or "unnamed")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---------------- fingerprint ----------------
def project_files(root: Path) -> list[str]:
    if is_git(root):
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root, capture_output=True,
                             timeout=60)
        if out.returncode == 0:
            files = [f for f in out.stdout.decode("utf-8", "replace").split("\0") if f]
            return sorted(f for f in files if not generated(f) and (root / f).is_file())
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        found += [Path(dirpath, n).relative_to(root).as_posix() for n in filenames]
    return sorted(f for f in found if not generated(f) and (root / f).is_file())


def fingerprint(root: Path) -> str:
    h = hashlib.sha256()
    docs = [p.relative_to(root).as_posix() for p in sorted((state_dir(root) / "features").glob("*/*.md"))]
    for rel in project_files(root) + docs:
        try:
            h.update(rel.encode() + b"\0" + hashlib.sha256((root / rel).read_bytes()).digest())
        except OSError:
            h.update(rel.encode() + b"\0missing")
    return h.hexdigest()[:16]


# ---------------- gates ----------------
VERIFYING = [False]  # set by `verify`: repo files, including any committed policy, are PR content there


def config(root: Path) -> dict:
    if VERIFYING[0]:
        return {}
    cfg = load(state_dir(root) / "gates.json", {})
    return cfg if isinstance(cfg, dict) else {}


def cfg_int(root: Path, key: str, default: int, lo: int = 1, hi: int = 100_000) -> int:
    raw = config(root).get(key, default)
    try:
        return min(hi, max(lo, int(raw)))
    except (TypeError, ValueError, OverflowError):
        print(f"agentjig: gates.json '{key}' must be a number; using {default}", file=sys.stderr)
        return default


def detect_tests(root: Path) -> str | None:
    pkg = load(root / "package.json", {})
    if isinstance(pkg, dict) and (pkg.get("scripts") or {}).get("test"):
        return "npm test"
    if (root / "pyproject.toml").exists() or (root / "pytest.ini").exists() or (root / "tests").is_dir():
        return "python -m pytest -q"
    if (root / "go.mod").exists():
        return "go test ./..."
    if (root / "Cargo.toml").exists():
        return "cargo test"
    return None


def run_cmd(cmd: str, root: Path, timeout: int = 1800, env: dict | None = None, capture: bool = True) -> tuple[int, str]:
    """Run a shell command; on timeout or interrupt, kill its whole process tree (a shell's child would
    otherwise keep running and, on Windows, keep the output pipe open so the call never returns)."""
    sink = subprocess.PIPE if capture else subprocess.DEVNULL
    p = subprocess.Popen(cmd, shell=True, cwd=root, stdout=sink, stderr=subprocess.STDOUT if capture else sink,
                         text=True, env=env, start_new_session=os.name != "nt",
                         creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, out or ""
    except BaseException as e:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        else:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
        try:
            p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            pass
        if isinstance(e, subprocess.TimeoutExpired):
            return 124, f"timed out after {timeout}s"
        raise


def text_files(root: Path, any_text: bool = False):
    """Project text files. any_text=True: every non-ignored file under 2 MB that decodes as UTF-8, whatever its name."""
    rels = project_files(root)
    if any_text and is_git(root):
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root, capture_output=True,
                             timeout=60).stdout.decode("utf-8", "replace")
        rels = sorted(set(rels) | {r for r in out.split("\0") if r and not r.startswith(STATE + "/")})
    for rel in rels:
        p = root / rel
        try:
            if not p.is_file():
                continue
            if any_text:
                if p.stat().st_size >= 20_000_000:
                    yield rel, "\x00TOO-LARGE-TO-SCAN"
                    continue
                raw = p.read_bytes()
                yield rel, raw.decode("utf-8", errors="replace")
                if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or raw.count(b"\x00") > len(raw) // 4:
                    for enc in ("utf-16", "utf-16-le", "utf-16-be"):  # Windows tools often write UTF-16
                        yield rel, raw.decode(enc, errors="replace")
                continue
            if p.stat().st_size >= 2_000_000:
                continue
            elif p.suffix.lower() in TEXT_SUFFIX:
                yield rel, p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue


def commands(root: Path) -> dict:
    c = config(root).get("commands")
    return {k: v for k, v in c.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(c, dict) else {}


def command_for(name: str, root: Path) -> str | None:
    # Commands come from .agentjig/gates.json (people edit it; the guard blocks agent edits) or are detected from
    # project files (e.g. package.json scripts.test, which the agent can edit). Never from gate.py's command line.
    return commands(root).get(name) or (detect_tests(root) if name == "tests" else None)


def gate_command(name: str, root: Path) -> dict:
    cmd = command_for(name, root)
    if not cmd:
        hint = 'set it in .agentjig/gates.json: {"commands": {"tests": "<your test command>"}}'
        return {"status": "FAIL", "detail": f"no {name} command found; {hint}"}
    started = dt.datetime.now().timestamp()
    runs = cfg_int(root, "runs", 1, 1, 20) if name == "tests" else 1
    codes = []
    for _ in range(runs):  # TestGen-LLM: a test that does not pass on every run is flaky
        code, out = run_cmd(cmd, root, timeout=cfg_int(root, "timeout", 1800))
        codes.append(code)
    if len({c == 0 for c in codes}) > 1:
        return {"status": "FAIL", "command": cmd, "exit": codes, "detail": f"FLAKY: exit codes over {runs} runs: {codes}"}
    tail = "\n".join(out.strip().splitlines()[-15:])
    junit = (config(root).get("junit") or {}).get(name) if isinstance(config(root).get("junit"), dict) else None
    if junit and code == 0:
        verdict = read_junit(root / junit, started)
        if verdict:
            return {"status": "FAIL", "command": cmd, "exit": code, "detail": f"{junit}: {verdict}"}
    return {"status": "PASS" if code == 0 else "FAIL", "command": cmd, "exit": code,
            "output_sha256": hashlib.sha256(out.encode()).hexdigest()[:16], "detail": tail[-1500:]}


def read_junit(path: Path, started: float) -> str | None:
    """Return a failure reason, or None if the JUnit XML shows tests that ran (not skipped) and none failed."""
    import xml.etree.ElementTree as ET  # stdlib; DTDs are refused before parsing (no XXE, no entity expansion)
    try:
        if path.stat().st_mtime < started - 1:
            return "report is older than this run (stale or not written)"
        if path.stat().st_size > 50_000_000:
            return "report too large"
        raw = path.read_bytes()
        texts = [raw.decode("utf-8", "ignore")]
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:200]:
            texts += [raw.decode("utf-16", "ignore"), raw.decode("utf-16-le", "ignore"), raw.decode("utf-16-be", "ignore")]
        if any("<!DOCTYPE" in t.upper() or "<!ENTITY" in t.upper() for t in texts):
            return "report contains a DOCTYPE/ENTITY; refusing to parse"
        root_el = ET.fromstring(raw)
    except (OSError, ET.ParseError, ValueError) as e:
        return f"unreadable JUnit report ({type(e).__name__})"

    def num(el, key):
        v = el.get(key)
        if v is None:
            return 0
        n = int(v) if str(v).isdigit() else -1
        if n < 0:
            raise ValueError(f"{key}={v!r}")
        return n
    try:
        suites = [root_el] if root_el.tag == "testsuite" else list(root_el.iter("testsuite"))
        total = sum(num(st, "tests") for st in suites)
        failed = sum(num(st, "failures") + num(st, "errors") for st in suites)
        skipped = sum(num(st, "skipped") + num(st, "disabled") for st in suites)
    except ValueError as e:
        return f"malformed counts in report ({e})"
    cases = list(root_el.iter("testcase"))
    case_failed = sum(1 for c in cases if c.find("failure") is not None or c.find("error") is not None)
    case_skipped = sum(1 for c in cases if c.find("skipped") is not None)
    failed = max(failed, case_failed)
    ran = max(total - skipped, len(cases) - case_skipped)
    if ran <= 0:
        return "report shows no test that actually ran (0 tests, or all skipped)"
    if failed:
        return f"report shows {failed} failing although the command exited 0"
    return None


def gate_secrets(root: Path, fd: Path) -> dict:
    hits, big = [], []
    for rel, text in text_files(root, any_text=True):
        if text == "\x00TOO-LARGE-TO-SCAN":
            big.append(rel)
            continue
        hits += [f"{rel}:{text.count(chr(10), 0, m.start()) + 1}" for m in SECRET.finditer(text)]
    hits = list(dict.fromkeys(hits))
    if big:
        hits.append("too large to scan (over 20 MB): " + ", ".join(big[:5]))
    return {"status": "FAIL" if hits else "PASS",
            "detail": ("secret-shaped strings at " + ", ".join(hits[:20])) if hits else "no known secret shapes found"}


NPM_LOOSE = re.compile(r"^\s*(\*|latest|x|x\.x(\.x)?|>=?.*|\d+\.x(\.x)?|\d+\.\d+\.x|)\s*$", re.I)


def requirements_problems(path: Path, root: Path, depth: int = 0) -> list[str]:
    loose = []
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        spec = re.split(r"\s+#", " " + ln, 1)[0].strip()  # drop comments, keep '#egg=' fragments
        if not spec:
            continue
        if re.match(r"-(r|c)\s+|--(requirement|constraint)[=\s]", spec):
            ref = re.split(r"[=\s]+", spec, 1)[1].strip()
            nested = (path.parent / ref).resolve()
            if depth < 3 and root.resolve() in nested.parents and nested.is_file():
                loose += requirements_problems(nested, root, depth + 1)
            else:
                loose.append(f"{spec} (not checked)")
            continue
        if spec.startswith(("-e ", "--editable")) or "@" in spec.split(";", 1)[0] or "://" in spec:
            if not re.search(r"@[0-9a-f]{40}\b", spec) and "--hash=" not in spec:
                loose.append(spec)
            continue
        if spec.startswith("-"):
            continue  # pip options such as --index-url
        name = spec.split(";", 1)[0].split("--hash", 1)[0].strip()
        if not re.fullmatch(r"[A-Za-z0-9._\-\[\],]+\s*===?\s*[A-Za-z0-9.+!_-]+", name):
            loose.append(name)
    return loose


def gate_supply_chain(root: Path, fd: Path) -> dict:
    """Each manifest has a non-empty lockfile; requirements files pin exactly; npm ranges aren't unbounded."""
    problems = []
    for m, locks in LOCKFILES.items():
        if (root / m).exists() and locks:
            present = [x for x in locks if (root / x).exists()]
            if not present:
                problems.append(f"{m} has no lockfile ({' / '.join(locks)})")
            elif all(not (root / x).read_bytes().strip() for x in present):
                problems.append(f"{m}: lockfile {present[0]} is empty")
    if (root / "requirements.txt").exists():
        loose = requirements_problems(root / "requirements.txt", root)
        if loose:
            problems.append("requirements not pinned exactly: " + ", ".join(loose[:8]))
    pkg = load(root / "package.json", {})
    if isinstance(pkg, dict):
        wild = []
        for sect in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            deps = pkg.get(sect)
            if isinstance(deps, dict):
                wild += [f"{k}@{v}" for k, v in deps.items() if isinstance(v, str) and NPM_LOOSE.match(v)]
        if wild:
            problems.append("package.json has unbounded versions: " + ", ".join(wild[:8]))
    return {"status": "FAIL" if problems else "PASS",
            "detail": "; ".join(problems) or "lockfiles present; requirements.txt and package.json ranges checked"}


def gate_traceability(root: Path, fd: Path) -> dict:
    req_file = fd / "requirements.md"
    reqs = sorted(set(re.findall(r"\bREQ-\d+\b", req_file.read_text(encoding="utf-8"))) if req_file.exists() else [])
    if not reqs:
        return {"status": "FAIL", "detail": f"no REQ-<n> ids in {label(req_file, root, fd)}; write the requirements first"}
    tests = "\n".join(t for rel, t in text_files(root) if TEST_FILE.search(rel))
    untested = [r for r in reqs if not re.search(rf"\b{r}\b", tests)]
    return {"status": "FAIL" if untested else "PASS",
            "detail": (f"no test mentions {', '.join(untested)}" if untested else f"{len(reqs)} REQs each named in a test")}


def gate_docs(root: Path, fd: Path) -> dict:
    readme = next((p for p in (root / "README.md", root / "README.rst", root / "README") if p.exists()), None)
    if not readme:
        return {"status": "FAIL", "detail": "no README"}
    text = readme.read_text(encoding="utf-8", errors="replace").lower()
    lacking = [w for w, pat in (("install/setup", r"install|setup|getting started"), ("run/usage", r"\brun\b|usage"),
                                ("configuration", r"config|environment variable|\.env"))
               if not re.search(pat, text)]
    return {"status": "FAIL" if lacking else "PASS",
            "detail": ("README lacks: " + ", ".join(lacking)) if lacking else "README covers setup, usage, configuration"}


def label(path: Path, root: Path, fd: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return f"{fd.name}/{path.name}" if path.parent == fd else path.name


def first_doc(root: Path, fd: Path, names: list[str]) -> Path | None:
    for base in (fd, root, root / "docs"):
        for n in names:
            if (base / n).is_file():
                return base / n
    return None


def gate_runbook(root: Path, fd: Path) -> dict:
    p = first_doc(root, fd, ["runbook.md", "RUNBOOK.md", "operations.md"])
    if not p:
        return {"status": "FAIL", "detail": "no runbook.md (feature folder, repo root or docs/)"}
    text = p.read_text(encoding="utf-8", errors="replace").lower()
    lacking = [w for w in ("rollback", "deploy", "monitor") if w not in text]
    return {"status": "FAIL" if lacking else "PASS",
            "detail": f"{label(p, root, fd)} lacks: {', '.join(lacking)}" if lacking else f"{label(p, root, fd)} ok"}


UCA_TYPES = {"not_provided", "provided", "wrong_timing", "wrong_duration"}  # STPA's four unsafe-control-action types


def lint_threat_json(data, root: Path, fd: Path) -> list[str]:
    try:
        return _lint_threat(data, root, fd)
    except (TypeError, AttributeError, ValueError) as e:
        return [f"threat.json is malformed ({type(e).__name__})"]


def _lint_threat(data, root: Path, fd: Path) -> list[str]:
    """STPA-lite: losses <- hazards <- unsafe control actions -> mitigation -> REQ -> test."""
    if not isinstance(data, dict):
        return ["threat.json must be an object with losses, hazards, ucas"]
    problems = []
    entries = {k: data.get(k) or [] for k in ("losses", "hazards", "ucas")}
    for k, v in entries.items():
        if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
            return [f"'{k}' must be a list of objects"]
        ids = [x.get("id") for x in v]
        if any(not isinstance(i, str) or not i.strip() for i in ids):
            problems.append(f"every entry in '{k}' needs a string id")
        dup = {i for i in ids if isinstance(i, str) and ids.count(i) > 1}
        if dup:
            problems.append(f"duplicate ids in '{k}': {', '.join(sorted(dup))}")
    losses = {x["id"] for x in entries["losses"] if isinstance(x.get("id"), str) and str(x.get("text") or "").strip()}
    hazards, ucas = entries["hazards"], entries["ucas"]
    if not losses:
        problems.append("no losses (what must not happen to users, money, data)")
    if not hazards:
        problems.append("no hazards")
    hazard_ids = set()
    for h in hazards:
        links = h.get("losses")
        if isinstance(h.get("id"), str):
            hazard_ids.add(h["id"])
        if not str(h.get("text") or "").strip() or not isinstance(links, list) or not links \
                or not all(isinstance(x, str) and x in losses for x in links):
            problems.append(f"hazard {h.get('id')}: needs text and must link only to known losses")
    req_text = (fd / "requirements.md").read_text(encoding="utf-8") if (fd / "requirements.md").exists() else ""
    tests = "\n".join(t for rel, t in text_files(root) if TEST_FILE.search(rel))
    covered = set()
    for u in ucas:
        uid = u.get("id")
        links = u.get("hazards")
        if not isinstance(links, list) or not links or not all(isinstance(x, str) and x in hazard_ids for x in links):
            problems.append(f"{uid}: must link to known hazards")
        else:
            covered |= set(links)
        if u.get("type") not in UCA_TYPES:
            problems.append(f"{uid}: type must be one of {sorted(UCA_TYPES)}")
        if not str(u.get("action") or "").strip() or not str(u.get("context") or "").strip():
            problems.append(f"{uid}: needs an action and the context in which it is unsafe")
        mit = u.get("mitigation") if isinstance(u.get("mitigation"), dict) else {}
        req = mit.get("req")
        if not str(mit.get("text") or "").strip():
            problems.append(f"{uid}: mitigation needs text")
        if not isinstance(req, str) or not re.fullmatch(r"REQ-\d+", req):
            problems.append(f"{uid}: mitigation needs a REQ id")
        elif not re.search(rf"\b{req}\b", req_text):
            problems.append(f"{uid}: {req} is not in requirements.md")
        elif not re.search(rf"\b{req}\b", tests):
            problems.append(f"{uid}: {req} has no test")
    for h in sorted(hazard_ids - covered):
        problems.append(f"hazard {h} has no unsafe control action analysed")
    return problems


def gate_threat_model(root: Path, fd: Path) -> dict:
    tj = fd / "threat.json"
    if tj.exists():
        try:
            data = json.loads(tj.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            return {"status": "FAIL", "detail": f"threat.json is not valid JSON: {e}"}
        problems = lint_threat_json(data, root, fd)
        n = len(data.get("ucas") or []) if isinstance(data, dict) and isinstance(data.get("ucas"), list) else 0
        return {"status": "FAIL" if problems else "PASS",
                "detail": "; ".join(problems[:8]) if problems else f"STPA: {n} unsafe control actions, each mitigated by a tested REQ"}
    p = first_doc(root, fd, ["threat-model.md", "THREAT_MODEL.md", "security.md"])
    if not p:
        return {"status": "FAIL", "detail": "no threat-model.md (feature folder, repo root or docs/)"}
    text = p.read_text(encoding="utf-8", errors="replace").lower()
    lacking = [w for w in ("asset", "threat", "mitigation") if w not in text]
    return {"status": "FAIL" if lacking else "PASS",
            "detail": f"{label(p, root, fd)} lacks: {', '.join(lacking)}" if lacking else f"{label(p, root, fd)} ok"}


def gate_health(root: Path, fd: Path) -> dict:
    hits = [rel for rel, t in text_files(root) if not TEST_FILE.search(rel) and Path(rel).suffix not in (".md", ".txt")
            and HEALTH.search(t)]
    return {"status": "PASS" if hits else "FAIL",
            "detail": f"health/readiness endpoint in {hits[0]}" if hits else "no health or readiness endpoint found"}


VERDICT_LINE = re.compile(r"(?im)^\W*verdict\b.*$")
VERDICT = re.compile(r"(?i)^\W*verdict\W*(PASS|FAIL)\W*$")


def review_verdicts(fd: Path) -> dict[str, str]:
    """One verdict per distinct review file: its last verdict line; unparseable or missing counts as FAIL."""
    out, seen = {}, set()
    for p in sorted(x for x in fd.glob("review*.md") if REVIEW_FILE.fullmatch(x.name)):
        text = p.read_text(encoding="utf-8", errors="replace")
        body = re.sub(r"\s+", " ", text).strip()
        if body in seen:
            continue  # a copy is not a second reviewer
        seen.add(body)
        lines = VERDICT_LINE.findall(text)
        m = VERDICT.match(lines[-1].strip()) if lines else None
        out[p.name] = m.group(1).upper() if m else "FAIL (no parseable 'VERDICT: PASS|FAIL' line)"
    return out


def gate_review(root: Path, fd: Path, need: int | None = None) -> dict:
    """Worst reviewer wins (no majority vote); every reviewer file must carry a parseable verdict."""
    verdicts = review_verdicts(fd)
    need = need or cfg_int(root, "reviewers", 1, 1, 9)
    if len(verdicts) < need:
        return {"status": "FAIL", "detail": f"{len(verdicts)} of {need} distinct review(s) in {fd.name}/review*.md; "
                                            "have a separate-context reviewer (the verifier agent) review the diff "
                                            "and requirements, without your transcript"}
    worst = "PASS" if all(v == "PASS" for v in verdicts.values()) else "FAIL"
    return {"status": worst, "detail": "verdicts: " + ", ".join(f"{k} {v}" for k, v in verdicts.items())}


BUILTIN = {"secrets": gate_secrets, "supply-chain": gate_supply_chain, "traceability": gate_traceability,
           "docs": gate_docs, "runbook": gate_runbook, "threat-model": gate_threat_model, "health": gate_health,
           "review": gate_review}


def str_list(v) -> list[str]:
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def required(root: Path, feat: dict) -> list[str]:
    if feat.get("profile") not in PROFILES:
        raise ValueError(f"unknown profile {feat.get('profile')!r} in .agentjig/active.json")
    cmds = commands(root)
    extra = [g for g in OPTIONAL if cmds.get(g)] + str_list(config(root).get("required_extra"))
    skip = set(str_list(config(root).get("not_applicable")))  # recorded, visible decision, e.g. a CLI with no state
    return [g for g in dict.fromkeys(PROFILES[feat["profile"]] + extra) if g not in skip]


def gate_inputs(name: str, root: Path, fd: Path) -> list[tuple[str, Path]]:
    """The files a gate reads, as (stable key, path). Keys don't depend on where .agentjig lives (CI has none)."""
    feature_doc = lambda n: [(f"feature:{n}", fd / n)]
    if name in ("supply-chain", "audit"):
        names = [m for m, locks in LOCKFILES.items() for m in [m, *locks]] + ["requirements.txt"]
        return [(n, root / n) for n in dict.fromkeys(names) if (root / n).exists()]
    if name == "docs":
        return [(n, root / n) for n in ("README.md", "README.rst", "README") if (root / n).exists()]
    if name == "threat-model" and (fd / "threat.json").exists():
        return feature_doc("threat.json") + feature_doc("requirements.md") + [
            (rel, root / rel) for rel in project_files(root) if TEST_FILE.search(rel)]
    if name in ("runbook", "threat-model"):
        names = ["runbook.md", "RUNBOOK.md", "operations.md"] if name == "runbook" else \
                ["threat-model.md", "THREAT_MODEL.md", "security.md"]
        doc = first_doc(root, fd, names)
        if not doc:
            return []
        return feature_doc(doc.name) if doc.parent == fd else [(doc.relative_to(root).as_posix(), doc)]
    files = [(rel, root / rel) for rel in project_files(root)]  # code-wide gates read everything
    if name == "traceability":
        files += feature_doc("requirements.md")
    if name == "review":
        files += [(f"feature:{p.name}", p) for p in sorted(fd.glob("review*.md")) if REVIEW_FILE.fullmatch(p.name)]
    return files


def inputs_digest(name: str, root: Path, fd: Path, memo: dict | None = None, files_only: bool = False) -> str:
    memo = {} if memo is None else memo
    h = hashlib.sha256()
    for key, path in sorted(gate_inputs(name, root, fd)):
        if path not in memo:
            try:
                memo[path] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                memo[path] = "missing"
        h.update(f"{key}\0{memo[path]}\n".encode())
    if files_only:  # what CI can recompute from a clean clone (no local .agentjig policy)
        return h.hexdigest()[:16]
    # Bazel/Nix: the command, the interpreter and the policy are inputs too, not just files
    cmd = command_for("tests" if name == "mutation" else name, root) if name in OPTIONAL + ["tests", "mutation"] else None
    h.update(f"command\0{cmd}\0python\0{sys.version_info[:2]}\0policy\0{policy_digest(root)}".encode())
    return h.hexdigest()[:16]


def policy_digest(root: Path) -> str:
    cfg = config(root)
    return hashlib.sha256(json.dumps({k: cfg.get(k) for k in ("runs", "reviewers", "timeout", "junit", "not_applicable",
                                                             "required_extra", "kill_exit_codes")},
                                     sort_keys=True).encode()).hexdigest()[:12]


def run_gate(name: str, root: Path, fd: Path) -> dict:
    if name == "mutation":
        return {"status": "FAIL", "detail": "record one with: gate.py mutate --file F --find OLD --replace NEW"}
    if name in BUILTIN:
        return BUILTIN[name](root, fd)
    if name == "tests" or command_for(name, root):
        return gate_command(name, root)
    return {"status": "FAIL", "detail": f"unknown gate '{name}' (no built-in check and no command in gates.json)"}


# ---------------- evaluation ----------------
def evaluate(root: Path, feat: dict) -> list[tuple[str, str, str]]:
    """Return [(gate, verdict, detail)] where verdict is PASS, WAIVED, STALE, FAIL or NOT-CHECKED."""
    fd = feature_dir(root, feat["feature"])
    ev = load(fd / "evidence.json", {})
    waivers = load(fd / "waivers.json", {})
    memo: dict = {}
    rows = []
    for g in required(root, feat):
        w = waivers.get(g) if isinstance(waivers, dict) else None
        if waiver_valid(w):  # TUF: never trust an expired (or unbounded) grant
            rows.append((g, "WAIVED", f"by {waivers[g]['by']} until {str(waivers[g].get('expires'))[:10]}: "
                                      f"{waivers[g]['reason']}"))
        elif g not in ev:
            rows.append((g, "NOT-CHECKED", "run: gate.py " + ("mutate --file F --find OLD --replace NEW" if g == "mutation" else "run " + g)))
        elif ev[g]["status"] != "PASS":
            rows.append((g, "FAIL", ev[g].get("detail", "")[-300:]))
        elif ev[g].get("inputs_digest") != inputs_digest(g, root, fd, memo):
            rows.append((g, "STALE", "a file this gate read changed since it passed; run it again"))
        else:
            rows.append((g, "PASS", ev[g].get("detail", "")[-200:]))
    return rows


def blocking(rows) -> list[tuple[str, str, str]]:
    return [r for r in rows if r[1] not in ("PASS", "WAIVED")]


def waiver_valid(w, at: str | None = None) -> bool:
    """A waiver counts only with a parseable, timezone-aware expiry in the future and at most 90 days away."""
    if not isinstance(w, dict) or not isinstance(w.get("expires"), str) or not str(w.get("reason") or "").strip():
        return False
    try:
        exp = dt.datetime.fromisoformat(w["expires"])
    except ValueError:
        return False
    if exp.tzinfo is None:
        return False
    ref = dt.datetime.fromisoformat(at) if at else dt.datetime.now(dt.timezone.utc)
    return ref < exp <= ref + dt.timedelta(days=90, hours=1)


def doubt_summary(rows) -> str:
    """Assurance 2.0: a doubt is retired by evidence, accepted by a person (residual risk), or still active."""
    retired = sum(v == "PASS" for _, v, _ in rows)
    accepted = sum(v == "WAIVED" for _, v, _ in rows)
    active = len(rows) - retired - accepted
    return (f"{retired} of {len(rows)} doubts eliminated" + (f", {accepted} accepted by a person" if accepted else "")
            + (f", {active} still active" if active else "; case closed"))


# ---------------- commands ----------------
def need_active(root: Path) -> dict:
    feat = active(root)
    if not feat:
        sys.exit('agentjig: no active feature. Start one: gate.py init "<feature>" --profile service|web-app|cli')
    return feat


def cmd_init(a, root: Path) -> int:
    if not slug(a.feature):
        sys.exit("agentjig: feature name needs at least one letter or digit")
    current = active(root)
    if current and (slug(current["feature"]) != slug(a.feature) or current["profile"] != a.profile):
        human_only(f"replace active feature '{current['feature']}' ({current['profile']})")
    changed = ensure_gitignored(root)
    feat = {"feature": a.feature, "profile": a.profile, "started": now()}
    save(state_dir(root) / "active.json", feat)
    fd = feature_dir(root, a.feature)
    fd.mkdir(parents=True, exist_ok=True)
    print(f"agentjig: feature '{a.feature}' ({a.profile}) started. State in {fd.relative_to(root)}"
          + (" (added .agentjig/ to .gitignore)" if changed else ""))
    print("Required gates: " + ", ".join(required(root, feat)))
    return 0


def cmd_run(a, root: Path) -> int:
    feat = need_active(root)
    fd = feature_dir(root, feat["feature"])
    ev = load(fd / "evidence.json", {})
    fp, head = fingerprint(root), git_head(root)
    known = set(BUILTIN) | set(OPTIONAL) | {"tests"} | set(commands(root))
    asked = a.gates or [g for g in required(root, feat) if g != "mutation"]
    if "mutation" in asked:
        sys.exit("agentjig: the mutation gate is recorded by `gate.py mutate`, not `run`")
    unknown = [g for g in asked if g not in known]
    if unknown:
        sys.exit(f"agentjig: unknown gate(s) {', '.join(unknown)}; nothing recorded")
    for g in asked:
        res = run_gate(g, root, fd) | {"at": now(), "fingerprint": fp, "git_head": head,
                                       "inputs_digest": inputs_digest(g, root, fd),
                                       "files_digest": inputs_digest(g, root, fd, files_only=True)}
        ev[g] = res
        print(f"{res['status']:5} {g:14} {res.get('detail', '').splitlines()[-1][:110] if res.get('detail') else ''}")
    save(fd / "evidence.json", ev)
    return 0 if all(ev[g]["status"] == "PASS" for g in (a.gates or ev)) else 1


def git_head(root: Path) -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


CRASHY = re.compile(r"\b(import|raise|exit|abort|panic|assert|throw|quit|os\._exit|process\.exit)\b|"
                    r"1\s*/\s*0|None\s*\(")


def mutant_problem(find: str, replace: str) -> str | None:
    """A mutant must change logic. One that crashes on load or on call breaks everything at once and proves nothing."""
    if find == replace:
        return "--replace must change the line"
    if "\n" in replace or "\n" in find:
        return "a mutant changes one line"
    if len(CRASHY.findall(replace)) > len(CRASHY.findall(find)):
        return ("a mutant that adds an import, raise, exit, assert or crash breaks everything at once; mutate the "
                "logic (a comparison, a condition, a return value) instead")
    return None


def run_mutant(target: Path, find: str, replace: str, test: str, root: Path, timeout: int) -> tuple[int | None, str]:
    """Apply one mutant, run the suite, always restore. (None, reason) means no verdict."""
    bad = mutant_problem(find, replace)
    if bad:
        return None, bad
    original = target.read_bytes()
    text = original.decode("utf-8")
    if text.count(find) != 1:
        return None, f"the mutant's text must occur exactly once in {target.name} (found {text.count(find)})"
    mutated = text.replace(find, replace)
    if target.suffix == ".py":
        try:
            compile(mutated, str(target), "exec")
        except SyntaxError as e:  # a mutant that can't even load proves nothing about the tests
            return None, f"the mutant does not compile ({e.msg})"
    try:
        target.write_bytes(mutated.encode("utf-8"))  # bytes keep CRLF line endings
        code, out = run_cmd(test, root, timeout=timeout)
    finally:
        target.write_bytes(original)  # always restore (not on SIGKILL or a host timeout)
    if code in (124, 126, 127):
        return None, f"test command could not run to completion (exit {code})"
    extra_kills = config(root).get("kill_exit_codes")
    kills = {1, 101} | {c for c in (extra_kills if isinstance(extra_kills, list) else []) if isinstance(c, int)}
    if code != 0 and code not in kills:
        return None, (f"the test run ended with exit {code}, which is not a test failure for most runners (pytest "
                      "uses 2-5 for usage and collection errors). If your runner reports failing tests with this "
                      'code, a person can add it to "kill_exit_codes" in gates.json')
    return code, out


def cmd_mutate(a, root: Path) -> int:
    feat = need_active(root)
    fd = feature_dir(root, feat["feature"])
    target = (root / a.file).resolve()
    if root.resolve() not in target.parents or not target.is_file():
        sys.exit(f"agentjig: {a.file} is not a file inside the repo")
    rel = target.relative_to(root.resolve()).as_posix()
    if TEST_FILE.search(rel):
        sys.exit(f"agentjig: {rel} is a test file. Mutate the code under test, not the tests.")
    if target.suffix not in SOURCE:
        sys.exit(f"agentjig: {rel} is not source code ({', '.join(SOURCE)}). Breaking config or build files proves "
                 "nothing about the tests.")
    test = command_for("tests", root)
    if not test:
        sys.exit('agentjig: no test command; set {"commands": {"tests": "..."}} in .agentjig/gates.json')
    timeout = cfg_int(root, "timeout", 1800)  # people set it in gates.json; agents can't shorten it
    original = target.read_bytes()
    text = original.decode("utf-8")
    if text.count(a.find) != 1:
        sys.exit(f"agentjig: --find must match exactly once in {a.file} (found {text.count(a.find)})")
    bad = mutant_problem(a.find, a.replace)
    if bad:
        sys.exit(f"agentjig: {bad}")
    base, base_out = run_cmd(test, root, timeout=timeout)
    if base != 0:  # a red or broken suite "catches" everything: that's an environment failure, not evidence
        sys.exit(f"agentjig: the test suite must pass before mutating (exit {base}); no verdict recorded.\n"
                 + "\n".join(base_out.strip().splitlines()[-8:]))
    code, out = run_mutant(target, a.find, a.replace, test, root, timeout)
    if code is None:
        sys.exit(f"agentjig: {out}; no verdict recorded")
    caught = code != 0  # both ways (Meta ACH): the suite passed on the original and fails on the mutant
    line = text[:text.index(a.find)].count("\n") + 1
    ev = load(fd / "evidence.json", {})
    prior = [m for m in (ev.get("mutation") or {}).get("mutants") or []
             if not (m.get("file") == rel and m.get("find") == a.find and m.get("replace") == a.replace)]
    mutants = prior + [{"file": rel, "line": line, "find": a.find, "replace": a.replace, "killed": caught,
                        "exit": code, "output_sha256": hashlib.sha256(out.encode()).hexdigest()[:16], "at": now()}]
    killed = sum(m["killed"] for m in mutants)
    survivors = [m for m in mutants if not m["killed"]]
    detail = f"{killed} of {len(mutants)} mutants killed" + (
        "; SURVIVED (tests still pass with the code broken): " +
        ", ".join(f"{m['file']}:{m['line']} '{m['find']}' -> '{m['replace']}'" for m in survivors) if survivors else "")
    ev["mutation"] = {"status": "PASS" if killed and not survivors else "FAIL", "command": test, "exit": code,
                      "at": now(), "detail": detail, "mutants": mutants,
                      "output_sha256": hashlib.sha256(out.encode()).hexdigest()[:16],
                      "fingerprint": fingerprint(root), "git_head": git_head(root),
                      "inputs_digest": inputs_digest("mutation", root, fd),
                      "files_digest": inputs_digest("mutation", root, fd, files_only=True)}
    save(fd / "evidence.json", ev)
    print(("KILLED   " if caught else "SURVIVED ") + f"{rel}:{line} '{a.find}' -> '{a.replace}'. Mutation gate: {detail}")
    return 0 if caught else 1


ARID = re.compile(r'^\s*($|#|//|/\*|\*|"{3}|\'{3}|import\b|from\s+\S+\s+import\b|package\b|using\b|'
                  r'(console\.|logger\.|logging\.|log\.|print\(|fmt\.Print|System\.out)|[{}()\[\];,]+$)')
OPERATORS = [(" <= ", " < "), (" >= ", " > "), (" < ", " <= "), (" > ", " >= "), (" == ", " != "), (" != ", " == "),
             (" and ", " or "), (" or ", " and "), (" && ", " || "), (" || ", " && "), (" + ", " - "), (" - ", " + "),
             (" * ", " / "), ("return True", "return False"), ("return False", "return True"), ("not ", "")]
SOURCE = (".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".tsx", ".jsx", ".vue", ".svelte", ".go", ".rs", ".java",
          ".kt", ".scala", ".rb", ".php", ".cs", ".swift", ".dart", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".lua")


def cmd_mutants(a, root: Path) -> int:
    """Suggest mutants on changed, non-arid lines (after Google's 'Practical Mutation Testing at Scale', 2021)."""
    need_active(root)
    if a.base and a.base.startswith("-"):
        sys.exit("agentjig: --base must be a revision, not an option")
    has_head = git(root, "rev-parse", "--verify", "HEAD")[0] == 0
    if a.base:
        base = a.base
    elif has_head:
        pending = git(root, "diff", "--quiet", "HEAD")[0] != 0 or git(root, "ls-files", "--others", "--exclude-standard")[1]
        has_parent = git(root, "rev-parse", "--verify", "HEAD~1")[0] == 0
        base = "HEAD~1" if has_parent and not pending else "HEAD"
    else:
        base = None  # no commits yet: every untracked file counts as changed
    if base:
        code, base = git(root, "rev-parse", "--verify", "--end-of-options", base)
        if code != 0:
            sys.exit("agentjig: --base is not a revision in this repo")
    diff = git(root, "diff", "-U0", "--no-color", base, "--", ".")[1] if base else ""
    untracked = git(root, "ls-files", "--others", "--exclude-standard")[1].split()
    changed: dict[str, set[int]] = {}
    cur = None
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            cur = ln[6:] if ln.startswith("+++ b/") else None
        elif ln.startswith("@@") and cur:
            m = re.search(r"\+(\d+)(?:,(\d+))?", ln)
            start, count = int(m.group(1)), int(m.group(2) or 1)
            changed.setdefault(cur, set()).update(range(start, start + count))
    for f in untracked:
        changed.setdefault(f, set()).update(range(1, 100_000))
    suggestions = []
    for rel, lines in sorted(changed.items()):
        p = root / rel
        if TEST_FILE.search(rel) or generated(rel) or p.suffix not in SOURCE or not p.is_file():
            continue
        try:
            src = p.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        whole = "\n".join(src)
        for n in sorted(lines):
            if n > len(src) or ARID.match(src[n - 1]):
                continue
            body = src[n - 1].strip()
            if whole.count(body) != 1:
                continue  # mutate needs a unique match
            for old, new in OPERATORS:
                if old in body:
                    suggestions.append((rel, n, body, body.replace(old, new, 1)))
                    break  # one mutant per (file, line), as in Google's method
    if not suggestions:
        print("agentjig: no mutable changed lines found (imports, logging, comments and blank lines are skipped).")
        return 1
    cap = 7 * len({x[0] for x in suggestions})  # Google: at most 7 x the number of changed files, overall
    print(f"Mutants on changed lines ({min(cap, len(suggestions))} of {len(suggestions)}). Run each; add a test for "
          "any survivor, then run it again:")
    for rel, n, old, new in suggestions[:cap]:
        print(f"  {rel}:{n}\n    gate.py mutate --file {shlex.quote(rel)} --find {shlex.quote(old)} "
              f"--replace {shlex.quote(new)}")
    return 0


def cmd_status(a, root: Path) -> int:
    feat = need_active(root)
    rows = evaluate(root, feat)
    print(f"agentjig: '{feat['feature']}' ({feat['profile']})" + ("  [Stop check PAUSED]" if paused(root) else ""))
    for g, v, d in rows:
        print(f"  {v:11} {g:14} {d.splitlines()[-1][:100] if d else ''}")
    print(doubt_summary(rows) + ".")
    for g, v, _ in blocking(rows):
        print(f"  open doubt ({v}): {DOUBTS.get(g, g)}")
    bad = blocking(rows)
    print("READY: every required gate passes or is waived." if not bad else f"NOT READY: {len(bad)} gate(s) open.")
    return 0 if not bad else 1


def cmd_report(a, root: Path) -> int:
    feat = need_active(root)
    fd = feature_dir(root, feat["feature"])
    ev = load(fd / "evidence.json", {})
    rows = evaluate(root, feat)
    bad = blocking(rows)
    print(f"### agentjig evidence: {feat['feature']} ({feat['profile']})\n")
    print(f"**{'READY' if not bad else f'NOT READY ({len(bad)} open)'}** at tree `{fingerprint(root)}`, "
          f"HEAD `{git_head(root) or 'n/a'}`\n")
    print(f"{doubt_summary(rows)}.\n")
    print("| Gate | Doubt it eliminates | Verdict | Command | Exit | Output sha256 | Detail |\n|---|---|---|---|---|---|---|")
    for g, v, d in rows:
        e = ev.get(g, {})
        cell = lambda x: str(x if x is not None else "").replace("|", "\\|").replace("\n", " ")[:90]
        print(f"| {g} | {cell(DOUBTS.get(g, g))} | {v} | `{cell(e.get('command'))}` | {cell(e.get('exit'))} | {cell(e.get('output_sha256'))} | "
              f"{cell(d.splitlines()[-1] if d else '')} |")
    print("\n<sub>Generated by agentjig gate.py. Gates check evidence, not correctness.</sub>")
    return 0 if not bad else 1


def cmd_done(a, root: Path) -> int:
    feat = need_active(root)
    bad = blocking(evaluate(root, feat))
    if bad:
        cmd_status(a, root)
        return 1
    fd = feature_dir(root, feat["feature"])
    save(fd / "closed.json", {"closed": now(), "feature": feat, "fingerprint": fingerprint(root), "git_head": git_head(root)})
    (state_dir(root) / "active.json").unlink()
    print(f"agentjig: '{feat['feature']}' closed with all gates passing. Evidence: {fd.relative_to(root)}/evidence.json")
    return 0


def git(root: Path, *args: str, stdin: str | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def last_feature(root: Path) -> dict | None:
    feat = active(root)
    if feat:
        return feat
    closed = [load(c, {}) for c in (state_dir(root) / "features").glob("*/closed.json")]
    closed = [c for c in closed if isinstance(c.get("feature"), dict)]
    return max(closed, key=lambda c: c.get("closed", ""))["feature"] if closed else None


def note_on(root: Path, rev: str) -> str | None:
    code, out = git(root, "notes", f"--ref={NOTES_REF}", "show", rev)
    return out if code == 0 and out else None


def previous_seal(root: Path, rev: str) -> dict | None:
    """Nearest strict ancestor of rev carrying a seal: the hash chain's previous link."""
    code, out = git(root, "rev-list", "--max-count=1000", f"{rev}^@") if rev else (1, "")
    for c in (out.split() if code == 0 else []):
        note = note_on(root, c)
        if note:
            return {"commit": c, "sha256": hashlib.sha256(note.encode()).hexdigest()}
    return None


def dirty_files(root: Path) -> list[str]:
    # no optional index lock: a signal that stops this read must not leave .git/index.lock behind
    code, out = git(root, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all")
    if code != 0:  # fail closed: an old git that rejects the option must not read as "clean"
        sys.exit(f"agentjig: git status failed: {out[:300]}")
    return [ln for ln in out.splitlines() if ln and not generated(ln[3:].strip('"'))]


def cmd_seal(a, root: Path) -> int:
    if not is_git(root) or git(root, "rev-parse", "--verify", "HEAD")[0] != 0:
        sys.exit("agentjig: seal needs a git repo with at least one commit")
    feat = last_feature(root)
    if not feat:
        sys.exit("agentjig: nothing to seal: no active or closed feature")
    dirty = dirty_files(root)
    if dirty:
        sys.exit("agentjig: commit first. A seal binds evidence to one commit, and these files differ from HEAD:\n" + "\n".join(dirty))
    rows = evaluate(root, feat)
    if blocking(rows):
        print(f"agentjig: not sealing; {doubt_summary(rows)}.")
        return 1
    fd = feature_dir(root, feat["feature"])
    ev, waivers = load(fd / "evidence.json", {}), load(fd / "waivers.json", {})
    head, tree = git(root, "rev-parse", "HEAD")[1], git(root, "rev-parse", "HEAD^{tree}")[1]
    docs = {}
    for doc in sorted([*fd.glob("*.md"), fd / "threat.json"]):
        try:
            docs[doc.name] = doc.read_bytes().decode("utf-8")  # exact text: CRLF and length preserved
        except (OSError, UnicodeDecodeError):
            continue
    statement = {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [{"name": "git-commit", "digest": {"gitCommit": head, "gitTree": tree}}],
        "predicateType": PREDICATE,
        "predicate": {
            "tool": f"agentjig gate.py {VERSION}", "sealed_at": now(), "feature": feat["feature"],
            "profile": feat["profile"], "verdict": "READY", "summary": doubt_summary(rows),
            "verificationResult": "PASSED", "policy": {"profile": feat["profile"], "gates": [g for g, _, _ in rows],
                                                       "digest": policy_digest(root)},
            "gates": {g: {"verdict": v, "doubt": DOUBTS.get(g, g),
                          **{k: ev.get(g, {}).get(k) for k in ("command", "exit", "output_sha256", "inputs_digest", "files_digest",
                                                    "at", "detail", "mutants")}}
                      for g, v, _ in rows} | {g: {"verdict": "NOT-APPLICABLE", "doubt": DOUBTS.get(g, g)}
                                               for g in set(PROFILES[feat["profile"]]) - {g for g, _, _ in rows}},
            "waivers": waivers, "documents": docs, "previous": previous_seal(root, head),
            "not_applicable": sorted(set(PROFILES[feat["profile"]]) - {g for g, _, _ in rows}),
        },
    }
    body = json.dumps(statement, indent=2, sort_keys=True)
    r = subprocess.run(["git", "notes", f"--ref={NOTES_REF}", "add", "-f", "-F", "-", "HEAD"], cwd=root, input=body,
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        sys.exit("agentjig: git notes failed: " + (r.stderr or r.stdout).strip())
    print(f"agentjig: sealed '{feat['feature']}' on {head[:12]} ({doubt_summary(rows)}). "
          f"Share it with your branch: git push origin {NOTES_REF}")
    return 0


# defined near the top: DOC_NAME


def chain_problems(root: Path, rev: str) -> list[str]:
    """Walk every seal from rev back: each must name, by hash, the seal before it."""
    problems, c, seen = [], rev, 0
    while c and seen < 1000:
        seen += 1
        note = note_on(root, c)
        expected = previous_seal(root, c)
        try:
            claimed = json.loads(note)["predicate"].get("previous") if note else None
        except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
            return problems + [f"seal on {c[:12]} is malformed"]
        if note and claimed != expected:
            problems.append(f"hash chain broken at {c[:12]}: an earlier seal was changed, removed or replaced")
        c = expected["commit"] if expected else None
    return problems


def cmd_verify(a, root: Path) -> int:
    try:
        return _verify(a, root)
    except Exception as e:  # noqa: BLE001 - hostile notes must fail closed, never with a traceback
        print(f"  FAIL: could not verify ({type(e).__name__})\nNOT VERIFIED")
        return 1


def _verify(a, root: Path) -> int:
    VERIFYING[0] = True
    """Host-side check of a seal. Trusts nothing in the note it can recompute; the gate set comes from the profile."""
    if a.rev.startswith("-"):
        sys.exit("agentjig: rev must be a commit, not an option")
    code, rev = git(root, "rev-parse", "--verify", "--end-of-options", f"{a.rev}^{{commit}}")
    if code != 0:
        sys.exit(f"agentjig: {a.rev} is not a commit")
    note = note_on(root, rev)
    if not note:
        print(f"FAIL: no agentjig seal on {rev[:12]}. Fetch seals with: git fetch origin {NOTES_REF}:{NOTES_REF}")
        return 1
    st = json.loads(note)
    pred, subj = st["predicate"], st["subject"][0]["digest"]
    gates = pred["gates"]
    if not (isinstance(pred, dict) and isinstance(subj, dict) and isinstance(gates, dict)
            and all(isinstance(r, dict) for r in gates.values())):
        raise TypeError("malformed seal")
    waivers = pred.get("waivers") if isinstance(pred.get("waivers"), dict) else {}
    allowed = {w.strip() for w in (a.allow_waived or "").split(",") if w.strip()}
    problems, rerun_rows = [], []
    if git(root, "rev-parse", "--is-shallow-repository")[1] == "true":
        problems.append("shallow clone: fetch full history (fetch-depth: 0) so the hash chain can be checked")
    if st.get("_type") != "https://in-toto.io/Statement/v1" or st.get("predicateType") != PREDICATE:
        problems.append("not an agentjig in-toto statement")
    if subj.get("gitCommit") != rev:
        problems.append(f"seal names commit {str(subj.get('gitCommit'))[:12]}, not {rev[:12]}")
    if subj.get("gitTree") != git(root, "rev-parse", f"{rev}^{{tree}}")[1]:
        problems.append("seal's tree does not match the commit's tree")
    problems += chain_problems(root, rev)
    profile = pred.get("profile")
    if profile not in PROFILES:
        problems.append(f"unknown profile {profile!r}")
    if a.profile and profile != a.profile:
        problems.append(f"sealed as profile {profile!r}, but this workflow requires {a.profile!r}")
    top = git(root, "ls-tree", "--name-only", rev)[1].splitlines()
    if any(t.strip('"').casefold() == STATE for t in top):  # case-insensitive runners read .AgentJig as .agentjig
        problems.append(f"{STATE}/ is committed at this commit: gate state must not be PR content")
    must = PROFILES.get(profile, [])
    missing = [g for g in must if g not in gates]
    if missing:
        problems.append("seal omits gates its profile requires: " + ", ".join(missing))
    strange = [g for g in gates if g not in set(BUILTIN) | set(OPTIONAL) | {"tests", "mutation"}]
    if strange:
        problems.append("seal lists unknown gates: " + ", ".join(map(str, strange)))
    if pred.get("verdict") != "READY":
        problems.append("seal is not READY")
    for g, r in gates.items():
        v = r.get("verdict")
        if v == "NOT-APPLICABLE":
            if g not in allowed:
                problems.append(f"{g}: marked not applicable; CI accepts that only when the workflow lists it in "
                                "--allow-waived")
        elif v == "WAIVED":
            w = waivers.get(g)
            if not waiver_valid(w):
                problems.append(f"{g}: WAIVED without a current waiver record")
            elif g not in allowed:
                problems.append(f"{g}: waived by {w.get('by')!s}; CI accepts a waiver only when the workflow lists it "
                                "in --allow-waived (a person approves that in code review)")
        elif v != "PASS":
            problems.append(f"{g}: sealed as {v!s}")
    asked = dict(c.split("=", 1) for c in (a.gate_cmds or []) if "=" in c)
    for g in asked:
        if g not in gates:
            problems.append(f"the workflow requires gate '{g}' but the seal doesn't include it")
    if a.rerun:
        if git(root, "rev-parse", "HEAD")[1] != rev or dirty_files(root):
            problems.append("--rerun needs a clean checkout of the sealed commit")
        else:
            problems += rerun_gates(a, root, pred, gates, rerun_rows)
    passed = sum(r.get("verdict") == "PASS" for r in gates.values())
    print(f"agentjig seal on {rev[:12]}: '{pred.get('feature')!s}' ({profile!s}); recomputed: {passed} of "
          f"{len(gates)} gates PASS as sealed" + (", re-checked below" if a.rerun else " (not re-run; use --rerun)"))
    for g, res, d in rerun_rows:
        print(f"  re-check {g:14} {res:14} {d}")
    for prob in problems:
        print("  FAIL: " + prob)
    print("VERIFIED" if not problems else "NOT VERIFIED")
    return 0 if not problems else 1


def rerun_gates(a, root: Path, pred: dict, gates: dict, rows: list) -> list[str]:
    import tempfile
    problems = []
    cmds = dict(c.split("=", 1) for c in (a.gate_cmds or []) if "=" in c)  # from the workflow file, which people review
    with tempfile.TemporaryDirectory() as tmp:
        fd = Path(tmp)
        for name, text in (pred.get("documents") or {}).items():
            if isinstance(name, str) and isinstance(text, str) and DOC_NAME.fullmatch(name):
                (fd / name).write_bytes(text.encode("utf-8"))
        memo: dict = {}
        test_cmd = cmds.get("tests")  # only from the workflow: repo files (package.json, .agentjig/) are PR content
        # Check every gate's inputs before running anything: test runs may write reports that are not PR content.
        digests = {g: inputs_digest(g, root, fd, memo, files_only=True) for g in gates}
        before = untracked_set(root)
        order = sorted(gates, key=lambda g: (g != "tests", g))  # tests first, on the pristine checkout
        for g in order:
            r = gates[g]
            reset_state(root, before)
            if r.get("verdict") in ("WAIVED", "NOT-APPLICABLE"):
                rows.append((g, r["verdict"].lower(), "")); continue
            if digests[g] != r.get("files_digest"):
                problems.append(f"{g}: its inputs at this commit differ from what was checked")
                rows.append((g, "inputs differ", "")); continue
            if g == "review":
                res = gate_review(root, fd, need=1)
            elif g in BUILTIN:
                res = BUILTIN[g](root, fd)
            elif g == "mutation":  # the reliability score re-measures with its own tool-chosen mutants
                rows.append((g, "see score", "measured by score.py in CI")); continue
            else:
                cmd = cmds.get(g)
                if not cmd:
                    problems.append(f"{g}: cannot be re-run here; give the workflow --cmd {g}=<command>")
                    rows.append((g, "not re-run", "")); continue
                started = dt.datetime.now().timestamp()
                res = run_check(g, cmd, root)
                if g == "tests" and res["status"] == "PASS":  # a second clean run must agree (stateful suites)
                    reset_state(root, before)
                    again = run_check(g, cmd, root)
                    if again["status"] != "PASS":
                        res = {"status": "FAIL", "detail": "UNSTABLE: passed once, then " + again["detail"]}
                if g == "tests" and res["status"] == "PASS" and a.junit:  # exit 0 can hide skipped or failing tests
                    verdict = read_junit(root / a.junit, started)
                    if verdict:
                        res = {"status": "FAIL", "detail": f"{a.junit}: {verdict}"}
            reset_state(root, before)
            detail = (res.get("detail") or "").splitlines()
            rows.append((g, res["status"], detail[-1][:80] if detail else ""))
            if res["status"] != "PASS":
                problems.append(f"{g}: sealed PASS but re-check says {res['status']}")
    return problems


def untracked_set(root: Path) -> set[str]:
    out = subprocess.run(["git", "ls-files", "--others", "-z"], cwd=root, capture_output=True, timeout=120)
    return {f for f in out.stdout.decode("utf-8", "replace").split("\0") if f}


def reset_state(root: Path, before: set[str]) -> None:
    """Delete files that earlier re-check runs created, so one run can't leave state that changes the next."""
    for rel in untracked_set(root) - before:
        try:
            (root / rel).unlink()
        except OSError:
            pass


def run_check(name: str, cmd: str, root: Path) -> dict:
    code, out = run_cmd(cmd, root, timeout=1800)
    tail = out.strip().splitlines()
    return {"status": "PASS" if code == 0 else "FAIL", "detail": f"exit {code}: " + (tail[-1] if tail else "")}


def human_only(what: str) -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit(f"agentjig: '{what}' is a human decision. Run it yourself in an interactive terminal.")


def cmd_waive(a, root: Path) -> int:
    human_only("waive")
    feat = need_active(root)
    fd = feature_dir(root, feat["feature"])
    w = load(fd / "waivers.json", {})
    expires = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=a.days)).isoformat(timespec="seconds")
    w[a.gate] = {"by": os.environ.get("USER") or os.environ.get("USERNAME") or "unknown", "reason": a.reason,
                 "at": now(), "expires": expires}
    save(fd / "waivers.json", w)
    log_event(root, "waive", [a.gate])
    print(f"agentjig: {a.gate} waived: {a.reason}")
    return 0


def log_event(root: Path, kind: str, gates: list[str]) -> None:
    try:
        with (state_dir(root) / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": now(), "kind": kind, "gates": gates}) + "\n")
    except OSError:
        pass


def cmd_stats(a, root: Path) -> int:
    """Which gates block most and which get waived: a gate people keep overriding is a false-alarm candidate."""
    counts: dict[str, dict[str, int]] = {}
    path = state_dir(root) / "events.jsonl"
    for line in (path.read_text(encoding="utf-8").splitlines() if path.exists() else []):
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict) or not isinstance(ev.get("gates"), list):
            continue
        kind = ev.get("kind") if ev.get("kind") in ("stop-block", "waive") else None
        if kind is None:
            continue
        for g in (x for x in ev["gates"] if isinstance(x, str)):
            counts.setdefault(g, {"stop-block": 0, "waive": 0})[kind] += 1
    if not counts:
        print("agentjig: no gate events recorded yet")
        return 0
    print(f"{'gate':14} {'blocked':>8} {'waived':>7}")
    for g, c in sorted(counts.items(), key=lambda kv: -kv[1].get("waive", 0)):
        flag = "  <- often waived: is this gate a false alarm here?" if c.get("waive", 0) >= 3 else ""
        print(f"{g:14} {c.get('stop-block', 0):>8} {c.get('waive', 0):>7}{flag}")
    return 0


def paused(root: Path) -> bool:
    return (state_dir(root) / "paused").exists()


def cmd_pause(a, root: Path) -> int:
    human_only("pause")
    state_dir(root).mkdir(exist_ok=True)
    (state_dir(root) / "paused").write_text(now(), encoding="utf-8")
    print("agentjig: Stop-hook check paused. Resume with: gate.py resume")
    return 0


def cmd_resume(a, root: Path) -> int:
    (state_dir(root) / "paused").unlink(missing_ok=True)
    print("agentjig: Stop-hook check active.")
    return 0


def cmd_hook_stop(a, root_unused: Path) -> int:
    """Stop hook for Claude Code and Codex. Always prints JSON (Codex requires it on exit 0), even on bad state."""
    try:
        return _hook_stop()
    except Exception as e:  # noqa: BLE001 - never trap or crash the host over our own state
        print(json.dumps({"systemMessage": f"agentjig gates could not be checked ({type(e).__name__}: {e}). "
                                           "Run gate.py status. Production readiness is NOT confirmed."}))
        return 0


def state_root(start: Path) -> Path:
    """The nearest folder at or above start with an active feature; `cd` into a nested repo doesn't escape it."""
    start = start.resolve()
    for p in [start, *start.parents]:
        if (p / STATE / "active.json").is_file():
            return p
    return repo_root(start)


def _hook_stop() -> int:
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        event = {}
    if not isinstance(event, dict):
        event = {}
    root = state_root(Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()))
    feat = active(root)
    if not feat or paused(root):
        print("{}")
        return 0
    sd = state_dir(root)
    tasks = event.get("background_tasks")
    agents = [t for t in tasks if isinstance(t, dict) and t.get("type") in ("subagent", "agent")] \
        if isinstance(tasks, list) else []
    waits = load(sd / "stop.json", {}).get("deferred", 0)
    if agents and isinstance(waits, int) and waits < MAX_STOP_BLOCKS:
        save(sd / "stop.json", {**load(sd / "stop.json", {}), "deferred": waits + 1})
        print(json.dumps({"systemMessage": f"agentjig: a subagent is still working; gates not judged this turn "
                                           f"({waits + 1}/{MAX_STOP_BLOCKS} deferrals)."}))
        return 0  # e.g. the verifier is still reviewing; only subagents defer, and only a few times
    track = {k: v for k, v in load(sd / "stop.json", {}).items() if k != "deferred"}
    fp = fingerprint(root)
    if track.get("last_fingerprint") == fp and not track.get("blocks"):
        print("{}")  # nothing changed since the last finished turn: let conversation flow
        return 0
    bad = blocking(evaluate(root, feat))
    if not bad:
        save(sd / "stop.json", {"last_fingerprint": fp, "blocks": 0})
        print("{}")
        return 0
    blocks = int(track.get("blocks") or 0) + 1
    if blocks > MAX_STOP_BLOCKS:
        save(sd / "stop.json", {"last_fingerprint": fp, "blocks": 0})
        print(json.dumps({"systemMessage": f"agentjig: '{feat['feature']}' still has {len(bad)} open gate(s) after "
                                           f"{MAX_STOP_BLOCKS} attempts: {', '.join(g for g, _, _ in bad)}. "
                                           "It is NOT production-ready. Run gate.py status."}))
        return 0
    save(sd / "stop.json", {"last_fingerprint": track.get("last_fingerprint"), "blocks": blocks})
    log_event(root, "stop-block", [g for g, _, _ in bad])
    script = Path(__file__).resolve()
    lines = [f"- {g}: {v}. {d.splitlines()[-1][:160] if d else ''}" for g, v, d in bad]
    reason = (f"agentjig: feature '{feat['feature']}' is not production-ready yet ({len(bad)} gate(s) open, "
              f"attempt {blocks}/{MAX_STOP_BLOCKS}):\n" + "\n".join(lines) +
              f"\nFix them, then run: \"{sys.executable}\" \"{script}\" run   (and `mutate` for the mutation gate). "
              "Do not say the work is done until `status` shows READY. If a gate truly doesn't apply, tell the user "
              "why; only they can waive it, in their own terminal.")
    print(json.dumps({"decision": "block", "reason": reason}))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("feature"); p.add_argument("--profile", choices=sorted(PROFILES), required=True)
    p = sub.add_parser("run"); p.add_argument("gates", nargs="*")
    p = sub.add_parser("mutate")
    for k in ("--file", "--find", "--replace"):
        p.add_argument(k, required=True)
    sub.add_parser("status"); sub.add_parser("report"); sub.add_parser("done"); sub.add_parser("pause"); sub.add_parser("resume")
    p = sub.add_parser("waive"); p.add_argument("gate"); p.add_argument("--reason", required=True)
    p.add_argument("--days", type=int, default=30, choices=range(0, 91), metavar="0-90",
                   help="waivers expire (default 30, at most 90 days)")
    sub.add_parser("stats")
    p = sub.add_parser("mutants"); p.add_argument("--base", help="git revision to diff against (default: HEAD or HEAD~1)")
    sub.add_parser("seal")
    p = sub.add_parser("verify"); p.add_argument("rev", nargs="?", default="HEAD"); p.add_argument("--rerun", action="store_true")
    p.add_argument("--cmd", dest="gate_cmds", action="append", metavar="GATE=COMMAND", help="command for a gate in CI (e.g. tests=pytest -q)")
    p.add_argument("--allow-waived", metavar="GATE,GATE", help="waived gates CI may accept (set in the workflow)")
    p.add_argument("--profile", choices=sorted(PROFILES), help="the profile this repo requires (set in the workflow)")
    p.add_argument("--junit", metavar="PATH", help="JUnit XML the tests command writes; checked after the CI re-run")
    sub.add_parser("hook-stop")
    a = ap.parse_args(argv)
    root = repo_root(Path.cwd())
    try:
        return _dispatch(a, root)
    except ValueError as e:
        print(f"agentjig: {e}", file=sys.stderr)
        return 2


def _dispatch(a, root: Path) -> int:
    return {"init": cmd_init, "run": cmd_run, "mutate": cmd_mutate, "status": cmd_status, "report": cmd_report, "done": cmd_done,
            "waive": cmd_waive, "seal": cmd_seal, "mutants": cmd_mutants, "stats": cmd_stats, "verify": cmd_verify, "pause": cmd_pause, "resume": cmd_resume, "hook-stop": cmd_hook_stop}[a.cmd](a, root)


if __name__ == "__main__":
    sys.exit(main())
