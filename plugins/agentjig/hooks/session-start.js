#!/usr/bin/env node
// agentjig SessionStart hook: injects the using-agentjig skill as session context.
// Read-only: no network, no file writes. Works under bash and PowerShell (invoked as `node <path>`).
const fs = require("fs");
const path = require("path");

const skill = path.join(__dirname, "..", "skills", "using-agentjig", "SKILL.md");
let text;
try {
  text = fs.readFileSync(skill, "utf8").replace(/^---[\s\S]*?---\s*/, ""); // drop frontmatter
} catch {
  process.exit(0); // never break a session over missing context
}
process.stdout.write(JSON.stringify({
  hookSpecificOutput: {
    hookEventName: "SessionStart",
    additionalContext: "<agentjig>\n" + text.trim() + "\n</agentjig>",
  },
}));
