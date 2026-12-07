"""HookPilot Multi-Agent PR & Architecture Review Workflow.

Run via Antigravity's `run_workflow` tool:
    run_workflow(
        ScriptPath="/abs/path/to/hookpilot/workflows/review_pr.py",
        Description="Parallel 4-angle review of HookPilot changes",
        Args={"base_ref": "main"},
    )
"""

import json
import subprocess

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "angle": {"type": "string"},
        "verdict": {"type": "string", "enum": ["pass", "warn", "block"]},
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "file": {"type": "string"},
                    "issue": {"type": "string"},
                    "recommendation": {"type": "string"},
                },
                "required": ["severity", "file", "issue", "recommendation"],
            },
        },
    },
    "required": ["angle", "verdict", "summary", "findings"],
}

ANGLES = [
    {
        "name": "Architecture & Harness Boundaries",
        "role": "Architecture Reviewer",
        "focus": (
            "Verify adherence to docs/adrs/0001-stack-and-openapi-contract.md, "
            "docs/adrs/0002-agentic-harness-architecture.md, and "
            ".agents/plugins/hookpilot/rules/AGENTS.md. Confirm apps/web never "
            "hand-writes backend DTOs and layer boundaries are respected."
        ),
    },
    {
        "name": "Security, HMAC & Idempotency",
        "role": "Security & Reliability Reviewer",
        "focus": (
            "Audit constant-time HMAC signature validation (hmac.compare_digest), "
            "anti-replay timestamp tolerance, secret masking on read endpoints, "
            "PostgreSQL-enforced idempotency, and SQLAlchemy async session safety "
            "across commit/rollback boundaries."
        ),
    },
    {
        "name": "OpenAPI Contract & Type Safety",
        "role": "Contract & Types Reviewer",
        "focus": (
            "Verify FastAPI routes declare explicit response_model and operation_id, "
            "packages/api-client/openapi.json and src/schema.d.ts are synced, and "
            "TypeScript/Python strict types have no unsafe escape hatches."
        ),
    },
    {
        "name": "Product UX, SSE & QA Coverage",
        "role": "Product & QA Reviewer",
        "focus": (
            "Review Next.js Control Plane UX, semantic HTML/accessibility, bounded "
            "EventSource/EventBus memory cleanup, Human-in-the-Loop controls "
            "(drift baseline acceptance, DLQ replay), and test coverage."
        ),
    },
]


def discover_changed_files(base_ref: str) -> tuple[str, list[str]]:
    """Collect changed files from working tree / branch diff, falling back to HEAD."""
    diff_res = subprocess.run(
        ["git", "diff", "--name-only", f"{base_ref}...HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    files = [line.strip() for line in diff_res.stdout.splitlines() if line.strip()]
    if files:
        return f"git diff {base_ref}...HEAD", files

    status_res = subprocess.run(
        ["git", "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    dirty = [line[3:].strip() for line in status_res.stdout.splitlines() if line.strip()]
    if dirty:
        return "working tree changes", dirty

    head_res = subprocess.run(
        ["git", "show", "--pretty=format:", "--name-only", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    head_files = [line.strip() for line in head_res.stdout.splitlines() if line.strip()]
    return "latest commit (HEAD)", head_files


phase("Discovery")
base_ref = str(args.get("base_ref", "main")) if isinstance(args, dict) else "main"
scope_label, changed_files = discover_changed_files(base_ref)
scoped_preview = changed_files[:40]
log(f"Review scope: {scope_label} ({len(changed_files)} file(s))")

phase("Parallel Specialist Review")
file_list_text = "\n".join(f"- {path}" for path in scoped_preview) or "- (inspect repository root)"

reviews = await parallel(
    ANGLES,
    lambda spec: agent(
        prompt=(
            f"You are reviewing the HookPilot repository from the angle: {spec['name']}.\n"
            f"Review focus: {spec['focus']}\n\n"
            f"Scope ({scope_label}):\n{file_list_text}\n\n"
            "Inspect the relevant files directly using read-only tools. Be concrete and concise: "
            "report only real, verified issues (zero speculation). Set verdict='pass' if no "
            "blocking or medium issues exist, 'warn' for non-blocking improvements, or 'block' "
            "for concrete bugs/security/contract violations."
        ),
        schema=REVIEW_SCHEMA,
        role=spec["role"],
        type_name="research",
        model="flash",
    ),
)

phase("Synthesis & Merge Verdict")
verdict_rank = {"pass": 0, "warn": 1, "block": 2}
overall = "pass"
all_findings = []

for review in reviews:
    verdict = review["verdict"]
    if verdict_rank[verdict] > verdict_rank[overall]:
        overall = verdict
    log(f"[{verdict.upper()}] {review['angle']}: {review['summary']}")
    for finding in review["findings"]:
        all_findings.append({"angle": review["angle"], **finding})

report = {
    "scope": scope_label,
    "files_reviewed": len(changed_files),
    "overall_verdict": overall,
    "reviews": reviews,
    "total_findings": len(all_findings),
}
print(json.dumps(report, indent=2))
