#!/usr/bin/env node
// agentjig Stop hook: refuses "done" while the active feature has open production gates.
// Finds Python 3.11+, runs gate.py hook-stop, relays its JSON. No Python or no active feature: lets the turn end.
// Always prints JSON (Codex requires JSON on stdout for Stop). Same command under bash, PowerShell and cmd.
const { spawnSync } = require("child_process");
const path = require("path");

const gate = path.join(__dirname, "..", "skills", "production-gates", "scripts", "gate.py");
const input = require("fs").readFileSync(0);
const candidates = process.platform === "win32"
  ? [["py", ["-3"]], ["python", []], ["python3", []]]
  : [["python3", []], ["python", []]];
const check = "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)";

for (const [exe, pre] of candidates) {
  if (spawnSync(exe, [...pre, "-c", check], { stdio: "ignore", timeout: 5000 }).status !== 0) continue;
  const r = spawnSync(exe, [...pre, gate, "hook-stop"], { input, encoding: "utf8", timeout: 110000, maxBuffer: 8 << 20 });
  const out = (r.stdout || "").trim();
  if (!r.error && r.status === 0 && out.startsWith("{")) {
    process.stdout.write(out);
    process.exit(0);
  }
  process.stdout.write(JSON.stringify({ systemMessage: "agentjig gates could not run: " +
    String(r.error || r.stderr || "no output").slice(0, 300) }));
  process.exit(0);
}
process.stdout.write(JSON.stringify({ systemMessage: "agentjig gates need Python 3.11+ on PATH; production gates were not checked." }));
