# SecOps Triage Agent

A Claude Code project that triages security alerts using an **agentic loop** — Claude reads alerts, looks up CVEs, checks for patches, and only stops when every alert is resolved.

Built as a learning project to understand: **multi-tool orchestration**, **stop_reason handling**, and **Claude Code hooks** (PreToolUse, PostToolUse, Stop).

## How It Works

```
alerts/*.json  ──→  triage_queue.json  ──→  outputs/email_report.txt
                         ↑                         ↑
                    agent reads &              agent writes
                    updates this               report here
                    until all items
                    are "triaged"
```

1. **Load** — Claude reads all `.json` files from `alerts/` and loads them into `triage_queue.json` with `status: "pending"`.
2. **Triage** — For each pending alert, Claude:
   - Searches the web for CVE severity and patch info
   - Searches GitHub for patches or workarounds
   - Updates the queue entry with severity, patch status, and `status: "triaged"`
3. **Loop** — The **Stop hook** reads `triage_queue.json` after every response. If pending items remain, Claude is blocked from stopping and must continue.
4. **Report** — When all alerts are triaged, Claude generates a report in `outputs/`.

## Project Structure

```
SecOps Triage/
├── .claude/
│   ├── settings.json              ← Hook config + MCP server declarations
│   └── hooks/
│       ├── check_queue.py         ← Stop hook: blocks stop if alerts pending
│       ├── normalize_output.py    ← PostToolUse hook: normalizes CVE format
│       └── policy_gate.py         ← PreToolUse hook: restricts write paths
├── alerts/
│   ├── sample_alert_1.json        ← Mock alert: CVE-2024-3094 (XZ backdoor)
│   └── sample_alert_2.json        ← Mock alert: CVE-2023-44487 (HTTP/2 rapid reset)
├── outputs/
│   └── send_report.py             ← Mock email sender (writes report to file)
├── triage_queue.json              ← Agent work queue (starts empty)
├── agent.py                       ← Explainer script + setup validator
├── .env.example                   ← Template for API keys
├── .gitignore                     ← Protects .env, queue, and outputs
├── PLAN.md                        ← Detailed implementation plan
└── README.md                      ← This file
```

## The Three Hooks (Core Learning Objective)

### 1. Stop Hook — `check_queue.py`

**When:** Every time Claude finishes a response.

**What it does:** Reads `triage_queue.json` and counts items with `status: "pending"`. If any remain, it returns `{"decision": "block"}` which forces Claude to continue working. This is the mechanism that creates the agentic loop.

**Why it matters:** Without this hook, Claude would respond once and stop. The Stop hook turns a one-shot LLM into a persistent agent that works until a goal is met.

```
Claude responds → Stop event fires → check_queue.py runs
  → pending alerts? → YES → block stop → Claude continues
  → pending alerts? → NO  → allow stop → Claude finishes
```

### 2. PostToolUse Hook — `normalize_output.py`

**When:** After every filesystem read or web search tool call.

**What it does:**
- Scans tool results for CVE references using regex
- Uppercases them (e.g., `cve-2024-3094` → `CVE-2024-3094`)
- Strips whitespace from text fields
- Injects cleaned data as `additionalContext` that Claude sees

**Why it matters:** PostToolUse hooks let you intercept and enrich data between the tool and Claude. The agent always sees clean, normalized data regardless of how messy the source was.

### 3. PreToolUse Hook — `policy_gate.py`

**When:** Before any write operation (Write, Edit, Bash redirect, filesystem MCP write).

**What it does:**
- Extracts the target file path from the tool input
- Uses `pathlib.Path.resolve()` to get the canonical absolute path
- Uses `Path.is_relative_to()` to verify it's inside `alerts/` or `outputs/`
- Blocks the write if the path is outside those directories

**Why it matters:** PreToolUse hooks are security guardrails. They run *before* the tool executes, so dangerous actions are prevented, not cleaned up after. The `Path.resolve()` approach prevents path traversal attacks.

## Setup

### Prerequisites
- Python 3.10+
- Claude Code CLI installed

### Steps

1. **Clone and enter the project:**
   ```bash
   cd "SecOps Triage"
   ```

2. **Set up your API keys:**
   ```bash
   cp .env.example .env
   # Edit .env with your Brave Search API key and GitHub token
   ```

3. **Validate the setup:**
   ```bash
   python agent.py
   ```

4. **Run the agent:**
   ```bash
   claude
   # Then tell Claude: "Triage all alerts in the alerts/ folder"
   ```

5. **See the explanation:**
   ```bash
   python agent.py --explain
   ```

## Agentic Concepts Learned

| Concept | Implementation |
|---------|---------------|
| **Agentic loop** | Stop hook forces Claude to keep working until queue is empty |
| **Multi-tool orchestration** | 4 MCP tools: filesystem, web search, GitHub, mock email |
| **stop_reason handling** | Stop hook intercepts the Stop event and returns "block" |
| **PostToolUse hook** | Normalizes CVE data after every tool call |
| **PreToolUse hook** | Restricts file writes to allowed directories |
| **State-driven agent** | `triage_queue.json` is the single source of truth |
| **Security-by-design** | Path restriction, `.env` for secrets, `.gitignore` for safety |

## What To Try Next

- Add more alert files to `alerts/` and re-run the agent
- Modify `policy_gate.py` to allow a new directory
- Break the Stop hook (remove it) and see how Claude behaves without it
- Replace `send_report.py` with a real Slack webhook
- Add a `PostToolUseFailure` hook that logs errors to `outputs/error_log.txt`
