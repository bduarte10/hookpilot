#!/usr/bin/env python3
"""Stop hook that blocks completion when OpenAPI contract drift exists."""

import json
import shutil
import subprocess
import sys
from pathlib import Path


def resolve_repo_root(payload: dict[str, object]) -> Path:
    """Resolve the repository root from hook payload cwd or script location."""
    cwd_val = payload.get("cwd")
    if isinstance(cwd_val, str) and cwd_val:
        candidate = Path(cwd_val)
        if (candidate / "apps" / "api" / "scripts" / "export_openapi.py").exists():
            return candidate
    return Path(__file__).resolve().parents[4]


def check_contract_drift(repo_root: Path) -> dict[str, str]:
    """Check whether FastAPI OpenAPI schema matches packages/api-client/openapi.json."""
    api_dir = repo_root / "apps" / "api"
    export_script = api_dir / "scripts" / "export_openapi.py"
    if not export_script.exists():
        return {}

    venv_python = api_dir / ".venv" / "bin" / "python"
    if venv_python.exists():
        cmd = [str(venv_python), str(export_script), "--check"]
    elif shutil.which("uv"):
        cmd = ["uv", "run", "python", str(export_script), "--check"]
    else:
        return {}

    result = subprocess.run(
        cmd,
        cwd=str(api_dir),
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        combined = f"{result.stdout}\n{result.stderr}"
        if "OpenAPI" in combined:
            return {
                "decision": "continue",
                "reason": (
                    "OpenAPI contract drift detected. "
                    "Run 'npm run contract:sync' and './scripts/verify.sh' before finishing."
                ),
            }
    return {}


def main() -> int:
    """Read Stop hook payload from stdin and emit continuation JSON if drifted."""
    raw = sys.stdin.read().strip()
    if not raw:
        print("{}")
        return 0

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        print("{}")
        return 0

    if "--claude-code" in sys.argv[1:]:
        if payload.get("stop_hook_active") is True:
            return 0
        drift = check_contract_drift(resolve_repo_root(payload))
        if drift:
            print(json.dumps({"decision": "block", "reason": drift["reason"]}))
        return 0

    if payload.get("continuationActive") is True:
        print("{}")
        return 0

    if payload.get("terminationReason") != "NO_TOOL_CALL":
        print("{}")
        return 0

    repo_root = resolve_repo_root(payload)
    print(json.dumps(check_contract_drift(repo_root)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
