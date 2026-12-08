#!/usr/bin/env python3
"""Stop hook that blocks completion unless scripts/check-contract.sh passes."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

OUTPUT_TAIL_CHARS = 2000


def resolve_repo_root(payload: dict[str, object]) -> Path:
    """Resolve the repository root from hook payload cwd or script location."""
    cwd_val = payload.get("cwd")
    if isinstance(cwd_val, str) and cwd_val:
        candidate = Path(cwd_val)
        if (candidate / "scripts" / "check-contract.sh").exists():
            return candidate
    return Path(__file__).resolve().parents[4]


def check_contract(repo_root: Path) -> dict[str, str]:
    """Run scripts/check-contract.sh. Return {} when it passes, else a continue decision with the error."""
    script = repo_root / "scripts" / "check-contract.sh"
    if not script.exists():
        return {
            "decision": "continue",
            "reason": f"Contract check could not run: {script} is missing.",
        }

    if shutil.which("uv") is None:
        return {
            "decision": "continue",
            "reason": (
                "Contract check could not run: 'uv' is not on PATH. "
                "Install uv, then run 'uv sync --directory apps/api'."
            ),
        }

    result = subprocess.run(
        ["bash", str(script)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return {}

    output = f"{result.stdout}\n{result.stderr}".strip()[-OUTPUT_TAIL_CHARS:]
    return {
        "decision": "continue",
        "reason": (
            f"OpenAPI contract check failed (exit {result.returncode}). "
            "Run 'npm run contract:sync' and './scripts/verify.sh' before finishing.\n"
            f"{output}"
        ),
    }


def main() -> int:
    """Read Stop hook payload from stdin and emit continuation JSON when the contract check fails."""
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
        failure = check_contract(resolve_repo_root(payload))
        if failure:
            print(json.dumps({"decision": "block", "reason": failure["reason"]}))
        return 0

    if payload.get("continuationActive") is True:
        print("{}")
        return 0

    if payload.get("terminationReason") != "NO_TOOL_CALL":
        print("{}")
        return 0

    repo_root = resolve_repo_root(payload)
    print(json.dumps(check_contract(repo_root)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
