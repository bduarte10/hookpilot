#!/usr/bin/env python3
"""PreToolUse safety guard hook for run_command."""

import json
import re
import sys

BLOCKED_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(?:^|\s|;|&&|\|\|)rm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+/(?:\*|\s|$)"),
        "Destructive root filesystem deletion (rm -rf /) is blocked.",
    ),
    (
        re.compile(r"\bgit\s+push\b[^\n]*(?:--force(?:-with-lease)?|\s-f(?:\s|$))"),
        "Force-pushing git history is blocked by HookPilot safety policy.",
    ),
    (
        re.compile(r"\bgit\s+reset\s+--hard\b"),
        "Hard git reset (git reset --hard) is blocked to prevent discarding work.",
    ),
    (
        re.compile(r"\bdrop\s+(?:database|table)\b", re.IGNORECASE),
        "Destructive SQL DROP DATABASE/TABLE command is blocked.",
    ),
]


def evaluate_command(command: str) -> dict[str, str]:
    """Evaluate a shell command against destructive patterns."""
    for pattern, reason in BLOCKED_PATTERNS:
        if pattern.search(command):
            return {"decision": "deny", "reason": reason}
    return {"decision": "allow"}


def emit_claude_code(command: str) -> None:
    """Claude Code PreToolUse output: only speak on deny.

    An explicit "allow" would skip the user's permission prompt, so allowed
    commands produce no output and fall through to normal permissions.
    """
    result = evaluate_command(command)
    if result["decision"] == "deny":
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": result["reason"],
                    }
                }
            )
        )


def main() -> int:
    """Read PreToolUse payload from stdin and emit decision JSON."""
    claude_code = "--claude-code" in sys.argv[1:]
    raw = sys.stdin.read().strip()
    if not raw:
        if not claude_code:
            print(json.dumps({"decision": "allow"}))
        return 0

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        if not claude_code:
            print(json.dumps({"decision": "allow"}))
        return 0

    if claude_code:
        tool_input = payload.get("tool_input") or {}
        emit_claude_code(str(tool_input.get("command") or ""))
        return 0

    tool_call = payload.get("toolCall") or {}
    args = tool_call.get("args") or {}
    command = str(args.get("CommandLine") or "")

    print(json.dumps(evaluate_command(command)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
