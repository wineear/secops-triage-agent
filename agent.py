"""
SecOps Triage Agent -- Explainer & Validator
=============================================
PURPOSE:
  This file does NOT run the agent -- Claude Code IS the agent.
  Instead, this script serves two purposes:

  1. EXPLAINER: Walk through the agentic loop step by step with comments.
     Read this file top-to-bottom to understand how the agent works.

  2. VALIDATOR: Run it to check the current state of triage_queue.json
     and verify the hooks are set up correctly.

HOW TO USE:
  python agent.py           # prints the current triage state and validates setup
  python agent.py --explain # prints a detailed walkthrough of the agentic loop

KEY CONCEPT -- WHAT MAKES THIS AN "AGENT":
  A normal LLM call is one-shot: prompt in, response out, done.
  An *agent* keeps going until a goal is met. Here's what makes this agentic:

  1. STATE: triage_queue.json tracks what's done and what's pending.
  2. TOOLS: Claude uses 4 MCP tools (filesystem, web search, GitHub, email).
  3. LOOP:  The Stop hook checks triage_queue.json after every response.
            If pending items remain, Claude is FORCED to continue.
  4. GOAL:  The agent stops only when all alerts have status: "triaged".
"""

# ── Imports ──────────────────────────────────────────────────────────────────
import json         # json.load reads triage_queue.json
import os           # os.path builds file paths
import sys          # sys.argv reads command-line arguments

# ── Configuration ────────────────────────────────────────────────────────────
# All paths are relative to this script's location (the project root).
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_PATH = os.path.join(PROJECT_DIR, "triage_queue.json")
ALERTS_DIR = os.path.join(PROJECT_DIR, "alerts")
HOOKS_DIR = os.path.join(PROJECT_DIR, ".claude", "hooks")
SETTINGS_PATH = os.path.join(PROJECT_DIR, ".claude", "settings.json")


def explain_agentic_loop():
    """Print a step-by-step explanation of how the agentic triage loop works."""

    print("""
+==============================================================+
|              SECOPS TRIAGE AGENT -- HOW IT WORKS              |
+==============================================================+

STEP 1: LOAD ALERTS
  Claude reads all .json files in alerts/ using the filesystem MCP tool.
  For each alert, it creates an entry in triage_queue.json with status: "pending".
  -> PostToolUse hook fires: normalizes any CVE references to uppercase.
  -> PreToolUse hook fires: verifies the write to triage_queue.json is allowed.

STEP 2: TRIAGE EACH ALERT
  For each "pending" item in the queue, Claude:

  2a. CVE LOOKUP
      Uses web search (Brave/Tavily) to look up the CVE ID.
      Gets: severity score (CVSS), affected versions, remediation advice.
      -> PostToolUse hook fires: ensures CVE-XXXX-XXXXX format is uppercase.

  2b. PATCH CHECK
      Uses GitHub MCP to search for patches or workarounds.
      Gets: patch URL, workaround instructions, advisory links.
      -> PostToolUse hook fires: normalizes CVE refs in GitHub results.

  2c. UPDATE QUEUE
      Writes updated item back to triage_queue.json:
        status: "triaged"
        severity: "critical" / "high" / "medium" / "low"
        patch_available: true / false
        patch_url: "https://..."
        triaged_at: "2026-04-26T10:30:00Z"
      -> PreToolUse hook fires: confirms write path is in allowed directory.

  2d. LOOP BACK
      Claude picks the next "pending" item and repeats steps 2a-2c.

STEP 3: STOP CHECK (THIS IS THE KEY AGENTIC MECHANISM)
  After each response, Claude tries to stop.
  The Stop hook (check_queue.py) reads triage_queue.json:
    - Pending items remain? -> BLOCK the stop, Claude continues to Step 2.
    - No pending items?     -> ALLOW the stop, Claude proceeds to Step 4.

STEP 4: SEND REPORT
  Claude runs send_report.py to generate a formatted triage report.
  The report is saved to outputs/email_report.txt.
  -> PreToolUse hook fires: confirms the write is inside outputs/.

STEP 5: DONE
  The Stop hook sees zero pending items -> allows Claude to finish.

================================================================
""")


def validate_setup():
    """Check that all required files exist and the queue is valid."""

    print("Validating SecOps Triage Agent setup...\n")
    all_ok = True

    # Check 1: triage_queue.json exists and is valid JSON
    print("  [1/5] triage_queue.json ... ", end="")
    try:
        with open(QUEUE_PATH, "r", encoding="utf-8") as f:
            queue = json.load(f)
        if not isinstance(queue, list):
            print("WARN -- expected a JSON array, got", type(queue).__name__)
            all_ok = False
        else:
            pending = sum(1 for item in queue if item.get("status") == "pending")
            triaged = sum(1 for item in queue if item.get("status") == "triaged")
            print(f"OK -- {len(queue)} items ({pending} pending, {triaged} triaged)")
    except FileNotFoundError:
        print("OK -- file not found (will be created by the agent)")
    except json.JSONDecodeError as e:
        print(f"ERROR -- invalid JSON: {e}")
        all_ok = False

    # Check 2: alerts/ directory has .json files
    print("  [2/5] alerts/ directory ... ", end="")
    if os.path.isdir(ALERTS_DIR):
        alerts = [f for f in os.listdir(ALERTS_DIR) if f.endswith(".json")]
        print(f"OK -- {len(alerts)} alert file(s): {', '.join(alerts)}")
    else:
        print("ERROR -- directory not found")
        all_ok = False

    # Check 3: hook scripts exist
    print("  [3/5] Hook scripts ... ", end="")
    hooks = ["check_queue.py", "normalize_output.py", "policy_gate.py"]
    missing = [h for h in hooks if not os.path.isfile(os.path.join(HOOKS_DIR, h))]
    if missing:
        print(f"ERROR -- missing: {', '.join(missing)}")
        all_ok = False
    else:
        print(f"OK -- all {len(hooks)} hooks present")

    # Check 4: .claude/settings.json exists and has hooks configured
    print("  [4/5] .claude/settings.json ... ", end="")
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            settings = json.load(f)
        hook_events = list(settings.get("hooks", {}).keys())
        if hook_events:
            print(f"OK -- hooks configured: {', '.join(hook_events)}")
        else:
            print("WARN -- no hooks found in settings")
            all_ok = False
    except FileNotFoundError:
        print("ERROR -- file not found")
        all_ok = False

    # Check 5: outputs/ directory exists
    print("  [5/5] outputs/ directory ... ", end="")
    outputs_dir = os.path.join(PROJECT_DIR, "outputs")
    if os.path.isdir(outputs_dir):
        print("OK")
    else:
        print("CREATED -- directory did not exist, creating now")
        os.makedirs(outputs_dir, exist_ok=True)

    # Summary
    print()
    if all_ok:
        print("[OK] All checks passed. Ready to run the triage agent.")
        print("  Start Claude Code in this directory and it will begin triage.")
    else:
        print("[FAIL] Some checks failed. Fix the issues above before running.")

    return all_ok


# ── Main entry point ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    if "--explain" in sys.argv:
        # Print the detailed agentic loop explanation
        explain_agentic_loop()
    else:
        # Validate the current setup
        validate_setup()
