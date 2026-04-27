"""
PostToolUse Hook — normalize_output.py
=======================================
PURPOSE:
  This script runs AFTER every filesystem or web-search tool call completes.
  It scans the tool's response for CVE references and normalizes them:
    - Uppercases all CVE IDs (e.g., "cve-2024-3094" → "CVE-2024-3094")
    - Strips leading/trailing whitespace from text fields
  The cleaned data is injected as "additionalContext" so Claude sees normalized info.

HOW IT WORKS:
  1. Claude calls a tool (e.g., read a file, search the web).
  2. The tool returns a result.
  3. Claude Code fires "PostToolUse" and pipes the tool result to this script.
  4. This script normalizes CVE references and whitespace.
  5. It prints JSON with an "additionalContext" field.
  6. Claude receives the original result PLUS our additionalContext.

HOOK EVENT: PostToolUse
TRIGGER: After mcp__filesystem__*, mcp__brave_search__*, WebSearch, WebFetch calls
"""

# ── Imports ──────────────────────────────────────────────────────────────────
import sys      # sys.stdin reads the JSON piped from Claude Code
import json     # json.load/json.dumps for parsing and serializing JSON
import re       # re.sub and re.findall for regex-based CVE pattern matching

# ── Step 1: Read the hook input from stdin ───────────────────────────────────
# Claude Code sends a JSON object like:
#   {
#     "hook_event_name": "PostToolUse",
#     "tool_name": "mcp__filesystem__read_file",
#     "tool_input": { ... },
#     "tool_response": { ... },   ← this is what the tool returned
#     "tool_use_id": "toolu_01ABC",
#     "duration_ms": 42
#   }
hook_input = json.load(sys.stdin)

# ── Step 2: Extract the tool response ───────────────────────────────────────
# The tool_response contains whatever the MCP tool returned.
# We convert it to a string so we can scan it with regex.
tool_response = hook_input.get("tool_response", {})
response_text = json.dumps(tool_response) if isinstance(tool_response, dict) else str(tool_response)

# ── Step 3: Define the CVE regex pattern ─────────────────────────────────────
# CVE IDs follow the format: CVE-YYYY-NNNNN (year + 4-7 digit sequence number).
# We match case-insensitively so we catch "cve-2024-3094", "Cve-2024-3094", etc.
CVE_PATTERN = re.compile(r"cve-\d{4}-\d{4,7}", re.IGNORECASE)

# ── Step 4: Find and normalize all CVE references ───────────────────────────
# Find every CVE reference in the response text.
found_cves = CVE_PATTERN.findall(response_text)

# Uppercase each one (e.g., "cve-2024-3094" → "CVE-2024-3094").
normalized_cves = sorted(set(cve.upper() for cve in found_cves))

# Also replace all CVE references in the response text with uppercase versions.
# re.sub with a lambda calls the lambda for each match and uses its return value.
normalized_text = CVE_PATTERN.sub(lambda m: m.group(0).upper(), response_text)

# ── Step 5: Strip whitespace from common text fields ────────────────────────
# If the tool_response is a dict, clean up string values at the top level.
cleaned_fields = {}
if isinstance(tool_response, dict):
    for key, value in tool_response.items():
        if isinstance(value, str):
            # .strip() removes leading and trailing spaces, tabs, newlines
            cleaned_fields[key] = value.strip()

# ── Step 6: Build the additionalContext message ─────────────────────────────
# This message is appended to Claude's view of the tool result.
# It tells Claude what we normalized so it can use the clean data.
context_parts = []

if normalized_cves:
    # List the CVE IDs we found, already in correct format
    context_parts.append(f"Normalized CVE references: {', '.join(normalized_cves)}")

if cleaned_fields:
    # Note which fields had whitespace trimmed
    trimmed_keys = list(cleaned_fields.keys())
    context_parts.append(f"Whitespace trimmed from fields: {', '.join(trimmed_keys)}")

# ── Step 7: Output the result ───────────────────────────────────────────────
# Only output JSON if we actually found something to normalize.
# If there's nothing to report, exit silently (code 0, no output).
if context_parts:
    result = {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            # additionalContext is shown to Claude alongside the original tool result
            "additionalContext": " | ".join(context_parts)
        }
    }
    print(json.dumps(result))
# else: exit 0 silently — no normalization needed
