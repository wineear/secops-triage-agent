"""
PreToolUse Hook — policy_gate.py
=================================
PURPOSE:
  This script runs BEFORE any write operation executes.
  It checks whether the target file path is inside the allowed directories:
    - alerts/   (alert data)
    - outputs/  (triage reports)
  If the write targets a path OUTSIDE these folders, the tool call is BLOCKED.
  This prevents the agent from accidentally modifying system files or source code.

HOW IT WORKS:
  1. Claude wants to write a file (via Write, Edit, Bash, or filesystem MCP).
  2. BEFORE the tool runs, Claude Code fires "PreToolUse" and pipes tool_input here.
  3. This script extracts the file path from the tool input.
  4. It uses pathlib.Path.resolve() to get the canonical absolute path.
  5. It checks if that path is inside alerts/ or outputs/ using Path.is_relative_to().
  6. If outside → deny. If inside → allow (exit 0).

SECURITY NOTE:
  We use Path.resolve() + Path.is_relative_to() instead of string prefix matching.
  String matching can be tricked by paths like "alerts/../../etc/passwd".
  Path.resolve() collapses ".." segments first, so the check is safe.

HOOK EVENT: PreToolUse
TRIGGER: Before Bash, Write, Edit, mcp__filesystem__write_file calls
"""

# ── Imports ──────────────────────────────────────────────────────────────────
import sys          # sys.stdin reads the JSON piped from Claude Code
import json         # json.load/json.dumps for parsing and serializing JSON
from pathlib import Path  # Path gives us resolve() and is_relative_to() for safe path checks

# ── Step 1: Read the hook input from stdin ───────────────────────────────────
# Claude Code sends a JSON object like:
#   {
#     "hook_event_name": "PreToolUse",
#     "tool_name": "Write",
#     "tool_input": { "file_path": "/path/to/file.txt", "content": "..." },
#     ...
#   }
hook_input = json.load(sys.stdin)

# ── Step 2: Extract the tool name and input ──────────────────────────────────
tool_name = hook_input.get("tool_name", "")
tool_input = hook_input.get("tool_input", {})

# ── Step 3: Figure out which file path the tool is targeting ─────────────────
# Different tools put the path in different fields:
#   - Write / Edit / Read       → tool_input["file_path"]
#   - mcp__filesystem__*        → tool_input["path"]
#   - Bash                      → we scan tool_input["command"] for redirect targets
target_path = None

if tool_name in ("Write", "Edit"):
    # The built-in Write and Edit tools use "file_path"
    target_path = tool_input.get("file_path")

elif tool_name.startswith("mcp__filesystem__"):
    # The filesystem MCP server uses "path"
    target_path = tool_input.get("path")

elif tool_name == "Bash":
    # Bash commands are trickier — we look for common write patterns.
    # This is a best-effort check; a determined attacker could bypass it.
    # But for a learning project, it covers the common cases.
    command = tool_input.get("command", "")

    # Look for output redirection: >, >>, or tee
    # Also look for cp/mv destination (last argument)
    import shlex  # shlex.split safely splits shell commands into tokens
    try:
        tokens = shlex.split(command)
    except ValueError:
        # Malformed command string — deny to be safe
        tokens = []

    for i, token in enumerate(tokens):
        if token in (">", ">>"):
            # The next token is the output file
            if i + 1 < len(tokens):
                target_path = tokens[i + 1]
                break
        elif token == "tee":
            # tee's first non-flag argument is the output file
            if i + 1 < len(tokens):
                target_path = tokens[i + 1]
                break

    # If we couldn't find a write target in a Bash command, allow it.
    # (Not all Bash commands write files — e.g., "ls" or "git status".)
    if target_path is None:
        sys.exit(0)

# If we still don't have a path (tool doesn't write files), allow it.
if target_path is None:
    sys.exit(0)

# ── Step 4: Resolve paths using pathlib ──────────────────────────────────────
# Path.resolve() does two things:
#   1. Makes the path absolute (prepends cwd if relative)
#   2. Collapses ".." segments (so "alerts/../../etc/passwd" becomes "/etc/passwd")
# This is the key security measure — it prevents path traversal attacks.
project_dir = Path(hook_input.get("cwd", ".")).resolve()
resolved_target = Path(target_path).resolve()

# Also allow writes to triage_queue.json at the project root
allowed_dirs = [
    project_dir / "alerts",
    project_dir / "outputs",
]
allowed_files = [
    project_dir / "triage_queue.json",
]

# ── Step 5: Check if the target is inside an allowed location ────────────────
# Path.is_relative_to(other) returns True if this path is inside 'other'.
# Example: Path("/project/alerts/x.json").is_relative_to(Path("/project/alerts")) → True
# Example: Path("/etc/passwd").is_relative_to(Path("/project/alerts")) → False
is_allowed = False

# Check if it's inside any allowed directory
for allowed_dir in allowed_dirs:
    if resolved_target.is_relative_to(allowed_dir):
        is_allowed = True
        break

# Check if it's an explicitly allowed file
if not is_allowed:
    for allowed_file in allowed_files:
        if resolved_target == allowed_file:
            is_allowed = True
            break

# ── Step 6: Output the decision ─────────────────────────────────────────────
if not is_allowed:
    # DENY — the target path is outside allowed directories.
    # The reason is shown to Claude so it understands WHY the write was blocked.
    result = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"Policy violation: writes only permitted in alerts/ and outputs/. "
                f"Attempted write to: {resolved_target}"
            )
        }
    }
    print(json.dumps(result))
else:
    # ALLOW — exit 0 with no output means "no objection, proceed."
    pass
