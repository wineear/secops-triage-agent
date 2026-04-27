"""
Stop Hook — check_queue.py
===========================
PURPOSE:
  This script runs every time Claude tries to finish its response.
  It reads triage_queue.json and checks if any alert still has status "pending".
  If pending alerts remain, it BLOCKS Claude from stopping — forcing it to continue.
  This is the mechanism that turns Claude into an *agent* with a loop.

HOW IT WORKS:
  1. Claude Code fires a "Stop" event whenever Claude's response ends.
  2. Claude Code pipes a JSON object to this script's stdin.
  3. This script reads triage_queue.json from the project directory.
  4. If pending items exist → print a JSON "block" decision → Claude keeps working.
  5. If no pending items → exit silently with code 0 → Claude is allowed to stop.

HOOK EVENT: Stop
TRIGGER: Every time Claude finishes a response
"""

# ── Imports ──────────────────────────────────────────────────────────────────
import sys      # sys.stdin reads the JSON that Claude Code pipes to us
import json     # json.load parses JSON from stdin and from triage_queue.json
import os       # os.path builds file paths relative to the project directory

# ── Step 1: Read the hook input from stdin ───────────────────────────────────
# Claude Code sends a JSON object like:
#   { "hook_event_name": "Stop", "cwd": "/path/to/project", ... }
# We need "cwd" to find triage_queue.json.
hook_input = json.load(sys.stdin)

# ── Step 2: Build the path to triage_queue.json ─────────────────────────────
# "cwd" is the current working directory — the root of our project.
project_dir = hook_input.get("cwd", os.getcwd())
queue_path = os.path.join(project_dir, "triage_queue.json")

# ── Step 3: Read the triage queue ────────────────────────────────────────────
# If the file doesn't exist or is empty, treat it as an empty queue (allow stop).
try:
    with open(queue_path, "r", encoding="utf-8") as f:
        queue = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    # No queue file or invalid JSON → nothing to triage → allow stop
    queue = []

# ── Step 4: Count pending alerts ────────────────────────────────────────────
# Each item in the queue has a "status" field: "pending" or "triaged".
# We count how many are still "pending".
pending = [item for item in queue if item.get("status") == "pending"]
pending_count = len(pending)

# ── Step 5: Decide whether to block or allow the stop ───────────────────────
if pending_count > 0:
    # There are still unresolved alerts — block Claude from stopping.
    # The "reason" text is shown to Claude so it knows WHY it must continue.
    result = {
        "decision": "block",
        "reason": f"{pending_count} alert(s) still pending in triage_queue.json — continue triage."
    }
    # Print the JSON to stdout — Claude Code reads this as the hook's response.
    print(json.dumps(result))
else:
    # All alerts are triaged (or queue is empty) — allow Claude to stop.
    # Exiting with code 0 and no output means "no objection, proceed."
    pass
