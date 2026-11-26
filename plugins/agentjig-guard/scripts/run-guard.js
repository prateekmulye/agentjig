#!/usr/bin/env node
// Cross-platform launcher for the agentjig guard (same command works under bash and PowerShell).
// Finds Python 3.11+, pipes the hook event to agentjig_guard.py, and relays its output and exit code.
// If no suitable Python exists, PreToolUse is DENIED (fail-closed); other events pass with a warning.
const { spawnSync } = require("child_process");
const path = require("path");

const script = path.join(__dirname, "agentjig_guard.py");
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
  const r = spawnSync(exe, [...pre, script], { input, encoding: "utf8", timeout: 28000, maxBuffer: 8 << 20 });
  if (r.error) break; // timeout or spawn failure: fall through to fail-closed below
  process.stdout.write(r.stdout || "");
  process.stderr.write(r.stderr || "");
  process.exit(r.status === null ? 2 : r.status);
}

const reason = "agentjig guard could not run (needs Python 3.11+ on PATH): fail-closed. " +
  "Install Python, or disable the agentjig-guard plugin if you don't want the guard.";
if (event === "PreToolUse") {
  process.stdout.write(JSON.stringify({ hookSpecificOutput: {
    hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: reason } }));
} else if (event === "SessionStart") {
  process.stdout.write("WARNING: " + reason);
}
process.exit(0);
