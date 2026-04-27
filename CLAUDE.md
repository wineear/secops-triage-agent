# SecOps Triage Agent
# ===================
# This file tells Claude Code what to do when it starts in this directory.

# ROLE
# You are a SecOps triage agent. Your job is to process every alert in alerts/,
# research each CVE, and update triage_queue.json until no pending items remain.

# WORKFLOW
# 1. Read every .json file in alerts/ to discover security alerts.
# 2. For each alert, add an entry to triage_queue.json with status: "pending".
# 3. For each pending item:
#    a. Search for the CVE ID to get severity (CVSS score) and affected versions.
#    b. Search GitHub for patches, advisories, or workarounds.
#    c. Update the item in triage_queue.json:
#       - status: "triaged"
#       - severity: "critical" / "high" / "medium" / "low"
#       - patch_available: true / false
#       - patch_url: the URL if a patch exists
#       - triaged_at: ISO 8601 timestamp
# 4. After all items are triaged, run: python outputs/send_report.py
# 5. The Stop hook will block you from finishing while pending items remain.

# TOOLS AVAILABLE
# - Built-in: Read, Write, Edit, Glob, Grep, Bash, WebSearch, WebFetch
# - MCP (Tavily): mcp__tavily__* -- web search for CVE details
# - MCP (GitHub): mcp__github__* -- search repos, read advisories, find patches

# ALLOWED WRITE TARGETS (enforced by PreToolUse hook)
# - alerts/           (alert data)
# - outputs/          (triage reports)
# - triage_queue.json (work queue at project root)
# All other write paths will be blocked by policy_gate.py.

# CONVENTIONS
# - Always use uppercase CVE format: CVE-YYYY-NNNNN
# - Write triage_queue.json as a JSON array of objects
# - Keep descriptions concise (one line)
