#!/usr/bin/env node
// Cross-platform launcher for the agentjig guard (same command works under bash and PowerShell).
// Finds Python 3.11+, pipes the hook event to agentjig_guard.py, and relays its output and exit code.
// If no suitable Python exists, or the guard crashes (any exit other than 0 or 2), PreToolUse is DENIED
// (fail-closed): hosts treat other non-zero codes as a non-blocking error and would run the tool. Other events
// pass with a warning.
const { spawnSync } = require("child_process");
const path = require("path");

// tests only: the override needs AGENTJIG_TEST=1 too, so a stray AGENTJIG_GUARD_SCRIPT can't swap the guard out
const script = (process.env.AGENTJIG_TEST === "1" && process.env.AGENTJIG_GUARD_SCRIPT) || path.join(__dirname, "agentjig_guard.py");
const input = require("fs").readFileSync(0);
let event = "";
try { event = JSON.parse(input.toString() || "{}").hook_event_name || ""; } catch { /* guard reports it */ }

const candidates = process.platform === "win32"
  ? [["py", ["-3"]], ["python", []], ["python3", []]]
  : [["python3", []], ["python", []]];
const check = "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)";

for (const [exe, pre] of candidates) {
  const probe = spawnSync(exe, [...pre, "-c", check], { stdio: "ignore", timeout: 5000 });
  if (probe.status !== 0) continue;
  // PYTHONUTF8: on Windows, Python would decode piped stdin with the locale code page and crash on some UTF-8 text
  const r = spawnSync(exe, [...pre, script], { input, encoding: "utf8", timeout: 28000, maxBuffer: 8 << 20,
                                              env: { ...process.env, PYTHONUTF8: "1" } });
  if (r.error) break; // timeout or spawn failure: fall through to fail-closed below
  if (r.status === 0 || r.status === 2 || event !== "PreToolUse") {
    process.stdout.write(r.stdout || "");
    process.stderr.write(r.stderr || "");
    process.exit(r.status === null ? 2 : r.status);
  }
  process.stderr.write(r.stderr || "");
  deny(`agentjig guard crashed (exit ${r.status}): fail-closed.`);
}

function deny(reason) {
  process.stdout.write(JSON.stringify({ hookSpecificOutput: {
    hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: reason } }));
  process.exit(0);
}

const reason = "agentjig guard could not run (needs Python 3.11+ on PATH): fail-closed. " +
  "Install Python, or disable the agentjig-guard plugin if you don't want the guard.";
if (event === "PreToolUse") {
  deny(reason);
} else if (event === "SessionStart") {
  process.stdout.write("WARNING: " + reason);
}
process.exit(0);
