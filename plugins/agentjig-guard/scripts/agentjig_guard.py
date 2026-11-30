#!/usr/bin/env python3
"""agentjig guard: a Codex hook that stops common *mistakes* by an AI coding agent on a work laptop.

Events (see ../hooks/hooks.json; Codex user-level template: ../codex-hooks.template.json):
  SessionStart      prints a short policy summary into the session context
  UserPromptSubmit  blocks prompts containing known secret shapes
  PreToolUse        shell commands and file patches: blocks TLS-verification bypass, pipe-to-shell,
                    downloads/clones/pushes outside allowlisted hosts, unapproved packages, commits of
                    secrets/raw data, destructive deletes, security weakening, risky git config, and
                    changes to the guard, hooks or Codex configuration
Every decision is appended to a local audit log ($AGENTJIG_HOME/audit/YYYY-MM.jsonl, default ~/.agentjig).

Python 3.11+ standard library only. No network. PreToolUse fails CLOSED on internal error or when the
guard's own time budget runs out.

What it is NOT: an enforcement boundary. It reads command TEXT. Deliberately obfuscated commands can
evade it, and Codex itself says hooks are "a useful guardrail, not a complete enforcement boundary".
It catches the plausible mistakes an agent makes; endpoint security and the Codex sandbox do the rest.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import json
import os
import posixpath
import re
import subprocess
import sys
import time
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
# Policy + audit live in a stable per-user folder (a plugin's own folder is replaced on every update).
# Legacy Codex installs keep the allowlist next to the script; that file is still honoured.
AGENTJIG_HOME = Path(os.environ.get("AGENTJIG_HOME") or Path.home() / ".agentjig")
USER_ALLOW = next((p for p in (AGENTJIG_HOME / "guard.allow.json", HERE / "agentjig_guard.allow.json") if p.is_file()),
                  AGENTJIG_HOME / "guard.allow.json")   # user-level only: a repo can never widen the policy
AUDIT_DIR = AGENTJIG_HOME / "audit"
BUDGET_SECONDS = 20.0                              # hook timeout is 30 s; deny before Codex gives up
_deadline = [float("inf")]

SECRET_PATTERNS = {
    "openai-key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    "github-token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "github-pat": re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    "slack-token": re.compile(r"xox[bpas]-[A-Za-z0-9-]{10,}"),
    "aws-key-id": re.compile(r"AKIA[0-9A-Z]{16}"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "azure-conn-string": re.compile(r"(?i)AccountKey=[A-Za-z0-9+/=]{20,}"),
    "jwt": re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "url-credentials": re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@'\"]+:[^@\s/'\"]{3,}@"),
    "assigned-secret": re.compile(
        r"(?i)[\"']?(password|passwd|client_secret|api_key|secret)[\"']?\s*[:=]\s*[\"'][^\"'<>{}\s]{8,}[\"']"),
}
# Audit-log-only redactions (too broad to block on, harmless to redact).
REDACT_EXTRA = [
    re.compile(r"(?i)\b(password|pwd|passwd)\s*=\s*[^;\s\"']+"),
    re.compile(r"(?i)(\s-P\s+)(\"[^\"]*\"|'[^']*'|\S+)"),
]
TLS_BYPASS = [
    (re.compile(r"verify\s*=\s*False"), "requests/httpx verify=False"),
    (re.compile(r"NODE_TLS_REJECT_UNAUTHORIZED[\s=:\"']*0"), "NODE_TLS_REJECT_UNAUTHORIZED=0"),
    (re.compile(r"(?i)sslverify[\"'\s=:]+[\"']?(false|no|0|off)\b"), "git sslVerify off"),
    (re.compile(r"GIT_SSL_NO_VERIFY"), "GIT_SSL_NO_VERIFY"),
    (re.compile(r"(?i)strict-ssl[\"'\s=:]+[\"']?false"), "npm strict-ssl false"),
    (re.compile(r"(?i)trusted-host"), "pip trusted-host"),
    (re.compile(r"(?i)--allow-insecure-host"), "uv --allow-insecure-host"),
    (re.compile(r"PYTHONHTTPSVERIFY[\"'\s=:]+[\"']?0"), "PYTHONHTTPSVERIFY=0"),
    (re.compile(r"(?i)-SkipCertificateCheck\b"), "PowerShell -SkipCertificateCheck"),
    (re.compile(r"ServerCertificateValidationCallback"), ".NET certificate validation override"),
    (re.compile(r"(?i)--no-check-certificate\b"), "wget --no-check-certificate"),
    (re.compile(r"CERT_NONE|_create_unverified_context"), "Python ssl verification disabled"),
]
SECURITY_WEAKENING = [
    (re.compile(r"(?i)(^|\s)-(ep|exec|executionpolicy)[:\s]+[\"']?(bypass|unrestricted)"), "execution policy bypass (review the script, then Unblock-File)"),
    (re.compile(r"(?i)Set-ExecutionPolicy\b[^\n;]*\b(Bypass|Unrestricted)"), "execution policy weakening"),
    (re.compile(r"(?i)(Set|Add)-MpPreference\b[^\n;]*-(Disable|Exclusion)"), "weakening Microsoft Defender"),
    (re.compile(r"(?i)netsh\s+advfirewall\s+set\s+[^\n]*state\s+off|Set-NetFirewallProfile[^\n]*-Enabled\s+(False|\$false)"), "disabling the firewall"),
    (re.compile(r"(?i)--dangerously[-\w]*|--yolo\b|danger-full-access"), "a Codex sandbox/approval bypass flag"),
    (re.compile(r"(?i)(^|\s)-(EncodedCommand|enc|ec)\s+\S+"), "an encoded PowerShell command (cannot be inspected)"),
    (re.compile(r"(?i)\bcodex\b[^\n]*(\s-c\s|\s--config\b|\s--profile\b|\s-p\s)"), "running Codex with configuration overrides"),
    (re.compile(r"(?i)(\$env:)?CODEX_HOME\s*="), "changing CODEX_HOME"),
]
PIPE_TO_SHELL = [
    re.compile(r"(?i)\b(curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)\b[^\n;&]*\|\s*"
               r"(sh|bash|zsh|iex|Invoke-Expression|python\d*|py|pwsh|powershell|node)\b"),
    re.compile(r"(?i)\b(iex|Invoke-Expression)\b[^\n]*\b(irm|iwr|Invoke-RestMethod|Invoke-WebRequest|DownloadString|curl|wget)\b"),
    re.compile(r"(?i)\[scriptblock\]::Create\([^\n]*(irm|iwr|Invoke-RestMethod|Invoke-WebRequest|DownloadString)"),
    re.compile(r"(?i)(<|\$)\(\s*(curl|wget)\b"),
]
DOWNLOAD_HEADS = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod",
                  "start-bitstransfer", "certutil", "bitsadmin", "aria2c"}
READ_ONLY_HEADS = {"grep", "egrep", "fgrep", "rg", "ag", "findstr", "select-string", "sls", "cat", "type",
                   "get-content", "gc", "less", "more", "head", "tail", "which", "where", "get-command",
                   "gcm", "get-help", "help", "man", "ls", "dir", "get-childitem", "gci", "wc", "stat"}
URL = re.compile(r"(?:https?|ftps?)://[^\s'\"<>|;)`]+", re.I)
BARE_HOST = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?(/\S*)?$", re.I)
RAW_DATA_EXT = {".xlsx", ".xlsm", ".xls", ".xlsb", ".csv", ".mp4", ".m4a", ".mp3", ".wav", ".webm",
                ".mov", ".vtt", ".srt", ".docx", ".doc", ".pptx", ".ppt", ".pdf", ".msg", ".eml",
                ".dump", ".bak", ".pfx", ".pem", ".key", ".onnx", ".safetensors", ".gguf", ".pt", ".bin"}
CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".ps1", ".psm1", ".sh", ".cfg",
            ".ini", ".toml", ".yaml", ".yml", ".json", ".env", ".properties", ".gradle", ".xml", ".cs"}
# .agentjig: the guard's home AND a repo's gate state. Agents may write only plan docs (features/<f>/*.md);
# evidence, waivers, gate commands and the pause switch are written by gate.py or by people.
PROTECTED = re.compile(r"(?i)(agentjig_guard|(^|[\\/\s\"'=])\.agentjig(?![\w-])(?![\\/]features[\\/][\w-]+[\\/]([\w-]+\.md|threat\.json)(?![\w.\\/-]))|AGENTJIG_HOME|plugins[\\/](cache|data|marketplaces)[\\/][^\\/\s]*agentjig|"
                       r"\.claude[\\/]settings(\.local)?\.json|hooks\.json|[\\/]\.codex[\\/]hooks|^\.codex[\\/]hooks|"
                       r"\.codex[\\/](config|requirements)\.toml|requirements\.toml|\.git[\\/](config|hooks|info)\b|\.gitattributes)")
WRITE_VERBS = re.compile(r"(?i)(>|\btee\b|\brm\b|\bdel\b|\berase\b|Remove-Item|Clear-Content|Set-Content|"
                         r"Add-Content|Out-File|\bmv\b|\bmove\b|Move-Item|\bcp\b|\bcopy\b|Copy-Item|Rename-Item|"
                         r"New-Item|\bni\b|\bln\b|mklink|\btouch\b|\bmkdir\b|\btruncate\b|\bdd\b|\binstall\b|\brsync\b|write_text|write_bytes|writeFileSync|appendFile|\bopen\(|\brename\(|\breplace\(|copyfile|copy2|copytree|\blink\(|symlink|cpSync|copyFileSync|renameSync|\bgit\s+add\b|\bsed\s+-i|\bperl\s+-[a-z]*i|git\s+(checkout|restore)\b|"
                         r"\btruncate\b|\bchmod\b|icacls|attrib|open\(|WriteAllText|\bsc\b|\bac\b|"
                         r"\bnotepad\b|\bcode\b|\bvim?\b|\bnano\b|Set-ItemProperty)")
ROOT_NAMES = {"", "~", "$home", "${home}", "%userprofile%", "$env:userprofile", "${env:userprofile}",
              "c:\\users", "c:/users", "/users", "/home", "c:\\windows", "/etc", "/usr", "*"}
DRIVE = re.compile(r"^[a-z]:$", re.I)
DANGEROUS_GIT_CONFIG = re.compile(r"(?i)^(remote\..+\.(url|pushurl|receivepack|uploadpack|proxy)|remote\.pushdefault|"
                                  r"branch\..+\.(pushremote|remote)|url\..+\.(insteadof|pushinsteadof)|"
                                  r"core\.(fsmonitor|sshcommand|hookspath|gitproxy|askpass|pager|editor|attributesfile)|"
                                  r"filter\..+|diff\..+\.(textconv|command)|merge\..+\.driver|alias\..+|protocol\..+|"
                                  r"http\..*(sslverify|proxy)|https?\.proxy|credential\..*|include\.path|includeif\..+|"
                                  r"sequence\.editor|gpg\.program|ssh\.variant)$")
SENSITIVE_GIT = re.compile(r"(?i)\bgit(?:\.exe)?[\"']?\s+(?:\S+\s+)*?(push|commit|add|config|remote|clone|fetch|pull|submodule)\b")
KNOWN_GIT = set("""status log diff show add commit push pull fetch clone checkout switch branch merge rebase reset restore
stash tag remote config init rev-parse ls-files blame grep mv rm clean submodule worktree cherry-pick revert bisect describe
shortlog format-patch apply am archive gc fsck reflog notes help version range-diff whatchanged cat-file ls-tree ls-remote
symbolic-ref update-index rev-list for-each-ref maintenance sparse-checkout var check-ignore check-attr name-rev
merge-base show-ref cherry difftool mergetool count-objects verify-commit verify-tag""".split())
GIT_ENV = re.compile(r"(?i)(?:^|[\s;&(])(?:export\s+|set\s+|\$env:)?GIT_[A-Z_]+\s*=")
PLAIN_PREFIX = re.compile(r"^\s*(?:&|\(|call\b)\s*", re.I)
GIT_SAFE = ["-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-c", "core.attributesFile=",
            "-c", "diff.external=", "-c", "core.hooksPath="]  # never run repo-configured programs
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # attributes come from an empty tree -> no clean/smudge filters
DEFAULT_POLICY = {"download_hosts": [], "git_hosts": [], "packages": {"pypi": [], "npm": [], "winget": []},
                  "data_paths": ["tests/fixtures/**"],
                  "blocked_paths": ["knowledge/sources/**", "knowledge/extract/**"]}


def budget() -> None:
    if time.monotonic() > _deadline[0]:
        raise TimeoutError(f"guard exceeded its {BUDGET_SECONDS:.0f} s budget")


# ---------------- policy ----------------
def git(cwd: str, *args: str, inp: bytes | None = None) -> subprocess.CompletedProcess:
    budget()
    left = max(1.0, _deadline[0] - time.monotonic()) if _deadline[0] != float("inf") else 15
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}  # nothing inherited steers git
    env.update({"GIT_ATTR_SOURCE": EMPTY_TREE, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    try:
        return subprocess.run(["git", "-C", cwd, *GIT_SAFE, *_filter_off, *args], capture_output=True, input=inp,
                              env=env, timeout=min(15, left))
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(f"git did not answer in time ({' '.join(args[:2])})") from e


_filter_off: list[str] = []


def neutralize_filters(cwd: str) -> None:
    """Disable every configured clean/smudge/process filter (incl. ones selected by .git/info/attributes)."""
    _filter_off.clear()
    r = git(cwd, "config", "--name-only", "--get-regexp", r"^filter\.")
    names = {line.rsplit(".", 1)[0][len("filter."):] for line in r.stdout.decode(errors="replace").splitlines() if "." in line}
    for n in names:
        _filter_off.extend(["-c", f"filter.{n}.clean=", "-c", f"filter.{n}.smudge=", "-c", f"filter.{n}.process=",
                            "-c", f"filter.{n}.required=false"])


def git_root(cwd: str) -> str | None:
    try:
        r = git(cwd, "rev-parse", "--show-toplevel")
        return r.stdout.decode().strip() if r.returncode == 0 else None
    except TimeoutError:
        raise  # budget exhausted: fail closed, never "not a repo"
    except (OSError, subprocess.SubprocessError):
        return None


def load_policy() -> dict:
    pol = json.loads(json.dumps(DEFAULT_POLICY))
    if USER_ALLOW.is_file():
        data = json.loads(USER_ALLOW.read_text(encoding="utf-8-sig"))  # malformed -> exception -> fail closed
        for k in ("download_hosts", "git_hosts", "data_paths", "blocked_paths"):
            pol[k] += [str(x) for x in data.get(k, [])]
        for eco, names in data.get("packages", {}).items():
            pol["packages"].setdefault(eco, [])
            pol["packages"][eco] += [str(n) for n in names]
    pol["packages"]["pypi"] = [norm_pypi(n) for n in pol["packages"].get("pypi", [])]
    return pol


def norm_pypi(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def url_key(url: str) -> str:
    """'https://github.com/Org/Repo.git' / 'git@github.com:Org/Repo' -> 'github.com/org/repo'."""
    u = url.strip().strip("'\"")
    m = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", u)  # scp-like ssh
    if m:
        host, path = m.group(1), m.group(2)
    else:
        u = re.sub(r"^[a-z+]+://", "", u, flags=re.I)
        u = re.sub(r"^[^@/]*@", "", u)  # strip credentials/user
        host, _, path = u.partition("/")
        host = host.split(":")[0]
    path = re.sub(r"\.git$", "", path.split("?")[0].split("#")[0]).strip("/")
    return (host.lower() + ("/" + path.lower() if path else "")).rstrip("/")


def allowed(url: str, entries: list[str]) -> bool:
    if re.match(r"^[a-z][\w+.-]*::", url, re.I):
        return False  # remote helpers (ext::, fd::, ...) can run commands; never allowlisted
    key = url_key(url)
    if re.search(r"(^|/)\.\.?(/|$)|%2e|%2f|\\", key, re.I):
        return False  # path traversal / encoded separators never match an allowlist entry
    host = key.split("/")[0]
    if host in ("localhost", "127.0.0.1", "[::1]"):
        return True
    for e in entries:
        e = e.lower().strip().rstrip("/")
        if "/" in e:
            if key == e or key.startswith(e + "/"):
                return True
        elif host == e or host.endswith("." + e):
            return True
    return False


def path_match(path: str, globs: list[str]) -> bool:
    p = path.replace("\\", "/").lstrip("./")
    return any(fnmatch.fnmatch(p, g) or p.startswith(g.rstrip("*").rstrip("/") + "/") for g in globs)


# ---------------- parsing ----------------
def find_secrets(text: str) -> list[str]:
    return [label for label, pat in SECRET_PATTERNS.items() if pat.search(text)]


def redact(text: str) -> str:
    for label, pat in SECRET_PATTERNS.items():
        text = pat.sub(f"[REDACTED:{label}]", text)
    text = REDACT_EXTRA[0].sub(lambda m: m.group(1) + "=[REDACTED]", text)
    return REDACT_EXTRA[1].sub(lambda m: m.group(1) + "[REDACTED]", text)


def split_segments(cmd: str) -> list[str]:
    """Split on ; && || | and newlines, outside quotes."""
    out, cur, q, i = [], [], None, 0
    while i < len(cmd):
        c = cmd[i]
        if q:
            cur.append(c)
            if c == q:
                q = None
        elif c in "\"'":
            q = c
            cur.append(c)
        elif c in ";\n" or cmd.startswith(("&&", "||"), i) or (c == "|"):
            out.append("".join(cur))
            cur = []
            i += 2 if cmd.startswith(("&&", "||"), i) else 1
            continue
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return [s for s in out if s.strip()]


def strip_quoted(s: str) -> str:
    return re.sub(r"\"[^\"]*\"|'[^']*'", '""', s)


def tokens(seg: str) -> list[str]:
    return [t.strip("'\"") for t in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", seg)]


PREFIX = re.compile(r"^\s*(?:&|\.(?=\s)|\(|!|call\b|start\b(?:\s+/b)?|sudo\b|time\b|nohup\b|exec\b|command\b|builtin\b|"
                    r"timeout\s+(?:-\S+\s+)*\S+|nice(?:\s+-n\s*\S+)?|ionice(?:\s+-\S+)*|stdbuf(?:\s+-\S+)*|"
                    r"xargs(?:\s+-[a-zA-Z](?:\s*[^\s-]\S*)?)*)\s*", re.I)
ENV_ASSIGN = re.compile(r"^\s*(?:env\s+)?(?:[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|\S*)\s+)+")
SHELL_WRAP = re.compile(
    r"^\s*(?:cmd(?:\.exe)?\s+/[cks]|(?:powershell|pwsh)(?:\.exe)?(?:\s+-(?!c\b|command\b)[\w:]+(?:\s+(?!-)\S+)?)*\s+-(?:c|command)"
    r"|(?:ba|z|da)?sh(?:\.exe)?\s+-[a-z]*c|wsl(?:\.exe)?(?:\s+-e|\s+--)?)\s+(.+)$", re.I | re.S)


def strip_prefixes(seg: str) -> str:
    s = seg.strip()
    for _ in range(8):
        new = ENV_ASSIGN.sub("", PREFIX.sub("", s, count=1), count=1).strip()
        if new == s:
            break
        s = new
    return s.rstrip(")").strip()


def unwrap(cmd: str, depth: int = 0) -> list[str]:
    """The command plus every command string nested in cmd /c, powershell -Command, bash -c, wsl."""
    found = [cmd]
    if depth >= 4:
        return found
    for seg in split_segments(cmd):
        m = SHELL_WRAP.match(strip_prefixes(seg))
        if m:
            inner = m.group(1).strip()
            if len(inner) > 1 and inner[0] == inner[-1] and inner[0] in "\"'":
                inner = inner[1:-1]
            found += unwrap(inner, depth + 1)
    return found


def head(toks: list[str]) -> str:
    if not toks:
        return ""
    name = PureWindowsPath(toks[0]).name.lower()
    return re.sub(r"\.(exe|cmd|bat|ps1)$", "", name)


# ---------------- checks ----------------
def pkg_tokens(args: list[str], takes_value: set[str]) -> tuple[list[str], list[str]]:
    pkgs, flags, skip = [], [], False
    for t in args:
        if skip:
            skip = False
            continue
        if t.startswith("-"):
            flags.append(t)
            if t in takes_value:
                skip = True
            continue
        pkgs.append(t)
    return pkgs, flags


def npm_name(p: str) -> str:
    return ("@" + p[1:].split("@")[0]) if p.startswith("@") else p.split("@")[0]


def check_packages(toks: list[str], cwd: str, pol: dict) -> list[str]:
    out = []
    low = [re.sub(r"^pip\d+(\.\d+)?$", "pip3", x.lower()) for x in toks]
    if low[:3] in (["yarn", "global", "add"], ["pnpm", "add", "-g"]):
        low, toks = ["yarn", "add"] + low[3:], toks[:2] + toks[3:]
    pypi_ok = set(pol["packages"].get("pypi", []))
    npm_ok = set(pol["packages"].get("npm", []))

    def after(*words: str) -> list[str] | None:
        n = len(words)
        for i in range(len(low) - n + 1):
            if low[i:i + n] == list(words):
                return toks[i + n:]
        return None

    def py(name: str, how: str) -> None:
        n = norm_pypi(re.split(r"[\[<>=!~;@\s]", name)[0])
        if n and n not in pypi_ok and not Path(cwd, name).exists():
            out.append(f"Python package '{n}' is not on the approved list ({how}; see $oss-supply-chain)")

    def js(name: str, how: str) -> None:
        n = npm_name(name)
        if n and n not in npm_ok:
            out.append(f"npm package '{n}' is not on the approved list ({how}; see $oss-supply-chain)")

    args = after("pip", "install") if after("pip", "install") is not None else after("pip3", "install")
    if args is not None:
        pkgs, flags = pkg_tokens(args, {"-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-i",
                                        "--index-url", "--extra-index-url", "-f", "--find-links", "-t", "--target", "--prefix"})
        if any(f in ("-r", "--requirement") or f.startswith("--requirement=") for f in flags) and "--require-hashes" not in flags:
            out.append("pip install -r without --require-hashes (use a hash-locked file or `uv sync`)")
        if any(re.match(r"^(-i|--index-url|--extra-index-url|-f|--find-links)", f) for f in flags):
            out.append("custom package index/source on the command line (configure the approved mirror instead)")
        for p in pkgs:
            if p != ".":
                py(p, "pip install")
    for words, first_only in ((("uv", "add"), False), (("poetry", "add"), False), (("pipx", "install"), False),
                              (("uv", "tool", "install"), False), (("uv", "tool", "run"), True), (("uvx",), True),
                              (("pipx", "run"), True)):
        a = after(*words)
        if a is not None:
            pkgs, _ = pkg_tokens(a, {"--from", "--with", "--python", "-p", "--index", "--group", "--extra"})
            for p in (pkgs[:1] if first_only else pkgs):
                py(p, " ".join(words))
    for i, t in enumerate(low):  # uv run --with X / --with=X ; uvx --from X
        if t in ("--with", "--from") and i + 1 < len(toks):
            py(toks[i + 1], t)
        elif t.startswith(("--with=", "--from=")):
            py(toks[i].split("=", 1)[1], t.split("=")[0])
    for mgr in ("npm", "pnpm", "yarn", "bun"):
        for verb in ("install", "i", "add"):
            a = after(mgr, verb)
            if a is not None:
                pkgs, _ = pkg_tokens(a, {"--registry", "--prefix", "-w", "--workspace", "--filter"})
                for p in pkgs:
                    js(p, f"{mgr} {verb}")
        for verb in ("create", "init"):
            a = after(mgr, verb)
            if a is not None:
                pkgs, _ = pkg_tokens(a, set())
                if pkgs:
                    p = pkgs[0]
                    js(p.replace("/", "/create-", 1) if p.startswith("@") else "create-" + npm_name(p), f"{mgr} {verb}")
    for runner in (("npx",), ("pnpm", "dlx"), ("yarn", "dlx"), ("npm", "exec"), ("npm", "x"), ("bunx",), ("bun", "x")):
        a = after(*runner)
        if a is not None:
            pkgs, flags = pkg_tokens(a, {"-p", "--package"})
            explicit = [a[i + 1] for i, f in enumerate(a[:-1]) if f in ("-p", "--package")]
            for p in explicit:
                js(p, " ".join(runner))
            if pkgs and not explicit:
                name = npm_name(pkgs[0])
                local = any((Path(cwd) / "node_modules" / ".bin" / (name + ext)).exists() for ext in ("", ".cmd"))
                if not local:  # a locally installed bin was already vetted through the lockfile
                    js(pkgs[0], " ".join(runner))
    a = after("winget", "install")
    if a is not None:
        ids = [a[i + 1] for i, x in enumerate(a[:-1]) if x.lower() in ("--id", "-id")]
        ids += [x.split("=", 1)[1] for x in a if x.lower().startswith("--id=")]
        pkgs, _ = pkg_tokens(a, {"--id", "-id", "--source", "-s", "--version", "-v", "--scope"})
        approved = {x.lower() for x in pol["packages"].get("winget", [])}
        for p in ids or pkgs[:1]:
            if p.lower() not in approved:
                out.append(f"winget package '{p}' is not on the approved list (use the company software portal)")
    if after("choco", "install") is not None or after("scoop", "install") is not None:
        out.append("choco/scoop installs are not an approved channel (use the winget allowlist or the company portal)")
    return out


def check_download(toks: list[str], seg: str, pol: dict) -> list[str]:
    h, out = head(toks), []
    network_py = re.match(r"^(python\d*(\.\d+)?|py)$", h) and "-c" in toks and re.search(
        r"urlopen\(|urlretrieve\(|requests\.(get|post|put|request|Session)\b|httpx\.(get|post|stream|Client)\b|"
        r"http\.client\.HTTPS?Connection|socket\.create_connection", seg)
    if h in DOWNLOAD_HEADS or network_py:
        urls = URL.findall(seg)
        if h in DOWNLOAD_HEADS:
            outputs = {toks[k + 1] for k in range(1, len(toks) - 1) if toks[k] in ("-o", "--output", "-O", "-OutFile", "--output-document")}
            urls += ["http://" + t for t in toks[1:] if BARE_HOST.match(t) and not t.startswith("-")
                     and t not in outputs and not Path(t).exists()]
        if h == "curl" and any(re.match(r"^-[a-zA-Z]*k[a-zA-Z]*$", t) or t == "--insecure" for t in toks[1:]):
            out.append("TLS verification bypass: curl -k/--insecure")
        if not urls and (network_py or any(t.startswith(("$", "${")) or re.match(r"^%\w+%$", t) for t in toks[1:])):
            out.append("download whose destination cannot be verified (no literal URL)")
        for u in urls:
            if not allowed(u, pol["download_hosts"]):
                out.append(f"download from '{url_key(u)}' is not an allowlisted host")
    m = re.search(r"(?i)\b(hf|huggingface-cli)\s+download\s+(\S+)", seg)
    if m and not allowed(f"https://huggingface.co/{m.group(2)}", pol["download_hosts"]):
        out.append(f"model download 'huggingface.co/{m.group(2)}' is not allowlisted (model approval needed)")
    return out


def rewrite_url(url: str, here: str) -> str:
    """Apply url.<base>.pushInsteadOf / insteadOf the way git would for a push."""
    r = git(here, "config", "--get-regexp", r"^url\..*\.(pushinsteadof|insteadof)$")
    rules = []
    for line in r.stdout.decode(errors="replace").splitlines():
        key, _, prefix = line.partition(" ")
        kind = "push" if key.lower().endswith(".pushinsteadof") else "plain"
        base = key[4:key.lower().rfind(".")]
        rules.append((kind, prefix, base))
    for kind in ("push", "plain"):
        best = max((r for r in rules if r[0] == kind and url.startswith(r[1])), key=lambda r: len(r[1]), default=None)
        if best:
            return best[2] + url[len(best[1]):]
    return url


def push_remote(here: str, explicit: str | None) -> str:
    if explicit:
        return explicit
    br = git(here, "rev-parse", "--abbrev-ref", "HEAD").stdout.decode().strip()
    for key in (f"branch.{br}.pushRemote", "remote.pushDefault", f"branch.{br}.remote"):
        r = git(here, "config", "--get", key)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.decode().strip()
    return "origin"


def is_url(s: str) -> bool:
    return "://" in s or "::" in s or bool(re.match(r"^[\w.-]+@[\w.-]+:", s))


def check_git(toks: list[str], cwd: str, pol: dict) -> list[str]:
    out, i, here = [], 1, cwd
    risky_global = []
    while i < len(toks) and toks[i].startswith("-"):
        t = toks[i]
        if t.split("=")[0] in ("--git-dir", "--work-tree", "--config-env", "--exec-path", "--namespace",
                               "--super-prefix", "--attr-source"):
            risky_global.append(t.split("=")[0])
            i += 1 if "=" in t else 2
            continue
        if t == "-C" and i + 1 < len(toks):
            here = str((Path(here) / toks[i + 1]).resolve())  # each -C is relative to the previous one
            i += 2
        elif t == "-c" and i + 1 < len(toks):
            key = toks[i + 1].split("=", 1)[0]
            if DANGEROUS_GIT_CONFIG.match(key) or re.search(r"(?i)sslverify\s*=\s*(false|no|0|off)", toks[i + 1]):
                out.append(f"git -c {key} (overriding a security-relevant git setting)")
            i += 2
        else:
            i += 1
    if i >= len(toks):
        return out
    sub, rest = toks[i].lower(), toks[i + 1:]
    if sub in ("send-pack", "http-push", "subtree") or (sub == "lfs" and "push" in [x.lower() for x in rest]):
        if sub != "subtree" or any(x.lower() in ("push", "split") for x in rest):
            return out + [f"git {sub} can push to arbitrary remotes (use plain `git push` so the guard can check it)"]
    if sub not in KNOWN_GIT:
        r = git(here, "config", "--get", f"alias.{sub}")
        if r.returncode == 0:
            return out + [f"git alias '{sub}' (run the underlying git command so the guard can check it)"]
        if any(x.lower() in ("push", "commit", "add", "config", "remote") for x in rest):
            return out + [f"unrecognised git subcommand '{sub}' with a push/commit/config verb (blocked to be safe)"]
    if risky_global and sub in ("push", "commit", "add", "config", "remote", "clone", "fetch", "pull", "submodule"):
        return out + [f"git {sub} with {', '.join(risky_global)} (run git plainly in the repo so the guard can check it)"]
    if sub == "push":
        repo, pos, j = None, [], 0
        while j < len(rest):
            a = rest[j]
            if a == "--repo" and j + 1 < len(rest):
                repo, j = rest[j + 1], j + 2
                continue
            if a in ("-o", "--push-option", "--receive-pack", "--exec"):
                j += 2
                continue
            if a.startswith("--repo="):
                repo = a.split("=", 1)[1]
            elif not a.startswith("-"):
                pos.append(a)
            j += 1
        target = push_remote(here, repo or (pos[0] if pos else None))
        explicit = is_url(target)
        if explicit:
            url = rewrite_url(target, here)  # git applies (push)insteadOf to URLs given on the command line
        else:  # get-url --push already returns the final URL(s) git will use
            r = git(here, "remote", "get-url", "--push", "--all", target)
            if r.returncode != 0:
                return out + [f"git push: cannot resolve remote '{target}' (blocked to be safe)"]
            url = r.stdout.decode()
        for u in [x.strip() for x in url.splitlines() if x.strip()] or [url]:
            if not allowed(u, pol["git_hosts"]):
                out.append(f"git push to '{url_key(u)}' is not an allowlisted git host")
        refs = pos[1:] if (pos and not repo) else pos
        force = any(a in ("-f", "--force", "--force-with-lease") or a.startswith("--force-with-lease=")
                    or (re.match(r"^-[a-zA-Z]+$", a) and "f" in a) for a in rest) or any(p.startswith("+") for p in refs)
        cur = git(here, "symbolic-ref", "--short", "HEAD").stdout.decode().strip()  # works on unborn branches
        targets = [p.lstrip("+").split(":")[-1] for p in refs] or [cur]
        targets = [cur if t in ("HEAD", "@") else t.replace("refs/heads/", "") for t in targets]
        if force and any(x in ("main", "master", "") or x.endswith("/main") for x in targets):
            out.append("force push to main/master (or to the current branch implicitly)")
    elif sub == "remote" and rest and rest[0] in ("add", "set-url"):
        for u in [a for a in rest[1:] if not a.startswith("-")][1:2]:
            if not allowed(u, pol["git_hosts"]):
                out.append(f"git remote pointing to '{url_key(u)}' is not an allowlisted git host")
    elif sub == "config":
        value_flags = {"--file", "-f", "--blob", "--type", "--default", "--comment", "--value"}
        pos, j = [], 0
        while j < len(rest):
            a = rest[j]
            if a in value_flags:
                j += 2
                continue
            if not a.startswith("-"):
                pos.append(a)
            j += 1
        verb = pos[0].lower() if pos and pos[0].lower() in ("set", "unset", "get", "list", "rename-section",
                                                             "remove-section", "edit") else None
        if verb:
            pos = pos[1:]
        reading = verb in ("get", "list") or any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l",
                                                       "--show-origin") for a in rest)
        if verb in ("edit", "rename-section", "remove-section") or any(a in ("-e", "--edit") for a in rest):
            out.append("git config edit/section changes (security-relevant git settings; do it yourself if intended)")
        if pos and not reading and (len(pos) >= 2 or verb == "unset" or any(a.startswith("--unset") for a in rest)):
            key = pos[0]
            if DANGEROUS_GIT_CONFIG.match(key):
                value = pos[1] if len(pos) > 1 else ""
                ok = re.match(r"(?i)^remote\..+\.(url|pushurl)$", key) and allowed(value, pol["git_hosts"])
                if not ok:
                    out.append(f"git config {key} (security-relevant git setting; change it yourself if intended)")
    elif sub in ("clone", "fetch", "pull") or (sub == "submodule" and rest[:1] == ["add"]):
        for u in [a for a in rest if is_url(a)]:
            if not (allowed(u, pol["git_hosts"]) or allowed(u, pol["download_hosts"])):
                out.append(f"git {sub} from '{url_key(u)}' is not allowlisted")
    elif sub == "clean" and any(re.match(r"^-[a-zA-Z]*[xX]", a) for a in rest):
        out.append("git clean -x deletes git-ignored files (e.g. knowledge/sources, .env)")
    elif sub in ("add", "commit"):
        out += check_staging(sub, rest, here, pol)
    return out


def file_problems(rel: str, data: bytes | None, pol: dict) -> list[str]:
    out = []
    if path_match(rel, pol["blocked_paths"]):
        out.append(f"'{rel}' is in a blocked path (raw sources/extracts never go into git)")
    ext = Path(rel).suffix.lower()
    if ext in RAW_DATA_EXT and not path_match(rel, pol["data_paths"]):
        out.append(f"'{rel}' looks like raw data/media/model weights ({ext}); keep it out of git")
    if data is not None:
        for label in find_secrets(data[:2_000_000].decode("utf-8", errors="replace")):
            out.append(f"'{rel}' contains a secret-shaped string ({label})")
    return out


def index_blobs(root: str, rels: list[str]) -> dict[str, bytes]:
    """Staged content of `rels`, read with ONE git cat-file process (fast on big commits)."""
    entries: dict[str, str] = {}
    for k in range(0, len(rels), 500):
        r = git(root, "ls-files", "--stage", "-z", "--", *rels[k:k + 500])
        for rec in r.stdout.split(b"\0"):
            if b"\t" in rec:
                meta, path = rec.split(b"\t", 1)
                entries[path.decode(errors="replace")] = meta.split()[1].decode()
    if not entries:
        return {}
    r = git(root, "cat-file", "--batch", inp=("\n".join(entries.values()) + "\n").encode())
    data, i, blobs = r.stdout, 0, {}
    for path in entries:
        nl = data.index(b"\n", i)
        hdr = data[i:nl].split()
        if len(hdr) < 3:
            i = nl + 1
            continue
        size = int(hdr[2])
        blobs[path] = data[nl + 1: nl + 1 + min(size, 2_000_000)]
        i = nl + 1 + size + 1
    return blobs


def expand_paths(paths: list[str], here: str, rootp: Path) -> list[str]:
    out = []
    for p in paths:
        full = (Path(here) / p).resolve()
        cands = [f for f in full.rglob("*") if f.is_file()][:5000] if full.is_dir() else [full]
        for f in cands:
            budget()
            try:
                rel = f.relative_to(rootp).as_posix()
            except ValueError:
                rel = p
            if not rel.startswith(".git/"):
                out.append(rel)
    return out


COMMIT_VALUE_FLAGS = {"-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message",
                      "-t", "--template", "--author", "--date", "--cleanup", "--fixup", "--squash", "--trailer"}


def check_staging(sub: str, rest: list[str], here: str, pol: dict) -> list[str]:
    root = git_root(here)
    if not root:
        return []
    rootp = Path(root).resolve()
    neutralize_filters(root)
    from_index: list[str] = []
    from_worktree: list[str] = []
    if sub == "commit":
        pathspecs, all_flag, j, after_dd = [], False, 0, False
        while j < len(rest):
            a = rest[j]
            if after_dd:
                pathspecs.append(a)
            elif a == "--":
                after_dd = True
            elif a in COMMIT_VALUE_FLAGS:
                j += 1
            elif a == "--all":
                all_flag = True
            elif a.startswith("--"):
                pass
            elif a.startswith("-") and len(a) > 1:
                for ch in a[1:]:  # short cluster like -qam: stop at the first value-taking flag
                    if ch == "a":
                        all_flag = True
                    if ch in "mFCct":
                        if a.endswith(ch):
                            j += 1  # value is the next token
                        break
            else:
                pathspecs.append(a)
            j += 1
        r = git(root, "diff", "--cached", "--name-only", "-z")
        from_index += [f for f in r.stdout.decode(errors="replace").split("\0") if f]
        if all_flag:
            r = git(root, "diff", "--name-only", "-z")
            from_worktree += [f for f in r.stdout.decode(errors="replace").split("\0") if f]
        if pathspecs:
            from_worktree += expand_paths(pathspecs, here, rootp)
    else:  # add
        paths = [a for a in rest if not a.startswith("-")]
        force = any(a in ("-f", "--force") for a in rest)
        if any(a in ("-A", "--all", "-u", "--update") for a in rest) or "." in paths or not paths:
            r = git(root, "status", "--porcelain", "-z", "--untracked-files=all", *(["--ignored"] if force else []))
            from_worktree += [e[3:] for e in r.stdout.decode(errors="replace").split("\0") if len(e) > 3]
        else:
            from_worktree += expand_paths(paths, here, rootp)
    out: list[str] = []
    wt = list(dict.fromkeys(from_worktree))
    idx = [f for f in dict.fromkeys(from_index) if f not in set(wt)]
    blobs = index_blobs(root, idx)
    for rel in idx:
        out += file_problems(rel, blobs.get(rel), pol)
    for rel in wt:
        budget()
        f = rootp / rel
        data = f.read_bytes() if f.is_file() and f.stat().st_size < 50_000_000 else None
        out += file_problems(rel, data, pol)
    return out


def check_destructive(toks: list[str]) -> list[str]:
    h = head(toks)
    recursive = any(re.match(r"^-[a-zA-Z]*[rR]", a) or a.lower() in ("-recurse", "/s", "--recursive") for a in toks[1:])
    if h in ("rm", "del", "rd", "rmdir", "remove-item", "ri", "erase") and recursive:
        for a in toks[1:]:
            if a.startswith("-") or re.match(r"^/[a-zA-Z]$", a):
                continue
            t = re.sub(r"[\\/]+\*?$", "", a.strip()).lower()
            if t in ROOT_NAMES or DRIVE.match(t):
                return [f"recursive delete of '{a}'"]
    if h in ("format", "format.com", "diskpart") or (h == "reg" and len(toks) > 1 and toks[1].lower() == "delete"):
        return [f"system-level destructive command '{h}'"]
    return []


def check_command(cmd: str, cwd: str, pol: dict) -> list[str]:
    reasons: list[str] = []
    strings = unwrap(cmd)
    if len(strings) > 1 and any(SENSITIVE_GIT.search(x) for x in strings[1:]):
        reasons.append("git push/commit/add/config inside a shell wrapper (run git directly so the guard can check it)")
    if GIT_ENV.search(strip_quoted(cmd)):
        reasons.append("setting GIT_* environment variables (they redirect what git reads and where it pushes)")
    for s in strings:
        budget()
        bare = strip_quoted(s)
        reasons += [f"security weakening: {label}" for pat, label in SECURITY_WEAKENING if pat.search(bare)]
        if any(p.search(bare) for p in PIPE_TO_SHELL):
            reasons.append("downloaded content piped into a shell/interpreter")
        if re.search(r"(?i)Net\.WebClient|\bWebClient\b", bare) and re.search(r"(?i)Download(File|String|Data)", bare):
            urls = URL.findall(s)
            reasons += ["WebClient download without a literal URL"] if not urls else \
                [f"download from '{url_key(u)}' is not an allowlisted host" for u in urls if not allowed(u, pol["download_hosts"])]
        fm = re.search(r"(?i)\bfind\s+(\S+)[^|;\n]*\s(-delete|-exec\s+rm\b)", bare)
        if fm and (re.sub(r"[\\/]+\*?$", "", fm.group(1)).lower() in ROOT_NAMES or DRIVE.match(re.sub(r"[\\/]+\*?$", "", fm.group(1)))):
            reasons.append(f"recursive delete of '{fm.group(1)}' via find")
        if re.search(r"(?i)(gci|get-childitem|ls|dir)\s+\S+[^|\n]*\|\s*(remove-item|ri|rm|del)\b[^\n]*-recurse", bare):
            tgt = re.search(r"(?i)(?:gci|get-childitem|ls|dir)\s+(\S+)", bare).group(1)
            if re.sub(r"[\\/]+\*?$", "", tgt).lower() in ROOT_NAMES or DRIVE.match(re.sub(r"[\\/]+\*?$", "", tgt)):
                reasons.append(f"recursive delete of '{tgt}' via pipeline")
        if re.search(r"(?i)\bgh\s+(repo\s+create|gist\s+create|release\s+create|repo\s+edit\s+[^\n]*--visibility)", bare):
            reasons.append("creating or publishing repos/gists/releases is a human action")
        in_state = PROTECTED.search(cwd.replace("\\", "/") + "/") or touches_own_files(cwd)
        if (PROTECTED.search(s) or touches_own_files(s) or in_state) and WRITE_VERBS.search(s):
            reasons.append("modifying the guard, hooks, or Codex config is a human action")
        if re.search(r"(?i)\bgate\.py\b[^|;&]*\b(waive|pause)\b", s):
            reasons.append("waiving a production gate or pausing the gate check is a human action")
        seal_ref = re.search(r"(?i)(refs[\\/])?notes[\\/]agentjig|--ref[=\s]+[\"']?(refs/notes/)?agentjig\b|"
                             r"notesref\s*=\s*[\"']?(refs/notes/)?agentjig\b", s)
        # options are disjoint (a -C/-c value can't start with "-"), so matching stays linear (CodeQL py/redos)
        notes_write = re.search(r"(?i)\bgit(\.exe)?\b[\"']?(?:\s+(?:-[Cc]\s+[^\s-]\S*|-[\w-]+(?:=\S*)?))*\s+notes\b(\s+--ref[=\s]+\S+)?"
                                r"\s+(add|append|copy|edit|merge|remove|prune|get-ref)\b", s)
        ref_write = re.search(r"(?i)\b(update-ref|symbolic-ref|fast-import)\b|(^|\s)(?!\+?refs/notes/agentjig:)\+?\S+:\+?refs/notes/agentjig\b|"
                              r"\bfetch\b(\s+-\S+)*\s+(?!origin\b)[^\s-]\S*\s+.*:\+?refs/notes/agentjig\b", s) \
            or (WRITE_VERBS.search(s) and re.search(r"(?i)\.git[\\/](refs[\\/]notes|packed-refs)", s))
        # same disjoint-option prefix as notes_write, so `git -C repo fast-import` matches and a commit message doesn't
        # -C/-c values may be quoted with spaces ("my dir"); a quoted value can't contain its own quote, so still linear
        git_fast_import = re.search(r"(?i)\bgit-fast-import\b|\bgit(\.exe)?\b[\"']?(?:\s+(?:-[Cc]\s+(?:\"[^\"]*\"|'[^']*'|[^\s\"'-]\S*)|-[\w-]+(?:=\S*)?))*\s+fast-import\b", s)
        if re.search(r"(?i)\S*:\+?refs/notes/\S*\*", s) or git_fast_import or (
                WRITE_VERBS.search(s) and re.search(r"(?i)\.git[\\/](refs[\\/]notes|packed-refs)", s)):
            reasons.append("writing agentjig seals directly is not allowed; `gate.py seal` writes them")
        if seal_ref and (notes_write or ref_write):
            reasons.append("writing agentjig seals directly is not allowed; `gate.py seal` writes them")
        here, here_known, stack = cwd, True, []
        for seg in split_segments(s):
            stripped = strip_prefixes(seg)
            if SHELL_WRAP.match(stripped):
                continue  # analysed via unwrap()
            toks = tokens(stripped)
            h = head(toks)
            seg_bare = strip_quoted(seg)
            if SENSITIVE_GIT.search(seg_bare) and h == "git" and PLAIN_PREFIX.sub("", seg.strip()).rstrip(")").strip() != stripped:
                reasons.append("git push/commit/add/config behind a wrapper or prefix (run git directly so the guard can check it)")
                continue
            if SENSITIVE_GIT.search(seg_bare) and h != "git":
                reasons.append(f"git push/commit/add/config run through '{h}' (run git directly so the guard can check it)")
                continue
            if h in ("popd", "pop-location"):
                here, here_known = stack.pop() if stack else (cwd, False)
                continue
            if h in ("cd", "chdir", "set-location", "sl", "pushd", "push-location"):
                if h in ("pushd", "push-location"):
                    stack.append((here, here_known))
                args = [t for t in toks[1:] if not t.startswith("-")]
                dest = args[0] if args else "~"
                if re.search(r"[$%`]|^~", dest):
                    here_known = False
                else:
                    here = str((Path(here) / dest).resolve())
                continue
            if h == "git" and not here_known and re.search(r"(?i)\b(push|commit|add|config|remote)\b", stripped):
                reasons.append("git command after a directory change the guard can't resolve (blocked to be safe)")
                continue
            read_only = h in READ_ONLY_HEADS and ">" not in strip_quoted(stripped)
            if h == "git":
                reasons += check_git(toks, here, pol)
                continue
            if not read_only:
                tls_text = strip_quoted(stripped) if h in ("echo", "write-output", "printf", "write-host") else stripped
                reasons += [f"TLS verification bypass: {label}" for pat, label in TLS_BYPASS if pat.search(tls_text)]
                reasons += check_download(toks, stripped, pol)
                reasons += check_packages(toks, here, pol)
                reasons += check_destructive(toks)
    return list(dict.fromkeys(reasons))


def _own_paths() -> list[str]:
    """The guard's actual home and script folders, as normalized lowercase strings (whatever AGENTJIG_HOME is)."""
    out = set()
    for p in (AGENTJIG_HOME, HERE, USER_ALLOW):  # the allow file itself, never its whole parent folder
        p = Path(p).expanduser()
        for form in (p, p.resolve()):  # both spellings: /tmp vs /private/tmp, symlinked homes
            out.add(str(form).replace("\\", "/").rstrip("/").lower())
    return [o for o in out if len(o) > 3]  # never match on a bare root such as "/" or "c:"


def touches_own_files(text: str) -> bool:
    t = text.replace("\\", "/").lower()
    return any(o and o in t for o in _own_paths())


def check_patch(patch: str, pol: dict, cwd: str | None = None) -> list[str]:
    reasons, current, ext = [], None, ""
    for line in patch.splitlines():
        m = re.match(r"^\*\*\* (Add|Update|Delete) File: (.+)$|^\*\*\* Move to: (.+)$", line)
        if m:
            current = (m.group(2) or m.group(3)).strip()
            current = posixpath.normpath(current.replace("\\", "/"))  # x.md/../evidence.json -> evidence.json
            ext = Path(current).suffix.lower()
            try:
                p = Path(current).expanduser()
                resolved = str((p if p.is_absolute() or not cwd else Path(cwd) / p).resolve())
            except OSError:
                resolved = current
            if (PROTECTED.search(current.replace("\\", "/")) or PROTECTED.search("/" + current)
                    or PROTECTED.search(resolved.replace("\\", "/")) or touches_own_files(current) or touches_own_files(resolved)):
                reasons.append(f"editing '{current}' (guard/hooks/Codex config) is a human action")
            if path_match(current, pol["blocked_paths"]):
                reasons.append(f"'{current}' is in a blocked path")
            continue
        if line.startswith("+") and not line.startswith("+++"):
            added = line[1:]
            for label in find_secrets(added):
                reasons.append(f"secret-shaped string ({label}) added to '{current}'")
            if ext in CODE_EXT:
                reasons += [f"TLS verification bypass ({label}) added to '{current}'"
                            for pat, label in TLS_BYPASS if pat.search(added)]
    return list(dict.fromkeys(reasons))


# ---------------- hook plumbing ----------------
def audit(event: dict, decision: str, reasons: list[str]) -> None:
    try:
        AUDIT_DIR.mkdir(parents=True, exist_ok=True)  # fresh install: ~/.agentjig may not exist yet
        ti = event.get("tool_input") or {}
        raw = ti.get("command") if isinstance(ti, dict) else None
        raw = raw if isinstance(raw, str) else (event.get("prompt") or json.dumps(ti)[:400])
        rec = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "event": event.get("hook_event_name"), "tool": event.get("tool_name"),
               "decision": decision, "reasons": [redact(r) for r in reasons], "cwd": event.get("cwd"),
               "session": event.get("session_id"), "input": redact(str(raw))[:400]}
        with (AUDIT_DIR / f"{dt.datetime.now(dt.timezone.utc):%Y-%m}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass  # auditing must never be the reason a safe action fails


def deny_pretool(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def command_text(ti) -> str | None:
    path = (ti.get("file_path") or ti.get("notebook_path")) if isinstance(ti, dict) else None
    if path and "command" not in ti:
        # Claude Code Edit / Write / MultiEdit / NotebookEdit: express the change as a patch the checker understands
        chunks = [ti.get("content"), ti.get("new_string"), ti.get("new_source")]
        chunks += [e.get("new_string") for e in ti.get("edits") or [] if isinstance(e, dict)]
        added = "\n".join(f"+{line}" for c in chunks if isinstance(c, str) for line in c.splitlines())
        return f"*** Begin Patch\n*** Update File: {path}\n{added}\n*** End Patch\n"
    cmd = ti.get("command") if isinstance(ti, dict) else None
    if isinstance(cmd, list):
        return " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd)
    return cmd if isinstance(cmd, str) else None


def handle(event: dict) -> tuple[dict | str | None, str, list[str]]:
    name = event.get("hook_event_name", "")
    cwd = event.get("cwd") or os.getcwd()
    _deadline[0] = time.monotonic() + BUDGET_SECONDS
    if name == "SessionStart":
        return ("agentjig guard is active. Blocked without asking: TLS-verification bypass, pipe-to-shell, "
                "downloads/clones/pushes to non-allowlisted hosts, packages not on the approved list, "
                "committing secrets/raw data/knowledge sources, destructive deletes, security-relevant git config, "
                "and edits to the guard, hooks or Codex config. If you need one of these, explain why and ask "
                "the user to approve it and update the allowlist themselves."), "info", []
    if name == "UserPromptSubmit":
        found = find_secrets(event.get("prompt") or "")
        if found:
            reasons = [f"your prompt contains a secret-shaped string ({', '.join(found)}). Remove it; "
                       "secrets never go into prompts"]
            return {"decision": "block", "reason": reasons[0]}, "deny", reasons
        return None, "allow", []
    if name == "PreToolUse":
        pol = load_policy()
        cmd = command_text(event.get("tool_input"))
        tool = event.get("tool_name", "")
        if cmd is None:
            reasons = [f"could not read the {tool or 'tool'} input (fail-closed)"]
            return deny_pretool("agentjig guard: " + reasons[0]), "deny", reasons
        is_patch = tool in ("apply_patch", "Edit", "Write", "MultiEdit", "NotebookEdit") or cmd.lstrip().startswith("*** Begin Patch")
        reasons = check_patch(cmd, pol, cwd) if is_patch else check_command(cmd, cwd, pol)
        if reasons:
            msg = "agentjig guard blocked this: " + "; ".join(reasons) + \
                  ". If it's genuinely needed, explain why to the user; only they can approve it and update the allowlist."
            return deny_pretool(msg), "deny", reasons
        return None, "allow", []
    return None, "ignored", []


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw or "{}")
    except json.JSONDecodeError:
        print("agentjig guard: unreadable hook input (fail-closed)", file=sys.stderr)
        return 2  # exit 2 blocks PreToolUse and UserPromptSubmit
    name = event.get("hook_event_name", "")
    try:
        out, decision, reasons = handle(event)
    except Exception as e:  # noqa: BLE001 - fail closed on anything unexpected, including the time budget
        reasons = [f"internal error {type(e).__name__}: {e}"]
        audit(event, "error", reasons)
        if name == "PreToolUse":
            print(json.dumps(deny_pretool("agentjig guard internal error (fail-closed): " + redact(reasons[0]) +
                                          ". Ask the user to check the guard or its allowlist JSON.")))
        elif name == "UserPromptSubmit":
            print(json.dumps({"systemMessage": "agentjig guard error (prompt allowed): " + reasons[0]}))
        return 0
    audit(event, decision, reasons)
    if isinstance(out, dict):
        print(json.dumps(out))
    elif isinstance(out, str):
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
