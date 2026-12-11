#!/usr/bin/env python3
"""PreToolUse accident guard hook for shell commands (Antigravity + Claude Code).

Scope: accident guard against destructive agent mistakes (denylist), not a
security boundary. Fails closed (`deny` with a reason) when the hook payload is
empty, malformed JSON, or missing the expected command field.
"""

import json
import re
import shlex
import sys

BLOCKED_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\bgit\s+push\b[^\n;&|]*(?:--force(?:-with-lease)?|\s-f(?:\s|$))"),
        "Force-pushing git history is blocked by HookPilot accident guard.",
    ),
    (
        re.compile(r"\bgit\s+push\b[^\n;&|]*\s\+\S+"),
        "Force-pushing git history via +refspec (e.g. git push origin +main) is blocked.",
    ),
    (
        re.compile(r"\bgit\s+reset\s+--hard\b"),
        "Hard git reset (git reset --hard) is blocked to prevent discarding work.",
    ),
    (
        re.compile(r"\bgit\s+clean\b[^\n;&|]*(?:--force|\s-[a-zA-Z]*f[a-zA-Z]*(?:\s|$))"),
        "git clean with force flag is blocked to prevent deleting untracked work.",
    ),
    (
        re.compile(r"\bgit\s+checkout\b[^\n;&|]*(?:--\s+\.(?:\s|$)|\s\.(?:\s|$))"),
        "Discarding working tree changes via git checkout . is blocked.",
    ),
    (
        re.compile(r"\bgit\s+restore\b[^\n;&|]*\s(?:\.(?:\s|$)|--\s+\.(?:\s|$))"),
        "Discarding working tree changes via git restore . is blocked.",
    ),
    (
        re.compile(r"\bgit\s+branch\b[^\n;&|]*(?:\s-D(?:\s|$)|--delete[^\n;&|]*--force|--force[^\n;&|]*--delete)"),
        "Force-deleting git branches (git branch -D) is blocked.",
    ),
    (
        re.compile(r"\bdrop\s+(?:database|table)\b", re.IGNORECASE),
        "Destructive SQL DROP DATABASE/TABLE command is blocked.",
    ),
]

COMMAND_SPLIT_RE = re.compile(r"(?:&&|\|\||[;\n|])")


def _check_recursive_rm(command: str) -> str | None:
    """Block recursive forced rm unless every target is explicitly inside /tmp/."""
    for segment in COMMAND_SPLIT_RE.split(command):
        segment = segment.strip()
        if not segment:
            continue
        try:
            tokens = shlex.split(segment)
        except ValueError:
            # Fall back to simple split on unclosed quotes so rm -rf still gets checked.
            tokens = segment.split()
        if not tokens:
            continue

        # Skip leading env assignments (FOO=bar rm -rf ...)
        idx = 0
        while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
            idx += 1
        if idx >= len(tokens):
            continue

        cmd_name = tokens[idx].rsplit("/", 1)[-1]
        if cmd_name != "rm":
            continue

        has_recursive = False
        has_force = False
        targets: list[str] = []
        after_double_dash = False

        for tok in tokens[idx + 1 :]:
            if after_double_dash:
                targets.append(tok)
                continue
            if tok == "--":
                after_double_dash = True
                continue
            if tok.startswith("--"):
                if tok == "--recursive":
                    has_recursive = True
                elif tok == "--force":
                    has_force = True
                continue
            if tok.startswith("-") and len(tok) > 1:
                flags = tok[1:]
                if "r" in flags or "R" in flags:
                    has_recursive = True
                if "f" in flags:
                    has_force = True
                continue
            targets.append(tok)

        if has_recursive and has_force and targets:
            for target in targets:
                # Allow cleaning temporary subpaths inside /tmp/ (never /tmp itself or .. traversal)
                is_safe_tmp = (
                    target.startswith("/tmp/")
                    and len(target) > len("/tmp/")
                    and ".." not in target.split("/")
                )
                if not is_safe_tmp:
                    return (
                        f"Recursive forced deletion (rm -rf {target}) is blocked "
                        "by HookPilot accident guard."
                    )
    return None


def evaluate_command(command: str) -> dict[str, str]:
    """Evaluate a shell command against destructive denylist patterns."""
    rm_reason = _check_recursive_rm(command)
    if rm_reason is not None:
        return {"decision": "deny", "reason": rm_reason}

    for pattern, reason in BLOCKED_PATTERNS:
        if pattern.search(command):
            return {"decision": "deny", "reason": reason}
    return {"decision": "allow"}


def _emit_decision(result: dict[str, str], *, claude_code: bool) -> None:
    """Emit protocol-specific JSON. Claude Code stays silent on allow."""
    if claude_code:
        if result["decision"] == "deny":
            print(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": result.get(
                                "reason", "Denied by safety_guard."
                            ),
                        }
                    }
                )
            )
        return

    print(json.dumps(result))


def _deny(reason: str, *, claude_code: bool) -> int:
    _emit_decision({"decision": "deny", "reason": reason}, claude_code=claude_code)
    return 0


def main() -> int:
    """Read PreToolUse payload from stdin and emit decision JSON (fail-closed)."""
    claude_code = "--claude-code" in sys.argv[1:]
    raw = sys.stdin.read().strip()
    if not raw:
        return _deny("Empty hook payload; failing closed.", claude_code=claude_code)

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return _deny("Malformed JSON hook payload; failing closed.", claude_code=claude_code)

    if not isinstance(payload, dict):
        return _deny("Unexpected hook payload type; failing closed.", claude_code=claude_code)

    if claude_code:
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict) or not isinstance(tool_input.get("command"), str):
            return _deny(
                "Missing tool_input.command in Claude Code hook payload; failing closed.",
                claude_code=True,
            )
        _emit_decision(evaluate_command(tool_input["command"]), claude_code=True)
        return 0

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return _deny(
            "Missing toolCall in Antigravity hook payload; failing closed.",
            claude_code=False,
        )
    args = tool_call.get("args")
    if not isinstance(args, dict) or not isinstance(args.get("CommandLine"), str):
        return _deny(
            "Missing toolCall.args.CommandLine in Antigravity hook payload; failing closed.",
            claude_code=False,
        )

    _emit_decision(evaluate_command(args["CommandLine"]), claude_code=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
