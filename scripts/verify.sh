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
import json
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
hooks_dir = root / ".agents" / "plugins" / "hookpilot" / "hooks"
safety = hooks_dir / "safety_guard.py"
drift_stop = hooks_dir / "contract_drift_stop.py"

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
