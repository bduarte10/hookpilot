#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

echo "=== [1/8] API Lint (ruff) ==="
(
  cd "${ROOT_DIR}/apps/api"
  uv run ruff check src tests scripts
)

echo "=== [2/8] API Typecheck (mypy --strict) ==="
(
  cd "${ROOT_DIR}/apps/api"
  uv run mypy src
)

echo "=== [3/8] API Tests (pytest) ==="
(
  cd "${ROOT_DIR}/apps/api"
  echo "--- SQLite ---"
  env -u TEST_DATABASE_URL uv run pytest
  if [[ -n "${TEST_DATABASE_URL:-}" ]]; then
    echo "--- PostgreSQL ---"
    uv run pytest
  else
    echo "--- PostgreSQL: SKIPPED (TEST_DATABASE_URL is not set; the api-postgres CI job must pass) ---"
  fi
)

echo "=== [4/8] OpenAPI & TypeScript Contract Check ==="
"${ROOT_DIR}/scripts/check-contract.sh"

echo "=== [5/8] Agent Hooks (Antigravity + Claude Code) & Workflow Syntax Self-Test ==="
python3 - <<'PY' "${ROOT_DIR}"
import ast
import copy
import json
import shlex
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
hooks_dir = root / ".agents" / "plugins" / "hookpilot" / "hooks"
safety = hooks_dir / "safety_guard.py"
drift_stop = hooks_dir / "contract_drift_stop.py"

# Antigravity tool name -> Claude Code tool name, for hook matchers.
MATCHER_EQUIVALENTS = {"run_command": "Bash"}

def iter_hook_commands(config: dict, flavor: str):
    """Yield (event, matcher, script basename, timeout) for each command hook."""
    if flavor == "antigravity":
        pairs = [(event, items) for named in config.values() for event, items in named.items()]
    else:
        pairs = list(config["hooks"].items())
    for event, items in pairs:
        for item in items:
            # Claude Code nests commands under "hooks"; the Antigravity Stop entry is the command itself.
            commands = item["hooks"] if "hooks" in item else [item]
            for hook in commands:
                tokens = [t for t in shlex.split(hook["command"]) if t.endswith(".py")]
                assert len(tokens) == 1, f"expected one .py script in {hook['command']!r}"
                yield event, item.get("matcher"), Path(tokens[0]).name, hook["timeout"]

def parity_errors(antigravity: dict, claude: dict) -> list[str]:
    """Return drift between the Antigravity and Claude Code hook declarations."""
    ag_hooks = list(iter_hook_commands(antigravity, "antigravity"))
    cc_hooks = list(iter_hook_commands(claude, "claude"))
    errors: list[str] = []
    for event, matcher, script, timeout in ag_hooks:
        match = [h for h in cc_hooks if h[0] == event and h[2] == script]
        if len(match) != 1:
            errors.append(f"{event} {script}: expected one Claude Code hook, found {len(match)}")
            continue
        _, cc_matcher, _, cc_timeout = match[0]
        if cc_timeout != timeout:
            errors.append(f"{event} {script}: timeout {cc_timeout} in Claude Code, {timeout} in hooks.json")
        if matcher is None:
            expected = None
        elif matcher in MATCHER_EQUIVALENTS:
            expected = MATCHER_EQUIVALENTS[matcher]
        else:
            errors.append(f"{event} {script}: matcher {matcher!r} has no declared Claude Code equivalent")
            continue
        if cc_matcher != expected:
            errors.append(f"{event} {script}: Claude Code matcher {cc_matcher!r}, expected {expected!r}")
    for event, _, script, _ in cc_hooks:
        if not any(h[0] == event and h[2] == script for h in ag_hooks):
            errors.append(f"{event} {script}: only declared in Claude Code settings")
    return errors

ag_config = json.loads((root / ".agents" / "plugins" / "hookpilot" / "hooks.json").read_text(encoding="utf-8"))
cc_config = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
parity = parity_errors(ag_config, cc_config)
assert not parity, "Hook parity drift: " + "; ".join(parity)

drifted_timeout = copy.deepcopy(cc_config)
drifted_timeout["hooks"]["Stop"][0]["hooks"][0]["timeout"] += 1
assert parity_errors(ag_config, drifted_timeout), "Parity check must fail on a timeout mismatch"

drifted_matcher = copy.deepcopy(cc_config)
drifted_matcher["hooks"]["PreToolUse"][0]["matcher"] = "Shell"
assert parity_errors(ag_config, drifted_matcher), "Parity check must fail on a matcher mismatch"

def run_hook(script: Path, payload: dict, *args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    out = proc.stdout.strip()
    return json.loads(out) if out else {}

deny_res = run_hook(safety, {"toolCall": {"name": "run_command", "args": {"CommandLine": "git push --force origin main"}}})
assert deny_res.get("decision") == "deny", f"Expected deny, got {deny_res}"

allow_res = run_hook(safety, {"toolCall": {"name": "run_command", "args": {"CommandLine": "npm test"}}})
assert allow_res.get("decision") == "allow", f"Expected allow, got {allow_res}"

cont_res = run_hook(drift_stop, {"continuationActive": True, "terminationReason": "NO_TOOL_CALL", "cwd": str(root)})
assert cont_res == {}, f"Expected empty dict when continuationActive=True, got {cont_res}"

clean_res = run_hook(drift_stop, {"continuationActive": False, "terminationReason": "NO_TOOL_CALL", "cwd": str(root)})
assert clean_res == {}, f"Expected empty dict when contract is clean, got {clean_res}"

cc = "--claude-code"
cc_deny = run_hook(safety, {"tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD~1"}}, cc)
assert cc_deny.get("hookSpecificOutput", {}).get("permissionDecision") == "deny", f"Expected Claude Code deny, got {cc_deny}"

cc_allow = run_hook(safety, {"tool_name": "Bash", "tool_input": {"command": "npm test"}}, cc)
assert cc_allow == {}, f"Claude Code allow must stay silent to keep permission prompts, got {cc_allow}"

cc_stop_active = run_hook(drift_stop, {"stop_hook_active": True, "cwd": str(root)}, cc)
assert cc_stop_active == {}, f"Expected no output when stop_hook_active=True, got {cc_stop_active}"

cc_stop_clean = run_hook(drift_stop, {"stop_hook_active": False, "cwd": str(root)}, cc)
assert cc_stop_clean == {}, f"Expected no output when contract is clean, got {cc_stop_clean}"

workflow_path = root / "workflows" / "review_pr.py"
assert workflow_path.exists(), "Missing workflows/review_pr.py"
compile(
    workflow_path.read_text(encoding="utf-8"),
    str(workflow_path),
    "exec",
    flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT,
)

print("All hook self-tests (Antigravity + Claude Code) and workflow syntax checks passed.")
PY

echo "=== [6/8] @hookpilot/mcp-server Typecheck, Build & Stdio Smoke Test ==="
npm --workspace @hookpilot/mcp-server run typecheck
npm --workspace @hookpilot/mcp-server run build
npm --workspace @hookpilot/mcp-server run test:smoke

echo "=== [7/8] @hookpilot/api-client Typecheck ==="
npm --workspace @hookpilot/api-client run typecheck

echo "=== [8/8] @hookpilot/web Typecheck & Production Build ==="
npm --workspace @hookpilot/web run typecheck
npm --workspace @hookpilot/web run build

echo "=== ALL 8 HOOKPILOT VERIFICATION GATES PASSED ==="
if [[ -z "${TEST_DATABASE_URL:-}" ]]; then
  echo "PostgreSQL tests were SKIPPED: check the api-postgres CI job."
fi
