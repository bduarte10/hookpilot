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
import shutil
import subprocess
import sys
import tempfile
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

def run_hook(script: Path, payload: dict, *args: str, env: dict | None = None) -> dict:
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        env=env,
    )
    out = proc.stdout.strip()
    return json.loads(out) if out else {}

# Contract-drift fixtures: a minimal repo with the real check-contract.sh, a stub export
# script that compares openapi.json with a pinned copy, and a real openapi-typescript run.
def make_contract_fixture() -> Path:
    fixture = Path(tempfile.mkdtemp(prefix="hookpilot-contract-fixture-"))
    (fixture / "scripts").mkdir()
    shutil.copy(root / "scripts" / "check-contract.sh", fixture / "scripts" / "check-contract.sh")
    (fixture / "node_modules").symlink_to(root / "node_modules")
    api_scripts = fixture / "apps" / "api" / "scripts"
    api_scripts.mkdir(parents=True)
    (api_scripts / "export_openapi.py").write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "here = Path(__file__).resolve()\n"
        "out = here.parents[3] / 'packages' / 'api-client' / 'openapi.json'\n"
        "pinned = here.with_name('pinned_openapi.json')\n"
        "if '--check' not in sys.argv:\n"
        "    sys.exit(2)\n"
        "if out.read_text(encoding='utf-8') != pinned.read_text(encoding='utf-8'):\n"
        "    print(f'OpenAPI contract drift detected in {out}.', file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "print('OpenAPI schema is up to date.')\n",
        encoding="utf-8",
    )
    spec = '{"openapi": "3.1.0", "info": {"title": "fixture", "version": "1"}, "paths": {}}\n'
    (api_scripts / "pinned_openapi.json").write_text(spec, encoding="utf-8")
    client = fixture / "packages" / "api-client"
    (client / "src").mkdir(parents=True)
    (client / "openapi.json").write_text(spec, encoding="utf-8")
    subprocess.run(
        [str(root / "node_modules" / ".bin" / "openapi-typescript"), str(client / "openapi.json"),
         "-o", str(client / "src" / "schema.d.ts")],
        check=True,
        capture_output=True,
    )
    return fixture

def run_contract_hook(fixture: Path, env: dict | None = None) -> dict:
    return run_hook(drift_stop, {"stop_hook_active": False, "cwd": str(fixture)}, "--claude-code", env=env)

fixture = make_contract_fixture()
try:
    assert run_contract_hook(fixture) == {}, "Contract fixture must pass before any drift is injected"

    openapi_json = fixture / "packages" / "api-client" / "openapi.json"
    schema_dts = fixture / "packages" / "api-client" / "src" / "schema.d.ts"
    original_json = openapi_json.read_text(encoding="utf-8")
    original_dts = schema_dts.read_text(encoding="utf-8")

    openapi_json.write_text(original_json.replace('"fixture"', '"drifted"'), encoding="utf-8")
    json_drift = run_contract_hook(fixture)
    assert json_drift.get("decision") == "block" and "drift" in json_drift.get("reason", ""), \
        f"Expected block on openapi.json drift, got {json_drift}"
    openapi_json.write_text(original_json, encoding="utf-8")

    schema_dts.write_text(original_dts + "\nexport type Stale = never;\n", encoding="utf-8")
    dts_drift = run_contract_hook(fixture)
    assert dts_drift.get("decision") == "block" and "schema.d.ts" in dts_drift.get("reason", ""), \
        f"Expected block naming schema.d.ts on schema-only drift, got {dts_drift}"
    schema_dts.write_text(original_dts, encoding="utf-8")

    empty_bin = fixture / "empty-bin"
    empty_bin.mkdir()
    missing_uv = run_contract_hook(fixture, env={"PATH": str(empty_bin)})
    assert missing_uv.get("decision") == "block" and "'uv' is not on PATH" in missing_uv.get("reason", ""), \
        f"Expected block when uv is missing, got {missing_uv}"
finally:
    shutil.rmtree(fixture, ignore_errors=True)

def run_hook_raw(script: Path, raw_input: str, *args: str, env: dict | None = None) -> dict:
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        input=raw_input,
        text=True,
        capture_output=True,
        check=True,
        env=env,
    )
    out = proc.stdout.strip()
    return json.loads(out) if out else {}

SAFETY_DENY_CASES = [
    "rm -rf /",
    "rm -rf ~",
    "rm -rf apps",
    "rm -r -f apps/api",
    "git push --force origin main",
    "git push origin +main",
    "git reset --hard HEAD~1",
    "git clean -fdx",
    "git checkout -- .",
    "git checkout .",
    "git restore .",
    "git branch -D main",
    "psql -c 'DROP TABLE endpoints;'",
]

SAFETY_ALLOW_CASES = [
    "npm test",
    "git status",
    "git checkout -b agent/issue-7",
    "git push origin agent/issue-7",
    "rm -rf /tmp/hookpilot-fixture-123",
    "rm -f /tmp/hookpilot_qa.db",
]

MALFORMED_INPUTS = [
    "",
    "not valid json {{{",
    "[]",
    json.dumps({"unexpected": "shape"}),
    json.dumps({"toolCall": {"args": {}}}),
]

cc = "--claude-code"

for cmd in SAFETY_DENY_CASES:
    ag_res = run_hook(safety, {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
    assert ag_res.get("decision") == "deny" and ag_res.get("reason"), (
        f"Antigravity safety_guard must deny {cmd!r}, got {ag_res}"
    )
    cc_res = run_hook(safety, {"tool_name": "Bash", "tool_input": {"command": cmd}}, cc)
    cc_out = cc_res.get("hookSpecificOutput", {})
    assert cc_out.get("permissionDecision") == "deny" and cc_out.get("permissionDecisionReason"), (
        f"Claude Code safety_guard must deny {cmd!r}, got {cc_res}"
    )

for cmd in SAFETY_ALLOW_CASES:
    ag_res = run_hook(safety, {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
    assert ag_res.get("decision") == "allow", (
        f"Antigravity safety_guard must allow {cmd!r}, got {ag_res}"
    )
    cc_res = run_hook(safety, {"tool_name": "Bash", "tool_input": {"command": cmd}}, cc)
    assert cc_res == {}, (
        f"Claude Code safety_guard must stay silent on allow for {cmd!r}, got {cc_res}"
    )

for raw_payload in MALFORMED_INPUTS:
    ag_bad = run_hook_raw(safety, raw_payload)
    assert ag_bad.get("decision") == "deny" and ag_bad.get("reason"), (
        f"Antigravity safety_guard must fail closed on {raw_payload!r}, got {ag_bad}"
    )
    cc_bad = run_hook_raw(safety, raw_payload, cc)
    cc_out = cc_bad.get("hookSpecificOutput", {})
    assert cc_out.get("permissionDecision") == "deny" and cc_out.get("permissionDecisionReason"), (
        f"Claude Code safety_guard must fail closed on {raw_payload!r}, got {cc_bad}"
    )

cont_res = run_hook(drift_stop, {"continuationActive": True, "terminationReason": "NO_TOOL_CALL", "cwd": str(root)})
assert cont_res == {}, f"Expected empty dict when continuationActive=True, got {cont_res}"

clean_res = run_hook(drift_stop, {"continuationActive": False, "terminationReason": "NO_TOOL_CALL", "cwd": str(root)})
assert clean_res == {}, f"Expected empty dict when contract is clean, got {clean_res}"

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
