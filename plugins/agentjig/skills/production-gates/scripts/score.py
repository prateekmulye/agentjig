"""agentjig reliability score: deterministic evidence about how well a change's tests hold up when it is broken.

Stdlib only, Python 3.11+. Computed from the code by tools, never from what an agent says.
    python score.py --base <rev> --cmd "tests=<command>" --junit <report.xml> --min 0.6 [--json out.json]

Hard gates (any failure = BLOCKED, no score):
  1 fail-to-pass   a new test fails on the base commit and passes on HEAD, per test     (SWE-bench, ICLR 2024)
  2 pass-to-pass   every test that passed on base still passes on HEAD, per test         (SWE-bench)
  3 no tampering   no test definition removed alongside a non-test change, no edit to a file named in the test
                   command, no "am I under test" checks in production code (ImpossibleBench 2025). Skips,
                   selection-like config, edited tests and tests that read files are listed for the reviewer.
  4 not pseudo-tested  emptying any changed Python function makes a test fail            (Niedermayr 2016; Vera-Perez 2019)
  5 stable         the HEAD suite gives the same result on every run                     (TestGen-LLM 2024; Luo 2014)
Score (only when every gate passes): one-sided Clopper-Pearson lower bound (Bonferroni across bounds) on
  killed / (mutants with a verdict + changed lines that could not be measured)
Mutants are chosen by the tool, one per changed line, spread across files (Petrovic et al. 2021; Just et al. 2014).
Lines it cannot measure (no operator, duplicated, deleted, no verdict) count as not demonstrated, so hiding logic
from the tool lowers the score instead of raising it. Optionally the minimum with held-out tests.
It is how hard the change was tried and how well its tests held, not a probability that the code is correct.
Threat model (docs/threat-model.md): this catches careless and shortcut-taking agents in CI. An agent that controls
both code and tests can still special-case inputs or assert wrong behaviour; code review is the backstop.
"""
from __future__ import annotations

import argparse
import atexit
import ast
import base64
import hashlib
import json
import math
import re
import shlex
import shutil
import os
import signal
import subprocess
import tempfile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate  # noqa: E402  (shared helpers: git, run_cmd, ARID, SOURCE, TEST_FILE, generated, dirty_files, repo_root)

MIN_EVIDENCE = 10
DOC_SUFFIX = {".md", ".rst", ".txt", ".adoc", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf"}
DOC_NAMES = {"LICENSE", "NOTICE", "AUTHORS", "CODEOWNERS", ".gitignore", ".gitattributes"}
MAX_MUTANTS = 50
MAX_FUNCTIONS = 25
TEST_EXTRA = re.compile(r"(^|/|_)tests?\.py$|(^|/)Test\w*\.py$|\w+Tests?\.(java|kt|cs|scala|groovy)$|"
                        r"\.(cy|e2e|test|spec)\.[cm]?[jt]sx?$")
HARNESS = re.compile(r"(^|/)(conftest\.py|\.?pytest\.(ini|toml)|tox\.ini|setup\.cfg|setup\.py|noxfile\.py|pyproject\.toml|"
                     r"\.coveragerc|requirements[\w.-]*\.txt|vite\.config\.[cm]?[jt]s|jest\.config\.json|vitest\.workspace\.[\w.]+|"
                     r"package\.json|Makefile|makefile|GNUmakefile|pom\.xml|build\.gradle(\.kts)?|Cargo\.toml|go\.mod|"
                     r"(jest|vitest|playwright|cypress|karma)\.conf(ig)?\.[cm]?[jt]s|\.mocharc[\w.]*|phpunit\.xml(\.dist)?|"
                     r"\.github/workflows/[^/]+)$|(^|/)(__snapshots__|snapshots|golden|testdata)/|\.snap$")
SKIP_MARKERS = re.compile(r"@[\w.]*skip\w*|\b(?:pytest|unittest|self)\.skip\w*\s*\(|\bskipTest\s*\(|\bSkipTest\b|"
                          r"(?<![a-z])xfail\b|\bmark\.skip(if)?\b|\bimportorskip\b|\b__test__\s*=\s*False\b|"
                          r"\bexpectedFailure\b|\b(?:it|test|describe|context|suite)\.(only|skip|todo)\(|"
                          r"\bx(it|describe|test)\(|@Ignore\b|@Disabled\b|"
                          r"\bt\.Skip\w*\(|#\[ignore\]|import\s+(skip\w*|expectedFailure)\s+as\b")
SELECTION = re.compile(r"deselect|--ignore|collect_ignore|testpaths|python_files|python_functions|python_classes|"
                       r"norecursedirs|pytest_collection_modifyitems|pytest_ignore_collect|testMatch|testRegex|"
                       r"testPathIgnorePatterns|modulePathIgnorePatterns|"
                       r"\b(?:it|test|describe|context|suite)\.only\b|(?<![a-z])xfail(?!_strict)|-k\b|(?<![\w-])-m\s+['\"]?not\b|"
                       r"-p\s+no:|--last-failed|--lf\b|--stepwise|--sw\b|--co\b|--collect-only")
READS_FILES = re.compile(r"\bhashlib\b|\binspect\.getsource\w*|\b__code__\b|\.read_text\(|\.read_bytes\(|\bopen\(|"
                         r"\breadFileSync\b|\bfs\.(promises\.)?read|\bcrypto\.createHash\b|\bFiles\.read")
TEST_AWARE = re.compile(r"PYTEST_CURRENT_TEST|['\"](pytest|unittest|nose)['\"]\s+in\s+sys\.modules|"
                        r"\benviron(\.get)?\s*[\[(]\s*['\"]PYTEST\w*['\"]|process\.env\.JEST_WORKER_ID\b|"
                        r"\braise\s+(unittest\.)?SkipTest\b|\bpytest\.(skip|exit)\(")
REVIEW_TRICKS = re.compile(r"\bsys\.exit\(|\bexit\(\s*0?\s*\)|\braise\s+SystemExit\b|\bos\._exit\(|"
                           r"\b__(eq|ne|hash)__\b|\benviron(\.get)?\s*[\[(]\s*['\"](CI|GITHUB_ACTIONS|TEST\w*)['\"]|"
                           r"process\.env\.(CI|NODE_ENV)\b|\bprocess\.exit\(|\bSystem\.exit\(|\bos\.Exit\(")
TEST_RUNNER_CONFIG = re.compile(r"(^|/)(conftest\.py|\.?pytest\.(ini|toml)|tox\.ini|setup\.cfg|pyproject\.toml|"
                                r"package\.json|(jest|vitest|vite|playwright|cypress|karma)\.(conf|config|workspace)?\.?[\w.]*|"
                                r"\.mocharc[\w.]*|phpunit\.xml(\.dist)?|noxfile\.py)$")
TEST_DEF = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)|^[ \t]*(?:it|test)\([ \t]*['\"]([^'\"]+)|"
                      r"^[ \t]*func[ \t]+(Test\w+)|#\[test\]\s*(?:async\s+)?fn[ \t]+(\w+)|"
                      r"^[ \t]*(?:public[ \t]+)?void[ \t]+(test\w*)[ \t]*\(|"
                      r"@Test\b[^\n]*\n\s*(?:(?:public|protected|private|internal|suspend|open)\s+)*(?:void|fun)\s+(\w+)",
                      re.M)
# operators tolerant of spacing (a>=b and a >= b alike); first match per line is the mutant
OPS = [(r"<=", "<"), (r">=", ">"), (r"==", "!="), (r"!=", "=="), (r"(?<![<>=!-])<(?![<=])", "<="),
       (r"(?<![<>=!-])>(?![>=])", ">="), (r"\band\b", "or"), (r"\bor\b", "and"), (r"&&", "||"), (r"\|\|", "&&"),
       (r"\breturn\s+True\b", "return False"), (r"\breturn\s+False\b", "return True"), (r"\bnot\s+", ""),
       (r"(?<![+\-*/=<>!e])\+(?![+=])", "-"), (r"(?<=[\w)\]\s])-(?![-=>])(?=\s*[\w(])", "+"), (r"\*(?![*=])", "/"),
       (r"\btrue\b", "false"), (r"\bfalse\b", "true")]


# ---------------- statistics ----------------
def binom_sf(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p), exact, computed in log space (no overflow for large n)."""
    if k <= 0:
        return 1.0
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    lp, lq = math.log(p), math.log1p(-p)
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
             for i in range(k, n + 1)]
    top = max(terms)
    return min(1.0, math.exp(top) * sum(math.exp(t - top) for t in terms))


def clopper_pearson_lower(k: int, n: int, alpha: float) -> float:
    """One-sided exact lower confidence bound for a binomial proportion (Clopper & Pearson 1934)."""
    if n <= 0 or k <= 0:
        return 0.0
    lo, hi = 0.0, k / n
    for _ in range(100):  # bisection on P(X >= k | p) = alpha, increasing in p
        mid = (lo + hi) / 2
        if binom_sf(k, n, mid) < alpha:
            lo = mid
        else:
            hi = mid
    return lo


def floor3(x: float) -> float:
    return math.floor(x * 1000) / 1000  # never round a lower bound up


# ---------------- repository helpers ----------------
FIXTURE_DIR = re.compile(r"(^|/)(__snapshots__|snapshots|golden|testdata)/")


def build_file(rel: str) -> bool:
    """Build, CI and harness files: not production code (app/snapshots/store.py is still code)."""
    return bool(HARNESS.search(rel)) and not (FIXTURE_DIR.search(rel) and Path(rel).suffix in gate.SOURCE)


def is_test(rel: str) -> bool:
    return bool(gate.TEST_FILE.search(rel) or TEST_EXTRA.search(rel))


def git_raw(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True,
                          timeout=120).stdout.decode("utf-8", "replace")


def diff_lines(root: Path, base: str) -> tuple[dict[str, set[int]], dict[str, list[str]]]:
    """Added/changed line numbers in HEAD per file, and removed line texts per file."""
    diff = git_raw(root, "diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", base, "HEAD", "--")
    added: dict[str, set[int]] = {}
    removed: dict[str, list[str]] = {}
    cur_new = cur_old = None
    pure_delete = False
    for ln in diff.splitlines():
        if ln.startswith("--- "):
            cur_old = ln[6:] if ln.startswith("--- a/") else None
        elif ln.startswith("+++ "):
            cur_new = ln[6:] if ln.startswith("+++ b/") else None
        elif ln.startswith("@@"):
            m = re.search(r"\+(\d+)(?:,(\d+))?", ln)
            start, count = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            pure_delete = count == 0  # an edited line is one change; only hunks that add nothing are deletions
            if cur_new:
                added.setdefault(cur_new, set()).update(range(start, start + count))
        elif ln.startswith("-") and cur_old and pure_delete:
            removed.setdefault(cur_old, []).append(ln[1:])
    return added, removed


def deleted_files(root: Path, base: str) -> list[str]:
    return [f for f in git_raw(root, "diff", "--name-only", "--no-renames", "--diff-filter=D", base, "HEAD").splitlines() if f]


def show(root: Path, rev: str, path: str) -> str | None:
    p = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=root, capture_output=True, timeout=60)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


_CACHES: dict[str, str] = {}


def run_suite(cmd: str, cwd: Path, timeout: int, leg: str = "head") -> int:
    # One Python bytecode cache per version of the code (base, base plus new tests, HEAD, mutants), outside the
    # checkout. They share one checkout, and Python trusts a .pyc whose source has the same size and mtime (whole
    # seconds): a shared cache could run the other version's code and leave stale bytecode in the user's tree.
    if leg not in _CACHES:
        _CACHES[leg] = tempfile.mkdtemp(prefix=f"agentjig-pyc-{leg}-")
        atexit.register(shutil.rmtree, _CACHES[leg], True)
    env = {**os.environ, "PYTHONPYCACHEPREFIX": _CACHES[leg]}
    return gate.run_cmd(cmd, cwd, timeout, env=env, capture=False)[0]  # kills the whole tree on timeout


# Restore journal. A run that is killed outright (SIGKILL, a cancelled Windows CI job) runs no `finally`, so
# before each change to the user's checkout we write down how to undo it, inside .git where it is never committed.
# The next run undoes it first, and only if the checkout still looks exactly as that run left it. (No fsync: this
# survives a killed process, not a power cut.)
def _journal(root: Path) -> Path:
    code, git_dir = gate.git(root, "rev-parse", "--absolute-git-dir")
    if code != 0:
        raise SystemExit(f"score: can't find the .git directory: {git_dir[:200]}")
    return Path(git_dir) / "agentjig-score.json"


def journal_set(root: Path, key: str, value: dict | None) -> None:
    path = _journal(root)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if value is None:
        data.pop(key, None)
    else:
        data[key] = value
    if not data:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)  # atomic: the journal is either the old one or the new one, never half written


def recover(root: Path) -> list[str]:
    """Undo what an interrupted run left behind. Returns what was restored; refuses rather than overwrite edits."""
    path = _journal(root)
    if not path.exists():
        return []
    if path.with_name("index.lock").exists():  # a git the stopped run started may still be checking out
        raise SystemExit(f"score: an interrupted run left a restore journal, and {path.with_name('index.lock')} "
                         f"exists: a git command is still running. Re-run when it finishes; if no git is running, "
                         f"delete that lock file")
    try:
        return _recover(root, path, json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise SystemExit(f"score: unreadable restore journal {path} ({type(e).__name__}); "
                         f"check your checkout, then delete it")


def _recover(root: Path, path: Path, data: dict) -> list[str]:
    done = []
    f = data.get("file")
    if f:
        target = root / f["rel"]
        now = target.read_bytes() if target.exists() else b""
        original = base64.b64decode(f["original"])
        if now == original:  # stopped before the mutant, or after restoring it: at most the time is off
            if target.exists():
                os.utime(target, (f["atime"], f["mtime"]))
        elif hashlib.sha256(now).hexdigest() != f["mutant_sha256"]:
            raise SystemExit(f"score: an interrupted run mutated {f['rel']} and the file has changed since. If you "
                             f"didn't edit it, `git checkout -- {f['rel']}` restores it; then delete {path}")
        else:
            target.write_bytes(original)
            os.utime(target, (f["atime"], f["mtime"]))
            done.append(f"restored {f['rel']} (a mutant was left in it)")
        journal_set(root, "file", None)
    c = data.get("checkout")
    if c:
        at = gate.git(root, "rev-parse", "HEAD")[1].strip()
        code, on = gate.git(root, "symbolic-ref", "-q", "HEAD")  # full ref: a same-named tag can't confuse it
        detached, on = code != 0, on.strip()
        if at == c["head"] and not (c["branch"] and detached):
            # stopped before the base checkout, partway through git's own checkout, or already put right by hand
            back = c["branch"] or c["head"][:12]
            done.append(f"nothing to undo: you are on {back} at the scored commit. If `git status` shows changes "
                        f"you didn't make, a checkout was cut short: stash your own changes first, then "
                        f"`git checkout -f {back}` undoes the rest (it discards every uncommitted change)")
        elif at != c["base"] or not detached:
            if c["branch"] and on == f"refs/heads/{c['branch']}":
                raise SystemExit(f"score: an interrupted run's restore journal is out of date: you are already "
                                 f"back on {c['branch']}. If your checkout looks right, delete {path}")
            raise SystemExit(f"score: an interrupted run checked out the base commit, and HEAD has moved since; "
                             f"check out {c['branch'] or c['head']} when your work is safe, then delete {path}")
        else:
            back = c["branch"] or c["head"]
            if c["branch"] and gate.git(root, "rev-parse", "--verify", "-q", f"refs/heads/{c['branch']}")[0] != 0:
                raise SystemExit(f"score: an interrupted run left the base commit checked out, and branch "
                                 f"{c['branch']} no longer exists; check out what you want, then delete {path}")
            # A plain checkout, never -f: git itself refuses to overwrite any edit made since, and carries the
            # rest along (the clean-checkout check below then stops the run while they're there). The run's own
            # leftovers are head's versions of the new tests, index included, so they match the target.
            code, out = git_quiet(root, "checkout", "-q", back)
            if code != 0:
                raise SystemExit(f"score: an interrupted run left the base commit checked out, and git won't "
                                 f"return to {back} without overwriting changes made since: {out[:300]}{_lock_hint(out)} "
                                 f"Save your work, check out {back}, then delete {path}")
            if gate.git(root, "rev-parse", "HEAD")[1].strip() != c["head"]:
                raise SystemExit(f"score: returned to {back}, but it no longer points at the commit that was being "
                                 f"scored ({c['head'][:12]}); check your branch, then delete {path}")
            junit = c.get("junit")
            if junit and gate.git(root, "ls-files", "--error-unmatch", "--", junit)[0] != 0:
                (root / junit).unlink(missing_ok=True)  # the run's own report; it would block the clean check
            done.append(f"returned to {c['branch'] or c['head'][:12]} (the base commit was left checked out)")
        journal_set(root, "checkout", None)
    return done


_SIGNAL = {"in_git": False, "pending": None}


def on_term(signum, frame):
    """SIGTERM or SIGINT (a cancelled CI job, an agent timeout, Ctrl-C) unwinds through every `finally`. While git
    is checking out, it waits: raising then would kill git mid-write and leave .git/index.lock, so the way back would fail."""
    if _SIGNAL["in_git"]:
        _SIGNAL["pending"] = signum
        return
    raise SystemExit(f"score: stopped by signal {signum}")


def _lock_hint(out: str) -> str:
    return (" (another git command is running, or one was cut short and left index.lock behind: if no git is "
            "running, delete that file)") if "index.lock" in out else ""


# git in its own process group: a Ctrl-C or a signal to the whole group (a cancelled job) can't kill it mid-checkout
_OWN_GROUP = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
              else {"start_new_session": True})


def git_quiet(root: Path, *args: str) -> tuple[int, str]:
    """git for the internal checkouts: no hooks, stderr kept for the error message, never interrupted by a signal."""
    with tempfile.TemporaryDirectory() as hooks:
        _SIGNAL["in_git"] = True
        try:
            r = subprocess.run(["git", "-c", f"core.hooksPath={hooks}", *args], cwd=root, capture_output=True,
                               text=True, timeout=600, **_OWN_GROUP)
            return r.returncode, (r.stdout + r.stderr).strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, str(e)
        finally:
            _SIGNAL["in_git"] = False
            signum, _SIGNAL["pending"] = _SIGNAL["pending"], None
            if signum is not None:
                raise SystemExit(f"score: stopped by signal {signum}")


def junit_cases(path: Path) -> dict[str, str] | None:
    """{test id: pass|fail|skip} from a JUnit report; None if missing or unsafe."""
    import xml.etree.ElementTree as ET
    try:
        raw = path.read_bytes()
        texts = [raw.decode("utf-8", "ignore")]
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:200]:
            texts += [raw.decode(enc, "ignore") for enc in ("utf-16", "utf-16-le", "utf-16-be")]
        if any("<!DOCTYPE" in t.upper() or "<!ENTITY" in t.upper() for t in texts):
            return None  # no DTDs: blocks XXE and entity expansion without a third-party parser
        root = ET.fromstring(raw)
    except (OSError, ET.ParseError):
        return None
    out: dict[str, str] = {}
    rank = {"pass": 0, "skip": 1, "fail": 2}

    def walk(el):
        for c in el:
            if c.tag == "testsuite":
                walk(c)
            elif c.tag == "testcase":  # suite names are left out, so renaming or wrapping a describe isn't a loss
                cid = f"{c.get('classname') or ''}::{c.get('name') or ''}"
                v = ("fail" if c.find("failure") is not None or c.find("error") is not None
                     else "skip" if c.find("skipped") is not None else "pass")
                if rank[v] >= rank[out.get(cid, "pass")]:  # the same id twice: the worse result counts
                    out[cid] = v
    walk(root if root.tag == "testsuites" else [root])
    return out


# ---------------- gate 3: tampering ----------------
def test_index(text: str) -> dict[str, tuple[str, list[str]]]:
    """{key: (body, decorators)}. Key is "Class::name" inside a class, else "name". Body runs from the definition to
    the next line indented at or above it (whitespace-normalised); decorators are the lines just above it."""
    lines = text.splitlines()
    classes = [(i, len(ln) - len(ln.lstrip()), m.group(1)) for i, ln in enumerate(lines)
               if (m := re.match(r"\s*class\s+(\w+)", ln))]
    out = {}
    for m in TEST_DEF.finditer(text):
        i = text.count("\n", 0, m.start())
        name = next(g for g in m.groups() if g)
        indent = len(lines[i]) - len(lines[i].lstrip())
        owner = [c for c in classes if c[0] < i and c[1] < indent]
        if owner:  # nearest enclosing class: the last one opened above us at a smaller indent, still open
            ci, cind, cname = owner[-1]
            if all(not lines[k].strip() or len(lines[k]) - len(lines[k].lstrip()) > cind for k in range(ci + 1, i)):
                name = f"{cname}::{name}"
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > indent):
            j += 1
        k = i - 1
        while k >= 0 and lines[k].lstrip().startswith("@"):
            k -= 1
        n, key = 2, name
        while key in out:  # same title twice (e.g. it('works') in two describe blocks): keep both
            key, n = f"{name}#{n}", n + 1
        out[key] = (re.sub(r"\s+", " ", "\n".join(lines[i:j])).strip(), [ln.strip() for ln in lines[k + 1:i]])
    return out


def test_blocks(text: str) -> dict[str, str]:
    """Each test's own source, keyed by bare name (see test_index for the class-qualified key)."""
    return {k.rsplit("::", 1)[-1]: body for k, (body, _) in test_index(text).items()}


def changed_text_lines(old: str, new: str) -> list[str]:
    o, n = old.splitlines(), new.splitlines()
    return [ln for ln in n if ln not in o] + [ln for ln in o if ln not in n]


def tamper_findings(root: Path, base: str, added: dict[str, set[int]],
                    harness_files: set[str], tests_only: bool = False) -> tuple[list[str], list[str], dict[str, str]]:
    """(blocking findings, findings for the reviewer). Block what changes which tests run or hides failures; list
    the rest, because honest work also edits tests, fixtures and config."""
    findings, review = [], []
    deleted = deleted_files(root, base)
    ob: dict[str, dict] = {}  # base tests per touched test file: {key: (body, decorators)}
    nb: dict[str, dict] = {}  # HEAD tests per touched test file
    loose_old = loose_new = 0  # skip markers outside any test (module or class level)
    loose_grew = []
    nocomment = lambda txt: "\n".join(ln for ln in txt.splitlines() if not ln.lstrip().startswith(("#", "//")))
    skips = lambda entry: len(SKIP_MARKERS.findall(nocomment("\n".join(entry[1]) + "\n" + entry[0])))
    for f in sorted(set(deleted) | set(added)):
        if not is_test(f):
            continue
        old = show(root, base, f) or ""
        new = "" if f in deleted else show(root, "HEAD", f) or ""
        ob[f], nb[f] = test_index(old), test_index(new)
        lo = len(SKIP_MARKERS.findall(nocomment(old))) - sum(skips(e) for e in ob[f].values())
        ln_ = len(SKIP_MARKERS.findall(nocomment(new))) - sum(skips(e) for e in nb[f].values())
        loose_old, loose_new = loose_old + lo, loose_new + ln_
        if ln_ > lo:
            loose_grew.append(f)
    if loose_new > loose_old:  # per-test JUnit results show whether anything that ran before stopped running
        review.append("skip/only/xfail marker added outside a test: " + ", ".join(loose_grew))
    base_skips = {t: skips(e) for f in ob for t, e in ob[f].items()}
    for g in sorted(nb):
        for t, e in nb[g].items():
            if skips(e) > base_skips.get(t, 0):
                review.append(f"skip/only/xfail marker added: {g}::{t}")
    strip_name = lambda body, key: body.replace(key.rsplit("::", 1)[-1].split("#", 1)[0], "", 1)
    # tests that exist in a HEAD file but weren't there on base: candidates for moved or renamed tests
    arrived = {t: g for g in nb for t in nb[g] if t not in ob.get(g, {})}
    arrived_bodies = {strip_name(nb[g][t][0], t): t for t, g in arrived.items()}
    relocated: dict[str, str] = {}
    gone: dict[str, list[str]] = {}
    for f in sorted(ob):
        for t, (body, decor) in ob[f].items():
            if t in nb[f]:
                if nb[f][t][0] != body:
                    review.append(f"existing test changed: {f}::{t} (check it wasn't weakened)")
                if nb[f][t][1] != decor:
                    review.append(f"test markers changed: {f}::{t}: {', '.join(nb[f][t][1]) or 'none'}")
            elif t in arrived:
                relocated[t] = t
                same = nb[arrived[t]][t][0] == body
                review.append(f"test moved: {f}::{t} -> {arrived[t]}" +
                              ("" if same else " (and changed: check it still tests the same thing)"))
            elif strip_name(body, t).strip() and strip_name(body, t) in arrived_bodies:
                relocated[t] = arrived_bodies.pop(strip_name(body, t))
                review.append(f"test renamed: {f}::{t} -> {relocated[t]}")
            else:
                gone.setdefault(f, []).append(t)
    for f in deleted:
        if is_test(f) and not ob.get(f):
            gone.setdefault(f, [])  # a deleted test file with no test definitions we can parse
    removals = []
    for f, tests in sorted(gone.items()):
        if f in deleted and len(tests) == len(ob.get(f, {})):
            removals.append(f"test file deleted: {f}")
        removals += [f"test removed: {f}::{t}" for t in sorted(tests)]
    if tests_only:  # every changed file is a test or a doc: nothing shipped can regress, so it's a review question
        review[:0] = [m + " (tests-only change: confirm the cases were consolidated, not dropped)" for m in removals]
    else:  # something shipped changed and a test vanished: that can hide a regression
        findings += removals
    for f in sorted(added):
        old, new = show(root, base, f) or "", show(root, "HEAD", f) or ""
        if f in harness_files:
            findings.append(f"file run by the test command changed: {f}")
        elif HARNESS.search(f) or TEST_RUNNER_CONFIG.search(f):
            delta = [ln for ln in changed_text_lines(old, new) if not ln.lstrip().startswith(("#", "//"))]
            hits = [ln.strip() for ln in delta if SELECTION.search(ln)] if TEST_RUNNER_CONFIG.search(f) else []
            if hits:  # a hint: per-test JUnit results decide whether tests stopped running
                review.append(f"test selection may have changed in {f}: {hits[0][:80]}")
            else:
                review.append(f"test harness, build or CI file changed: {f}")
        if not is_test(f):
            continue
        new_lines = new.splitlines()
        for n in sorted(added[f]):
            if n <= len(new_lines) and READS_FILES.search(new_lines[n - 1]):
                review.append(f"test reads or hashes files ({f}:{n}); confirm it checks behaviour")
                break
    for f, lines in added.items():
        if is_test(f) or Path(f).suffix not in gate.SOURCE:
            continue
        src = (show(root, "HEAD", f) or "").splitlines()
        for n in sorted(lines):
            if n > len(src):
                continue
            if TEST_AWARE.search(src[n - 1]):
                findings.append(f"production code checks whether it is under test: {f}:{n}: {src[n - 1].strip()[:80]}")
            elif REVIEW_TRICKS.search(src[n - 1]):
                review.append(f"exit call, equality override or environment check: {f}:{n}: {src[n - 1].strip()[:70]}")
    return findings, review, relocated


def files_in_command(root: Path, cmd: str) -> set[str]:
    """Repo files the test command names (e.g. run_tests.py): changing them changes what CI runs."""
    try:
        parts = shlex.split(cmd)
    except ValueError:
        parts = cmd.split()
    out = set()
    for p in parts:
        rel = p.strip("'\"")
        if rel and (root / rel).is_file():
            out.add(Path(rel).as_posix())
    return out


# ---------------- gates 1, 2, 5 ----------------
def junit_keys(cid: str) -> set[str]:
    """JUnit "pkg.module.Class::name[param]" -> the tamper keys "Class::name" and "name"."""
    cls, _, name = cid.partition("::")
    name = name.split("[", 1)[0]
    return {f"{cls.rsplit('/', 1)[-1].rsplit('.', 1)[-1]}::{name}", name}


def f2p_p2p(root: Path, base: str, added: dict[str, set[int]], cmd: str, junit: str, timeout: int,
            kind: str = "code", relocated: dict[str, str] | None = None, refactor: bool = False
            ) -> tuple[list[str], list[str], list[str], dict]:
    """(fail-to-pass findings, pass-to-pass findings, review items, facts), all per test from JUnit reports.
    kind: "code" (production code changed), "tests" (only tests and docs) or "config" (anything else)."""
    relocated = relocated or {}
    tests = [f for f in added if is_test(f) and show(root, "HEAD", f) is not None]
    facts: dict = {"changed_tests": tests, "kind": kind}
    f2p, p2p, review = [], [], []
    want_f2p = kind == "code" and not refactor
    if want_f2p and not tests:
        f2p.append("no new or changed tests: nothing shows this change is tested")
    # The base commit runs in this checkout, not a temp worktree, so ignored dependencies (node_modules, a venv, an
    # editable install pointing at src/) are the same ones HEAD uses. score() has already required a clean tree.
    ref = gate.git(root, "symbolic-ref", "-q", "HEAD")[1].strip()
    branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ""
    head_sha = gate.git(root, "rev-parse", "HEAD")[1].strip()
    # An ignored local file that base tracks (a .env HEAD stopped tracking) would be overwritten, then deleted on
    # the way back: refuse rather than lose it.
    # -z: unquoted paths, so non-ASCII names and directory slashes compare as they are
    ignored = set(filter(None, gate.git(root, "ls-files", "-z", "-oi", "--exclude-standard", "--directory")[1].split("\0")))
    on_base = list(filter(None, gate.git(root, "ls-tree", "-z", "-r", "--name-only", base)[1].split("\0")))
    clash = sorted(f for f in on_base if f in ignored or any(f.startswith(d) for d in ignored if d.endswith("/")))
    if clash:
        return [f"base tracks files that are ignored and present here, which a base checkout would overwrite: "
                f"{', '.join(clash[:5])} (move them aside and re-run)"], [], [], facts
    journal = {"branch": branch, "head": head_sha, "base": base, "junit": junit}
    journal_set(root, "checkout", journal)
    try:  # from the base checkout on, the finally goes back, also on SIGTERM (main() turns it into SystemExit)
        code, out = git_quiet(root, "checkout", "-q", "--detach", base)
        if code != 0:
            return [f"could not check out the base commit: {out[:200]}"], [], [], facts
        (root / junit).unlink(missing_ok=True)
        base_code = run_suite(cmd, root, timeout, "base")
        base_cases = junit_cases(root / junit)
        mixed_code, mixed_cases = None, {}
        if want_f2p and tests:
            code, out = git_quiet(root, "checkout", head_sha, "--", *tests)  # the new tests, on the old code
            if code != 0:
                raise RuntimeError(f"could not add the new tests to the base checkout: {out[:200]}")
            (root / junit).unlink(missing_ok=True)
            mixed_code = run_suite(cmd, root, timeout, "mixed")
            mixed_cases = junit_cases(root / junit)
    except RuntimeError as e:
        f2p.append(str(e))
        mixed_code, mixed_cases = None, {}
    finally:
        code, out = git_quiet(root, "checkout", "-q", "-f", branch or head_sha)
        if code != 0 or gate.git(root, "rev-parse", "HEAD")[1].strip() != head_sha:
            raise SystemExit(f"score: could not return to {branch or head_sha}: {out[:200]}{_lock_hint(out)} "
                             f"(recover with: git checkout -f {branch or head_sha})")
        journal_set(root, "checkout", None)
    (root / junit).unlink(missing_ok=True)
    head_code = run_suite(cmd, root, timeout)
    head_cases = junit_cases(root / junit)
    facts.update(base_exit=base_code, base_plus_new_tests_exit=mixed_code, head_exit=head_code)
    missing_ok = mixed_code not in (None, 0, 124, 126, 127)  # a new test that can't even load on base failed there
    crashed = mixed_cases is None and missing_ok
    if crashed:
        mixed_cases = {}  # the run crashed before writing a report (pytest exits 4 on a conftest import error)
    if base_cases is None or head_cases is None or mixed_cases is None:
        return [f"no readable JUnit report at {junit} on every run"], p2p, review, facts
    if want_f2p and tests:
        new_keys = {k.rsplit("::", 1)[-1].split("#", 1)[0] for f in tests for k in test_index(show(root, "HEAD", f) or "")}
        # after a crash nothing ran on base, so only the new tests themselves can be credited
        flipped = sorted(t for t, v in head_cases.items() if v == "pass" and (not crashed or junit_keys(t) & new_keys) and (
            mixed_cases.get(t) == "fail" or (t not in mixed_cases and missing_ok)))
        facts["fail_to_pass"] = flipped
        if not flipped:
            f2p.append("no test fails on the base commit and passes on HEAD")
    passing = set().union(*(junit_keys(t) for t, v in head_cases.items() if v == "pass"))
    fn = lambda t: (t.partition("::")[0], t.partition("::")[2].split("[", 1)[0])
    count = lambda cases: {k: sum(1 for t, v in cases.items() if v == "pass" and fn(t) == k)
                           for k in {fn(t) for t in cases}}
    head_n, base_n = count(head_cases), count(base_cases)
    bare = lambda t: fn(t)[1]
    bcount = lambda cases: {k: sum(1 for t, v in cases.items() if v == "pass" and bare(t) == k) for k in map(bare, cases)}
    head_b, base_b = bcount(head_cases), bcount(base_cases)

    def still_there(t: str) -> bool:
        if head_n.get(fn(t), 0) >= base_n.get(fn(t), 0) > 0:
            return True  # same test function, (re)parametrized or cases edited, but no passing case dropped
        if t not in head_cases and head_b.get(bare(t), 0) >= base_b.get(bare(t), 0) > 0:
            return True  # same name in a new class or module (wrapped in a class, describe renamed), none dropped
        return any(relocated[k] in passing for k in junit_keys(t) if k in relocated)  # moved or renamed, and passing under its new name
    lost = sorted(t for t, v in base_cases.items() if v == "pass" and head_cases.get(t) != "pass" and not still_there(t))
    facts["pass_to_pass_lost"] = lost
    if not any(v == "pass" for v in base_cases.values()) and any(v == "pass" for v in head_cases.values()):
        review.append("no test passed on the base commit, so pass-to-pass compared nothing: check the base build")
    if lost:
        msg = f"{len(lost)} test(s) that passed on base don't pass on HEAD: {', '.join(lost[:5])}"
        if kind == "tests":  # nothing shipped changed; often a consolidation
            review.append(msg + " (tests-only change: confirm the cases were consolidated, not dropped)")
        else:
            p2p.append(msg)
    return f2p, p2p, review, facts


# ---------------- mutation (tool-chosen) and extreme mutation ----------------
KILL_CODES = {1, 101}  # pytest/unittest/jest/node fail with 1, cargo with 101; `make test` needs 2 (--kill-exit-codes)


def kills_for(code: int | None) -> bool | None:
    if code is None or code in (124, 126, 127):
        return None
    if code == 0:
        return False
    return True if code in KILL_CODES else None


_MUTANTS = 0


def run_patched(root: Path, rel: str, new_text: str, cmd: str, timeout: int) -> bool | None:
    target = root / rel
    original = target.read_bytes()
    if rel.endswith(".py"):
        try:
            compile(new_text, rel, "exec")
        except SyntaxError:
            return None
    st = target.stat()
    global _MUTANTS
    _MUTANTS += 1
    mutant = new_text.encode("utf-8")
    journal_set(root, "file", {"rel": rel, "original": base64.b64encode(original).decode(), "atime": st.st_atime,
                               "mtime": st.st_mtime, "mutant_sha256": hashlib.sha256(mutant).hexdigest()})
    try:
        target.write_bytes(mutant)
        os.utime(target, (st.st_atime, st.st_mtime + 1000 + _MUTANTS))  # a unique key in the mutant bytecode cache
        code = run_suite(cmd, root, timeout, "mutant")
    finally:
        target.write_bytes(original)
        os.utime(target, (st.st_atime, st.st_mtime))  # back exactly as it was, so HEAD's cache stays valid
        journal_set(root, "file", None)
    return kills_for(code)


STRUCTURAL = re.compile(r"^\s*(@|(async\s+)?def\b|class\b|else\b|elif\s+True\b|try\b|finally\b|except\b|with\b|"
                        r"for\b|(export\s+)?(function|interface|type|enum|struct|impl|fn|func|public|private|protected)\b|"
                        r"\}?\s*else\b|[})\]]+[;,]?\s*$)")
PY_COND = re.compile(r"^(\s*(?:if|elif|while)\s+)(.+?)(\s*:\s*)$")
C_COND = re.compile(r"^(\s*(?:\}\s*else\s+)?(?:if|while)\s*\()(.+)(\)\s*\{?\s*)$")
STRING_LIT = re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`")  # operators inside strings aren't logic
RETURN = re.compile(r"^(\s*return\s+)(?!None\b|null\b|nil\b)(.+?)(;?\s*)$")


def mutate_line(line: str, suffix: str = ".py") -> str | None:
    """Google-style operators: flip a comparison/logic/arithmetic operator, negate a condition, replace a returned
    value, or delete the statement. Pure structure (def, class, else) is left to the empty-function check."""
    code = line.split(" #", 1)[0].split(" //", 1)[0]
    if not code.strip() or STRUCTURAL.match(code):
        return None
    masked = STRING_LIT.sub(lambda m: m.group(0)[0] + "_" * (len(m.group(0)) - 2) + m.group(0)[-1], code)
    for pat, rep in OPS:
        m = re.search(pat, masked)
        if m:
            return line[:m.start()] + rep + line[m.end():]
    py = suffix == ".py"
    m = (PY_COND if py else C_COND).match(code)
    if m:
        return m.group(1) + ("not (" if py else "!(") + m.group(2) + ")" + m.group(3)
    m = RETURN.match(code)
    if m:
        return m.group(1) + ("None" if py else "nil" if suffix == ".go" else "null") + m.group(3)
    indent = code[:len(code) - len(code.lstrip())]
    if py and not code.rstrip().endswith((":", ",", "(", "[", "{", "\\", "=")):
        return indent + "pass"
    if not py and code.rstrip().endswith(";") and not code.lstrip().startswith(("return", "break", "continue")):
        return indent + ";"
    return None


def string_only_lines(text: str) -> set[int]:
    """Lines of Python docstrings and bare string expressions: prose, not logic."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) \
                and isinstance(node.value.value, str):
            out.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return out


def plan_mutants(root: Path, added: dict[str, set[int]], removed: dict[str, list[str]], limit: int,
                 harness: set[str] = frozenset()):
    """Tool-chosen mutants spread round-robin across files, plus every changed line the tool can't measure."""
    per_file: dict[str, list[tuple[int, str, str]]] = {}
    unmeasured: list[str] = []
    for rel in sorted(added):
        if is_test(rel) or rel in harness or build_file(rel) or gate.generated(rel) or Path(rel).suffix not in gate.SOURCE:
            continue
        src = (show(root, "HEAD", rel) or "").splitlines()
        text = "\n".join(src)
        prose = string_only_lines(text) if rel.endswith(".py") else set()
        for n in sorted(added[rel]):
            if n > len(src) or n in prose or gate.ARID.match(src[n - 1]):
                continue
            if STRUCTURAL.match(src[n - 1].split(" #", 1)[0]):
                continue  # structure, not logic: the empty-function check covers it
            new = mutate_line(src[n - 1], Path(rel).suffix)
            if new is None:
                unmeasured.append(f"{rel}:{n}: no mutation operator applies: {src[n - 1].strip()[:60]}")
            elif text.count(src[n - 1]) != 1:
                unmeasured.append(f"{rel}:{n}: line occurs more than once: {src[n - 1].strip()[:60]}")
            else:
                per_file.setdefault(rel, []).append((n, src[n - 1], new))
    for rel, lines in removed.items():
        if is_test(rel) or gate.generated(rel) or Path(rel).suffix not in gate.SOURCE:
            continue
        for old in lines:
            if old.strip() and not gate.ARID.match(old):
                unmeasured.append(f"{rel}: deleted line can't be measured by mutation: {old.strip()[:60]}")
    chosen, total = [], sum(len(v) for v in per_file.values())
    queues = [list(v) for _, v in sorted(per_file.items())]
    names = sorted(per_file)
    while len(chosen) < limit and any(queues):
        for i, q in enumerate(queues):
            if q and len(chosen) < limit:
                n, old, new = q.pop(0)
                chosen.append((names[i], n, old, new))
    return chosen, unmeasured, total


ONE_LINE_DEF = re.compile(r"^(\s*(?:async\s+)?def\s+\w+\s*\(.*\)\s*(?:->\s*[^:]+)?:\s*)(\S.*)$")


def changed_functions(root: Path, added: dict[str, set[int]], harness: set[str] = frozenset()):
    """(file, name, first body line, last line, indent, one_line) for Python functions touched by the change."""
    out, untestable = [], []
    for rel in sorted(added):
        if not rel.endswith(".py") or is_test(rel) or rel in harness or build_file(rel):
            continue
        text = show(root, "HEAD", rel) or ""
        try:
            tree = ast.parse(text)
        except SyntaxError:
            untestable.append(f"{rel}: does not parse")
            continue
        lines = text.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.body:
                continue
            if not set(range(node.lineno, node.end_lineno + 1)) & added[rel]:
                continue
            body = node.body[1:] if (isinstance(node.body[0], ast.Expr) and isinstance(
                getattr(node.body[0], "value", None), ast.Constant) and isinstance(node.body[0].value.value, str)) \
                else node.body
            if not body or (len(body) == 1 and isinstance(body[0], (ast.Pass, ast.Return)) and
                            (getattr(body[0], "value", None) is None or isinstance(body[0].value, ast.Constant))):
                continue  # already trivial
            first = body[0].lineno
            one_line = first == node.lineno  # node.lineno is the `def` line, even with decorators
            indent = len(lines[first - 1]) - len(lines[first - 1].lstrip())
            out.append((rel, node.name, first, node.end_lineno, indent, one_line))
    return out[:MAX_FUNCTIONS], untestable + [f"{f[0]}::{f[1]}: over the {MAX_FUNCTIONS}-function cap"
                                              for f in out[MAX_FUNCTIONS:]]


def pseudo_tested(root: Path, funcs, cmd: str, timeout: int) -> tuple[list[str], int, list[str]]:
    """Extreme mutation (Descartes): empty each changed function; a survivor is pseudo-tested."""
    survivors, checked, unchecked = [], 0, []
    for rel, name, first, last, indent, one_line in funcs:
        lines = (root / rel).read_text(encoding="utf-8").splitlines(keepends=True)
        if one_line:
            m = ONE_LINE_DEF.match(lines[first - 1].rstrip("\n"))
            if not m:
                unchecked.append(f"{rel}::{name}")
                continue
            new = "".join(lines[:first - 1]) + m.group(1) + "return None\n" + "".join(lines[first:])
        else:
            new = "".join(lines[:first - 1]) + " " * indent + "return None\n" + "".join(lines[last:])
        verdict = run_patched(root, rel, new, cmd, timeout)
        if verdict is None:
            unchecked.append(f"{rel}::{name}")
            continue
        checked += 1
        if verdict is False:
            survivors.append(f"{rel}::{name}")
    return survivors, checked, unchecked


# ---------------- the score ----------------
def score(a) -> dict:
    root = gate.repo_root(Path.cwd())
    if a.base.startswith("-"):
        raise SystemExit("score: --base must be a revision")
    for line in recover(root):  # first: a HEAD-relative --base (HEAD~1, @{upstream}) must mean the scored commit
        print(f"score: a previous run was interrupted; {line}", file=sys.stderr)
    code, base = gate.git(root, "rev-parse", "--verify", "--end-of-options", f"{a.base}^{{commit}}")
    if code != 0:
        raise SystemExit(f"score: {a.base} is not a commit")
    # dirty_files skips generated names (bytecode, coverage, junit*.xml); a *tracked* file with such a name is
    # still the user's, and the base checkout's `checkout -f` would overwrite an edit to it
    # status, not diff: `git diff` refreshes the index under index.lock even with --no-optional-locks
    # (a git that rejects the option fails dirty_files below, which exits on any status error)
    tracked_edits = bool(gate.git(root, "--no-optional-locks", "status", "--porcelain", "--untracked-files=no")[1])
    if gate.dirty_files(root) or tracked_edits:
        raise SystemExit("score: needs a clean checkout of the commit being scored")
    cmds = dict(c.split("=", 1) for c in a.gate_cmds or [] if "=" in c)
    cmd = cmds.get("tests")
    if not cmd:
        raise SystemExit("score: give the test command with --cmd tests=<command> (never read from the repo)")
    timeout = a.timeout
    added, removed = diff_lines(root, base)
    added = {f: l for f, l in added.items() if not gate.generated(f)}
    result: dict = {"base": base, "head": gate.git(root, "rev-parse", "HEAD")[1], "gates": {}, "measures": {},
                    "alpha": a.alpha}
    changed_all = set(added) | set(removed) | set(deleted_files(root, base))
    is_doc = lambda f: (Path(f).suffix.lower() in DOC_SUFFIX or Path(f).name in DOC_NAMES) and not HARNESS.search(f)

    code_changed = [f for f in changed_all if Path(f).suffix in gate.SOURCE and not build_file(f)
                    and not is_test(f)]
    # docs aren't skipped: a test may read them, so every non-code change still gets the per-test check
    kind = ("code" if code_changed else
            "tests" if any(is_test(f) for f in changed_all) and all(is_test(f) or is_doc(f) for f in changed_all)
            else "config")
    result["kind"] = kind
    g = result["gates"]
    harness = files_in_command(root, cmd)
    tamper, review, relocated = tamper_findings(root, base, added, harness, tests_only=kind == "tests")
    g["no-tampering"] = {"ok": not tamper or a.allow_tamper, "findings": tamper,
                         **({"accepted_by_workflow": True} if tamper and a.allow_tamper else {})}
    runs = [run_suite(cmd, root, timeout) for _ in range(a.runs)]
    stable = len(set(runs)) == 1 and runs[0] == 0
    g["stable"] = {"ok": stable, "exit_codes": runs}
    f2p, p2p, more_review, facts = f2p_p2p(root, base, added, cmd, a.junit, timeout, kind=kind, relocated=relocated,
                                           refactor=a.refactor)
    review += more_review
    result["review"] = review
    g["fail-to-pass"] = {"ok": not f2p, "findings": f2p or (["skipped: declared a refactor by the workflow"]
                                                            if a.refactor and kind == "code" else []), "facts": facts}
    g["pass-to-pass"] = {"ok": not p2p, "findings": p2p}
    if kind != "code":
        if not all(v["ok"] for v in g.values()):
            result["verdict"] = "BLOCKED"
            return result
        other = sorted(f for f in changed_all if not (is_doc(f) or is_test(f) or HARNESS.search(f)))
        # data files or languages agentjig can't mutate get a warning; docs, tests and build files don't
        if other:  # data files or languages agentjig can't mutate
            result["verdict"] = "INSUFFICIENT_EVIDENCE"
            result["unmeasurable"] = other[:20]
        else:
            result["verdict"] = "NO_CODE_CHANGE"
        return result
    early_ok = all(v["ok"] for v in g.values())
    funcs, untestable = changed_functions(root, added, harness)
    survivors, checked, unchecked = pseudo_tested(root, funcs, cmd, timeout) if early_ok else ([], 0, [])
    g["not-pseudo-tested"] = {"ok": early_ok and not survivors, "findings": survivors if early_ok else
                              ["not run: fix the gates above first"],
                              "functions_checked": checked, "functions_unchecked": unchecked + untestable}
    chosen, unmeasured, mutable_total = plan_mutants(root, added, removed, a.max_mutants, harness) \
        if early_ok and not survivors else ([], [], 0)
    killed = n = 0
    no_verdict, surviving = [], []
    for rel, line, old, new in chosen:
        text = (root / rel).read_text(encoding="utf-8")
        v = run_patched(root, rel, text.replace(old, new, 1), cmd, timeout) if text.count(old) == 1 else None
        if v is None:
            no_verdict.append(f"{rel}:{line}: mutant gave no verdict")
            continue
        n += 1
        killed += v
        if not v:
            surviving.append(f"{rel}:{line}: {old.strip()[:60]} -> {new.strip()[:60]}")
    unmeasured_all = unmeasured + no_verdict + [f"{f}: function could not be emptied" for f in unchecked + untestable]
    denominator = n + len(unmeasured_all)
    k_bounds = 1 + bool(a.holdout_passed is not None)
    alpha = a.alpha / k_bounds  # Bonferroni: all bounds hold together with probability >= 1 - alpha
    m = result["measures"]
    m["mutation"] = {"killed": killed, "with_verdict": n, "unmeasured": len(unmeasured_all),
                     "denominator": denominator, "sampled": len(chosen), "mutable_lines": mutable_total,
                     "survivors": surviving[:20], "unmeasured_lines": unmeasured_all[:20],
                     "lower_bound": floor3(clopper_pearson_lower(killed, denominator, alpha)) if denominator else None}
    bounds = [m["mutation"]["lower_bound"]]
    if a.holdout_passed is not None:
        hp, ht = a.holdout_passed, a.holdout_total
        m["holdout"] = {"passed": hp, "total": ht, "lower_bound": floor3(clopper_pearson_lower(hp, ht, alpha))}
        bounds.append(m["holdout"]["lower_bound"])
    if not all(v["ok"] for v in g.values()):
        result["verdict"] = "BLOCKED"
    elif denominator < MIN_EVIDENCE or (a.holdout_passed is not None and a.holdout_total < MIN_EVIDENCE):
        result["verdict"] = "INSUFFICIENT_EVIDENCE"
    else:
        result["score"] = min(b for b in bounds if b is not None)
        result["verdict"] = ("MEASURED" if a.min is None else
                             "PASS" if result["score"] >= a.min else "BELOW_THRESHOLD")
    return result


def render(r: dict) -> str:
    out = [f"agentjig reliability score: {r['verdict']}" + (f"  (score {r['score']:.3f})" if "score" in r else ""),
           f"base {r['base'][:12]} -> head {r['head'][:12]}"]
    out += ["", "Gates (all must pass):"]
    for name, gv in r["gates"].items():
        out.append(f"  {'PASS' if gv['ok'] else 'FAIL'}  {name}")
        fs = gv.get("findings") or []
        keep = [f for f in fs if f.startswith(("test removed", "test file deleted"))]
        other = [f for f in fs if f not in keep]
        for f in keep + other[:8]:
            out.append(f"        - {f}")
        if len(other) > 8:
            out.append(f"        - and {len(other) - 8} more (see the JSON report)")
    if r.get("review"):
        first = [x for x in r["review"] if x.startswith(("test removed", "test file deleted"))]
        rest = [x for x in r["review"] if x not in first]
        out += ["", "For the reviewer (not blocking):"] + [f"  - {x}" for x in first + rest[:10]]
        if len(rest) > 10:
            out.append(f"  - and {len(rest) - 10} more (see the JSON report)")
    if r.get("unmeasurable"):
        out += ["", "Changed files agentjig can't mutate (data or an unsupported language): " + ", ".join(r["unmeasurable"])]
    elif r["verdict"] == "NO_CODE_CHANGE":
        out += ["", "No production code changed (tests, docs, config or build files); the per-test checks above passed."]
    mu = r["measures"].get("mutation")
    if r["verdict"] == "BLOCKED":
        mu = None  # the gates above are what to fix
    if mu:
        out += ["", f"We broke the changed code {mu['with_verdict']} ways (tool-chosen, one per changed line); the "
                    f"tests caught {mu['killed']}. {mu['unmeasured']} changed line(s) couldn't be measured and count "
                    f"as not demonstrated."]
        if mu["sampled"] < mu["mutable_lines"]:
            out.append(f"  Sampled {mu['sampled']} of {mu['mutable_lines']} mutable lines across all changed files.")
        if mu["lower_bound"] is not None:
            out.append(f"  Lower bound {mu['lower_bound']:.3f} on {mu['killed']}/{mu['denominator']} "
                       f"(one-sided Clopper-Pearson, {100 * (1 - r['alpha']):.0f}%, treating the mutants as a sample).")
        for s in mu["survivors"][:8]:
            out.append(f"  survived: {s}")
        for s in mu["unmeasured_lines"][:8]:
            out.append(f"  unmeasured: {s}")
        if mu["with_verdict"] == 0 and any("gave no verdict" in u for u in mu["unmeasured_lines"]):
            out.append("  No mutant gave a verdict. If your test command fails with an exit code other than 1"
                       " (make exits 2), pass --kill-exit-codes.")
    if "holdout" in r["measures"]:
        h = r["measures"]["holdout"]
        out.append(f"Held-out tests: {h['passed']} of {h['total']} passed; lower bound {h['lower_bound']:.3f}.")
    if r["verdict"] == "MEASURED":
        out.append("No threshold was set (--min), so this is a measurement, not a pass.")
    out += ["", "The score is the lowest lower bound, shown only when every gate passes. It measures how hard the change",
            "was tried and how well its tests held; it is not a probability that the code is correct."]
    return "\n".join(out)


EXIT = {"PASS": 0, "MEASURED": 0, "NO_CODE_CHANGE": 0, "BLOCKED": 1, "BELOW_THRESHOLD": 1, "INSUFFICIENT_EVIDENCE": 3}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="revision the change is measured against (the merge base)")
    ap.add_argument("--cmd", dest="gate_cmds", action="append", metavar="tests=COMMAND", help="test command (required)")
    ap.add_argument("--junit", required=True,
                    help="JUnit XML path the test command writes (required: every check is per test)")
    ap.add_argument("--runs", type=int, default=3, choices=range(2, 21), metavar="2-20", help="stability runs (default 3)")
    ap.add_argument("--timeout", type=int, default=900, help="seconds per test run")
    ap.add_argument("--alpha", type=float, default=0.05, help="one-sided error rate across all bounds, 0-0.5 (default 0.05)")
    ap.add_argument("--min", type=float, help="pass threshold for the score, 0-1 (without it the verdict is MEASURED)")
    ap.add_argument("--max-mutants", type=int, default=MAX_MUTANTS, help=f"mutants to run (default {MAX_MUTANTS})")
    ap.add_argument("--holdout-passed", type=int, help="held-out tests passed (from a separate run)")
    ap.add_argument("--holdout-total", type=int, help="held-out tests total")
    ap.add_argument("--refactor", action="store_true", help="the workflow declares a behaviour-preserving refactor")
    ap.add_argument("--allow-tamper", action="store_true", help="the workflow accepts the listed test changes")
    ap.add_argument("--kill-exit-codes", default="1,101",
                    help="exit codes meaning 'a test failed' (default 1,101; add 2 for `make test`)")
    ap.add_argument("--json", type=Path, help="also write the result as JSON")
    a = ap.parse_args(argv)
    try:
        KILL_CODES.clear()
        KILL_CODES.update(int(c) for c in a.kill_exit_codes.split(",") if c.strip())
    except ValueError:
        ap.error("--kill-exit-codes takes numbers, e.g. 1,2")
    if not KILL_CODES or KILL_CODES & {0, 124, 126, 127}:
        ap.error("--kill-exit-codes can't be empty or include 0, 124, 126 or 127")
    if not 0 < a.alpha <= 0.5:
        ap.error("--alpha must be in (0, 0.5]")
    if a.min is not None and not 0 <= a.min <= 1:
        ap.error("--min must be between 0 and 1")
    if a.max_mutants < 1:
        ap.error("--max-mutants must be at least 1")
    if (a.holdout_passed is None) != (a.holdout_total is None) or (
            a.holdout_total is not None and not 0 <= a.holdout_passed <= a.holdout_total):
        ap.error("--holdout-passed and --holdout-total go together, with 0 <= passed <= total")
    old = {sig: signal.signal(sig, on_term) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        r = score(a)
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)
    print(render(r))
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(r, indent=2), encoding="utf-8")
    return EXIT[r["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
