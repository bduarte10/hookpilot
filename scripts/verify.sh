#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

echo "=== [1/7] API Lint (ruff) ==="
(
  cd "${ROOT_DIR}/apps/api"
  uv run ruff check src tests scripts
)

echo "=== [2/7] API Typecheck (mypy --strict) ==="
(
  cd "${ROOT_DIR}/apps/api"
  uv run mypy src
)

echo "=== [3/7] API Tests (pytest) ==="
(
  cd "${ROOT_DIR}/apps/api"
  uv run pytest
)

echo "=== [4/7] OpenAPI & TypeScript Contract Check ==="
"${ROOT_DIR}/scripts/check-contract.sh"

echo "=== [5/7] Antigravity Hook Scripts Self-Test ==="
python3 - <<'PY' "${ROOT_DIR}"
import json
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
hooks_dir = root / ".agents" / "plugins" / "hookpilot" / "hooks"
safety = hooks_dir / "safety_guard.py"
drift_stop = hooks_dir / "contract_drift_stop.py"

def run_hook(script: Path, payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout.strip())

deny_res = run_hook(safety, {"toolCall": {"name": "run_command", "args": {"CommandLine": "git push --force origin main"}}})
assert deny_res.get("decision") == "deny", f"Expected deny, got {deny_res}"

allow_res = run_hook(safety, {"toolCall": {"name": "run_command", "args": {"CommandLine": "npm test"}}})
assert allow_res.get("decision") == "allow", f"Expected allow, got {allow_res}"

cont_res = run_hook(drift_stop, {"continuationActive": True, "terminationReason": "NO_TOOL_CALL", "cwd": str(root)})
assert cont_res == {}, f"Expected empty dict when continuationActive=True, got {cont_res}"

clean_res = run_hook(drift_stop, {"continuationActive": False, "terminationReason": "NO_TOOL_CALL", "cwd": str(root)})
assert clean_res == {}, f"Expected empty dict when contract is clean, got {clean_res}"

print("All hook self-tests passed.")
PY

echo "=== [6/7] @hookpilot/api-client Typecheck ==="
npm --workspace @hookpilot/api-client run typecheck

echo "=== [7/7] @hookpilot/web Typecheck & Production Build ==="
npm --workspace @hookpilot/web run typecheck
npm --workspace @hookpilot/web run build

echo "=== ALL HOOKPILOT VERIFICATION GATES PASSED ==="
