# SecOps Triage Agent — Implementation Plan

## 1. What This Project Does

A Claude Code agent that triages security alerts from local files. It reads alert logs,
looks up CVE details online, checks GitHub for patches, marks each alert as triaged,
and sends a summary report when done. **Three hooks** enforce rules automatically:

- **Stop hook** — prevents Claude from stopping while alerts are still pending
- **PostToolUse hook** — normalizes CVE data after every tool call
- **PreToolUse hook** — blocks writes outside allowed folders

---

## 2. Folder Structure

```
SecOps Triage/
│
├── .claude/
│   ├── settings.json            # Hook configuration + MCP server definitions
│   └── hooks/
│       ├── check_queue.py       # Stop hook — blocks stop if pending alerts remain
│       ├── normalize_output.py  # PostToolUse hook — normalizes CVE format in results
│       └── policy_gate.py       # PreToolUse hook — blocks writes outside allowed dirs
│
├── alerts/
│   ├── sample_alert_1.json      # Mock alert: a critical CVE with known patch
│   └── sample_alert_2.json      # Mock alert: a medium CVE with no patch yet
│
├── outputs/
│   └── (triage reports land here)
│
├── triage_queue.json            # The agent's work queue (starts as empty array)
├── agent.py                     # Runner script — explains the agentic flow step by step
├── .env.example                 # Template for API keys (never committed with real keys)
├── .gitignore                   # Ignores .env, triage_queue.json, and outputs/
├── README.md                    # Full explanation of the project and how hooks work
└── PLAN.md                      # This file
```

---

## 3. What Each File Does

### `.claude/settings.json`
Central configuration file. Contains two sections:
1. **`hooks`** — registers all three hooks (Stop, PostToolUse, PreToolUse) with their
   matchers, commands, and timeouts.
2. **`mcpServers`** — declares the four MCP tool servers (filesystem, web search,
   GitHub, Slack/mock-email).

### `.claude/hooks/check_queue.py` (Stop Hook)
- **Triggered:** every time Claude tries to finish its response (the `Stop` event).
- **Reads** `triage_queue.json` from stdin's `cwd` field.
- **Logic:** counts items with `"status": "pending"`. If count > 0, outputs JSON:
  ```json
  { "decision": "block", "reason": "3 alerts still pending — continue triage" }
  ```
  If count == 0, exits with code 0 and no output (allows the stop).
- **Learning concept:** This is what makes the agent *agentic* — it can't quit early.

### `.claude/hooks/normalize_output.py` (PostToolUse Hook)
- **Triggered:** after every `mcp__filesystem__*` or `mcp__web_search__*` tool call.
- **Receives** the tool's response via stdin JSON (`tool_response` field).
- **Logic:**
  1. Finds all CVE references (regex: `cve-\d{4}-\d{4,7}`) and uppercases them.
  2. Strips leading/trailing whitespace from description fields.
  3. Outputs JSON with the cleaned data as `additionalContext`.
- **Learning concept:** PostToolUse hooks let you intercept and enrich tool results
  before Claude sees them.

### `.claude/hooks/policy_gate.py` (PreToolUse Hook)
- **Triggered:** before any `Bash`, `Write`, `Edit`, or `mcp__filesystem__write_file` call.
- **Receives** the tool input via stdin JSON (`tool_input` field).
- **Logic:**
  1. Extracts the target file path from the tool input.
  2. Uses `pathlib.Path.resolve()` to get canonical absolute paths for both the
     target and the allowed directories (`alerts/`, `outputs/`).
  3. Uses `Path.is_relative_to()` to check containment — NOT string prefix matching.
     This prevents path traversal attacks like `alerts/../../etc/passwd`.
  4. If outside: outputs `permissionDecision: "deny"` with a policy violation reason.
  5. If inside: exits 0 (allows the call).
- **Learning concept:** PreToolUse hooks are security guardrails — they run *before*
  the tool executes, so they can prevent dangerous actions.

### `alerts/sample_alert_1.json`
```json
{
  "alert_id": "ALERT-001",
  "timestamp": "2026-04-26T08:15:00Z",
  "source": "vulnerability_scanner",
  "cve_id": "CVE-2024-3094",
  "description": "XZ Utils backdoor — compromised liblzma in xz 5.6.0/5.6.1",
  "affected_system": "build-server-03.internal",
  "current_status": "open",
  "priority_hint": "critical"
}
```

### `alerts/sample_alert_2.json`
```json
{
  "alert_id": "ALERT-002",
  "timestamp": "2026-04-26T09:42:00Z",
  "source": "dependency_audit",
  "cve_id": "CVE-2023-44487",
  "description": "HTTP/2 Rapid Reset — denial of service via stream cancellation",
  "affected_system": "api-gateway-prod.internal",
  "current_status": "open",
  "priority_hint": "high"
}
```

### `triage_queue.json`
Starts as an empty JSON array `[]`. The agent populates it by reading alerts:
```json
[
  {
    "alert_id": "ALERT-001",
    "cve_id": "CVE-2024-3094",
    "description": "XZ Utils backdoor...",
    "affected_system": "build-server-03.internal",
    "status": "pending",
    "severity": null,
    "patch_available": null,
    "patch_url": null,
    "triaged_at": null
  }
]
```
After triage, each item gets `status: "triaged"`, `severity: "critical"`, etc.

### `agent.py`
A standalone Python script that does NOT run the agent itself — Claude Code IS the agent.
Instead, this file:
1. Explains the agentic loop with comments.
2. Provides a `main()` that prints a step-by-step walkthrough of what Claude will do.
3. Shows the expected JSON structures at each stage.
4. Can optionally validate `triage_queue.json` state (useful for testing hooks).

### `README.md`
Documents everything: what the project is, how to run it, how each hook works, and
what agentic concepts the project teaches.

### `.env.example`
```
# Copy to .env and fill in your keys
BRAVE_API_KEY=your_brave_search_key_here
GITHUB_TOKEN=your_github_pat_here
SLACK_WEBHOOK_URL=your_slack_webhook_here
```

---

## 4. MCP Tool Connections

### Tool 1: Filesystem MCP (`@anthropic/filesystem`)
- **Purpose:** Read alert files, read/write `triage_queue.json`, write reports to `outputs/`.
- **Config:** Points at the project root directory.
- **Used for:**
  - `read_file` — load each `.json` file from `alerts/`
  - `read_file` — check current state of `triage_queue.json`
  - `write_file` — update `triage_queue.json` after each triage step
  - `write_file` — save final report to `outputs/triage_report_YYYY-MM-DD.json`
  - `list_directory` — discover all alert files in `alerts/`

### Tool 2: Brave Web Search MCP (`@anthropic/brave-search` or Tavily)
- **Purpose:** Look up CVE IDs to get severity scores and patch information.
- **Config:** Requires `BRAVE_API_KEY` in `.env`.
- **Used for:** Querying `"CVE-2024-3094 severity patch"` to get CVSS score, affected
  versions, and remediation guidance.

### Tool 3: GitHub MCP (`@anthropic/github`)
- **Purpose:** Search GitHub repos for patches, workarounds, or advisories for each CVE.
- **Config:** Requires `GITHUB_TOKEN` in `.env`.
- **Used for:**
  - `search_repositories` — find repos mentioning the CVE
  - `search_code` — find patches or workarounds
  - `get_file_contents` — read advisory or patch details

### Tool 4: Mock Email Sender (custom script, no external MCP needed)
- **Purpose:** Send a formatted triage summary when all alerts are resolved.
- **Implementation:** A Python script at `outputs/send_report.py` that formats the
  triage report as a readable email and writes it to `outputs/email_report.txt`.
  If Slack is available, we can swap this for a real Slack webhook call.
- **Why mock?** Keeps the project runnable without external accounts. The learning
  objective is tool orchestration, not Slack API setup.

---

## 5. Hook Configuration (`.claude/settings.json`)

```json
{
  "hooks": {
    "Stop": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/check_queue.py\"",
            "timeout": 10
          }
        ]
      }
    ],

    "PostToolUse": [
      {
        "matcher": "mcp__filesystem__.*|mcp__brave_search__.*|WebSearch|WebFetch",
        "hooks": [
          {
            "type": "command",
            "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/normalize_output.py\"",
            "timeout": 10
          }
        ]
      }
    ],

    "PreToolUse": [
      {
        "matcher": "Bash|Write|Edit|mcp__filesystem__write_file",
        "hooks": [
          {
            "type": "command",
            "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/policy_gate.py\"",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

### How each hook works at runtime:

**Stop hook flow:**
```
Claude finishes a response
  → Claude Code fires "Stop" event
  → Pipes { "hook_event_name": "Stop", "cwd": "..." } to check_queue.py via stdin
  → check_queue.py reads triage_queue.json
  → If pending items exist: prints { "decision": "block", "reason": "..." }
     → Claude Code forces Claude to continue working
  → If no pending items: exits 0 silently
     → Claude is allowed to stop
```

**PostToolUse hook flow:**
```
Claude calls mcp__filesystem__read_file (or web_search, etc.)
  → Tool executes and returns a result
  → Claude Code fires "PostToolUse" event
  → Pipes { tool_name, tool_input, tool_response, ... } to normalize_output.py
  → normalize_output.py scans the response for CVE patterns
  → Uppercases all CVE references (cve-2024-3094 → CVE-2024-3094)
  → Strips whitespace from descriptions
  → Prints { hookSpecificOutput: { additionalContext: "Normalized: ..." } }
  → Claude receives the original result PLUS the additionalContext
```

**PreToolUse hook flow:**
```
Claude wants to call Write (or Bash, Edit, filesystem write)
  → Claude Code fires "PreToolUse" event BEFORE executing the tool
  → Pipes { tool_name, tool_input, ... } to policy_gate.py
  → policy_gate.py extracts the file path from tool_input
  → Checks if path is inside alerts/ or outputs/
  → If outside: prints { hookSpecificOutput: { permissionDecision: "deny", ... } }
     → Tool call is BLOCKED, Claude sees the denial reason
  → If inside: exits 0 silently
     → Tool call proceeds normally
```

---

## 6. How `triage_queue.json` Drives the Agent Loop

This is the core agentic pattern. The queue file is both the agent's memory and its
control signal:

```
┌─────────────────────────────────────────────────────────────┐
│                    AGENT LOOP                                │
│                                                              │
│  1. LOAD ALERTS                                              │
│     Read alerts/*.json → populate triage_queue.json          │
│     Each item starts with status: "pending"                  │
│                                                              │
│  2. PROCESS NEXT PENDING ITEM                                │
│     Pick first item where status == "pending"                │
│     │                                                        │
│     ├─ 2a. CVE LOOKUP (web_search tool)                      │
│     │   Search for CVE severity + patch info                 │
│     │   PostToolUse hook normalizes the CVE format           │
│     │                                                        │
│     ├─ 2b. PATCH CHECK (github tool)                         │
│     │   Search GitHub for patches/workarounds                │
│     │   PostToolUse hook normalizes any CVE refs             │
│     │                                                        │
│     ├─ 2c. UPDATE QUEUE (filesystem write tool)              │
│     │   Set severity, patch_available, patch_url             │
│     │   Set status: "triaged", triaged_at: timestamp         │
│     │   PreToolUse hook verifies write target is allowed     │
│     │                                                        │
│     └─ 2d. LOOP BACK to step 2                               │
│                                                              │
│  3. CLAUDE TRIES TO STOP                                     │
│     Stop hook reads triage_queue.json                        │
│     │                                                        │
│     ├─ Pending items remain → BLOCK stop, go to step 2       │
│     └─ No pending items → ALLOW stop, proceed to step 4      │
│                                                              │
│  4. SEND REPORT                                              │
│     Write summary to outputs/triage_report.json              │
│     Write formatted email to outputs/email_report.txt        │
│     PreToolUse hook verifies writes go to outputs/           │
│                                                              │
│  5. STOP                                                     │
│     Stop hook confirms queue is clear → agent exits          │
└─────────────────────────────────────────────────────────────┘
```

---

## 7. Implementation Steps (in order)

After you approve this plan, I will implement files in this sequence:

| Step | File(s) | Why this order |
|------|---------|----------------|
| 1 | `.gitignore`, `.env.example` | Safety first — `.gitignore` explicitly lists `.env`, `triage_queue.json`, and `outputs/` so secrets and runtime state never get committed |
| 2 | `alerts/sample_alert_1.json`, `alerts/sample_alert_2.json` | Create the input data the agent will process |
| 3 | `triage_queue.json` | Initialize empty queue |
| 4 | `.claude/hooks/check_queue.py` | Stop hook — the core loop enforcer |
| 5 | `.claude/hooks/normalize_output.py` | PostToolUse hook — data quality |
| 6 | `.claude/hooks/policy_gate.py` | PreToolUse hook — security guardrail |
| 7 | `.claude/settings.json` | Wire up all hooks + declare MCP servers |
| 8 | `agent.py` | Explainer/validator script |
| 9 | `outputs/send_report.py` | Mock email sender (Tool 4 replacement) |
| 10 | `README.md` | Full documentation |
| 11 | Test | Run `agent.py` to validate queue structure, then manually test each hook |

---

## 8. Key Concepts You'll Learn

| Concept | Where you'll see it |
|---------|-------------------|
| **Agentic loop** | Stop hook forces Claude to keep working until queue is empty |
| **Multi-tool orchestration** | Agent coordinates filesystem → web search → GitHub → report tools |
| **stop_reason handling** | Stop hook intercepts the `Stop` event and returns `"block"` |
| **PostToolUse hook** | normalize_output.py enriches tool results with cleaned data |
| **PreToolUse hook** | policy_gate.py prevents writes outside allowed directories |
| **State-driven agent** | `triage_queue.json` is the single source of truth for agent progress |
| **MCP tools** | Four different tool servers each solving a different part of the problem |
| **Security-by-design** | Path restriction hook, `.env` for secrets, `.gitignore` for safety |

---

## Ready for Review

Please review this plan and let me know:
1. **Approve** — I'll start implementing step by step
2. **Change X** — tell me what to modify
3. **Question** — ask about any concept and I'll explain further
