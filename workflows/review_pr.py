"""HookPilot Multi-Agent PR & Architecture Review Workflow (Antigravity-only).

Runs via Antigravity's `run_workflow` tool:
    run_workflow(
        ScriptPath="/abs/path/to/hookpilot/workflows/review_pr.py",
        Description="Parallel 4-angle diff review with independent verification",
        Args={"base_ref": "main", "head_ref": "HEAD"},
    )

Historical commit replay example:
    Args={"base_ref": "c9ea7e0", "head_ref": "d777ae5"}
    # or single commit:
    Args={"target_commit": "72091cd"}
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

VERIFY_BATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "confirmed": {"type": "boolean"},
                    "adjusted_severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "evidence": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "confirmed", "adjusted_severity", "evidence", "reason"],
            },
        }
    },
    "required": ["results"],
}

ANGLES = [
    {
        "name": "Architecture & Harness Boundaries",
        "role": "Architecture Reviewer",
        "focus": (
            "Verify adherence to docs/adrs/0001-stack-and-openapi-contract.md, "
            "docs/adrs/0002-agentic-harness-architecture.md, and AGENTS.md. "
            "Confirm apps/web and packages/mcp-server never hand-write backend DTOs, "
            "hooks fail closed, and layer boundaries are respected."
        ),
    },
    {
        "name": "Security, HMAC & Idempotency",
        "role": "Security & Reliability Reviewer",
        "focus": (
            "Audit inbound and outbound HMAC signature validation (hmac.compare_digest, "
            "canonical wire bytes, independent secrets), anti-replay protection, SSRF and "
            "management API auth boundaries, secret masking/header redaction, "
            "PostgreSQL-enforced idempotency, DB row-lock duration across HTTP I/O, "
            "and async SQLAlchemy session safety."
        ),
    },
    {
        "name": "OpenAPI Contract & Type Safety",
        "role": "Contract & Types Reviewer",
        "focus": (
            "Verify FastAPI routes declare explicit response_model and operation_id, "
            "packages/api-client/openapi.json and src/schema.d.ts stay synced, and "
            "TypeScript/Python strict types have no unsafe escape hatches."
        ),
    },
    {
        "name": "Product UX, SSE & QA Coverage",
        "role": "Product & QA Reviewer",
        "focus": (
            "Review Next.js Control Plane UX, semantic HTML/accessibility, bounded "
            "EventSource/EventBus memory cleanup, Human-in-the-Loop controls "
            "(drift baseline acceptance, DLQ replay), error handling, and test coverage."
        ),
    },
]

SKIP_DIFF_BASENAMES = {
    "package-lock.json",
    "uv.lock",
    "schema.d.ts",
    "openapi.json",
}


def _git(*cmd: str) -> tuple[int, str, str]:
    res = subprocess.run(
        ["git", *cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode, res.stdout, res.stderr


def _parse_porcelain_z(raw: str) -> list[str]:
    """Parse `git status --porcelain -z -uall` handling renames/copies cleanly."""
    tokens = raw.split("\0")
    paths: list[str] = []
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        if not entry or len(entry) < 4:
            idx += 1
            continue
        status_code = entry[:2]
        path = entry[3:]
        if "R" in status_code or "C" in status_code:
            # In -z mode, rename/copy emits destination path then original path.
            idx += 2
        else:
            idx += 1
        if path:
            paths.append(path)
    return paths


def discover_diff(
    base_ref: str,
    head_ref: str,
    target_commit: str | None,
    max_file_diff_chars: int,
) -> tuple[str, str, list[str], list[tuple[str, str]]]:
    """Return (scope_label, inspect_ref, changed_files, [(path, unified_diff), ...])."""
    if target_commit:
        spec = f"{target_commit}~1..{target_commit}"
        rc, out, err = _git("diff", "--name-only", spec)
        if rc != 0:
            raise RuntimeError(f"git diff {spec} failed: {err.strip()}")
        files = [f.strip() for f in out.splitlines() if f.strip()]
        scope_label = f"git diff {spec}"
        inspect_ref = target_commit
        diff_mode = ("range", spec)
    else:
        range_spec = f"{base_ref}...{head_ref}"
        rc, out, err = _git("diff", "--name-only", range_spec)
        if rc != 0:
            log(f"Warning: git diff {range_spec} failed ({err.strip()}); checking working tree.")
            files = []
        else:
            files = [f.strip() for f in out.splitlines() if f.strip()]

        if files:
            scope_label = f"git diff {range_spec}"
            inspect_ref = head_ref
            diff_mode = ("range", range_spec)
        else:
            s_rc, s_out, _ = _git("status", "--porcelain", "-z", "-uall")
            dirty = _parse_porcelain_z(s_out) if s_rc == 0 else []
            if dirty:
                files = dirty
                scope_label = "working tree changes"
                inspect_ref = "WORKTREE"
                diff_mode = ("worktree", "")
            else:
                h_rc, h_out, h_err = _git("show", "--pretty=format:", "--name-only", head_ref)
                if h_rc != 0:
                    raise RuntimeError(f"git show {head_ref} failed: {h_err.strip()}")
                files = [f.strip() for f in h_out.splitlines() if f.strip()]
                scope_label = f"commit {head_ref}"
                inspect_ref = head_ref
                diff_mode = ("range", f"{head_ref}~1..{head_ref}")

    file_diffs: list[tuple[str, str]] = []
    for path in files:
        basename = path.rsplit("/", 1)[-1]
        if basename in SKIP_DIFF_BASENAMES:
            file_diffs.append(
                (path, f"# [{path}: generated/lockfile diff omitted; inspect directly if needed]")
            )
            continue

        if diff_mode[0] == "range":
            _, raw_diff, _ = _git("diff", "-U3", diff_mode[1], "--", path)
        else:
            _, raw_diff, _ = _git("diff", "-U3", "HEAD", "--", path)
            if not raw_diff:
                try:
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        content = fh.read(max_file_diff_chars)
                    raw_diff = f"--- /dev/null\n+++ b/{path}\n{content}"
                except OSError:
                    raw_diff = ""

        if len(raw_diff) > max_file_diff_chars:
            omitted = len(raw_diff) - max_file_diff_chars
            raw_diff = (
                raw_diff[:max_file_diff_chars]
                + f"\n... [truncated {omitted} chars of {path}; inspect full file if needed]"
            )
        file_diffs.append((path, raw_diff or f"# [{path}: binary or empty diff]"))

    return scope_label, inspect_ref, files, file_diffs


def chunk_file_diffs(
    file_diffs: list[tuple[str, str]],
    max_chunk_chars: int,
) -> list[list[tuple[str, str]]]:
    """Group per-file unified diffs into bounded chunks without splitting files."""
    if not file_diffs:
        return [[]]
    chunks: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    current_size = 0

    for path, diff_text in file_diffs:
        entry_len = len(path) + len(diff_text) + 32
        if current and current_size + entry_len > max_chunk_chars:
            chunks.append(current)
            current = [(path, diff_text)]
            current_size = entry_len
        else:
            current.append((path, diff_text))
            current_size += entry_len

    if current:
        chunks.append(current)
    return chunks


def format_diff_chunk(chunk: list[tuple[str, str]]) -> str:
    """Format a chunk of (path, unified_diff) entries into readable Markdown."""
    if not chunk:
        return "(no diff content)"
    blocks = [f"### File: {path}\n```diff\n{diff_text}\n```" for path, diff_text in chunk]
    return "\n\n".join(blocks)


def recompute_verdict(findings: list[dict]) -> str:
    """Derive verdict strictly from confirmed/kept findings."""
    severities = {f["severity"] for f in findings}
    if "high" in severities:
        return "block"
    if "medium" in severities or "low" in severities:
        return "warn"
    return "pass"


phase("Discovery")
args_dict = args if isinstance(args, dict) else {}
base_ref = str(args_dict.get("base_ref") or "main")
head_ref = str(args_dict.get("head_ref") or "HEAD")
target_commit = str(args_dict["target_commit"]) if args_dict.get("target_commit") else None
reviewer_model = str(args_dict.get("reviewer_model") or "inherit")
verifier_model = str(args_dict.get("verifier_model") or "inherit")
max_chunk_chars = int(args_dict.get("max_chunk_chars", 60000))
max_file_diff_chars = int(args_dict.get("max_file_diff_chars", 16000))
verify_concurrency = int(args_dict.get("verify_concurrency", 4))

scope_label, inspect_ref, changed_files, file_diffs = discover_diff(
    base_ref, head_ref, target_commit, max_file_diff_chars
)
diff_chunks = chunk_file_diffs(file_diffs, max_chunk_chars)
diff_by_file = dict(file_diffs)
log(
    f"Review scope: {scope_label} ({len(changed_files)} file(s), "
    f"{len(diff_chunks)} diff chunk(s), inspect_ref={inspect_ref})"
)

phase("Parallel Specialist Review")
file_list_text = "\n".join(f"- {path}" for path in changed_files) or "- (none)"
inspect_hint = (
    "Inspect surrounding code using read-only tools."
    if inspect_ref == "WORKTREE"
    else (
        f"You are reviewing git ref `{inspect_ref}`. When inspecting full file context beyond "
        f"the diff, inspect the code at that ref (for example via `git show {inspect_ref}:<path>` "
        "or by verifying against the diff below) — do not confuse it with newer commits on HEAD."
    )
)

review_jobs = [
    (spec, idx + 1, len(diff_chunks), chunk)
    for spec in ANGLES
    for idx, chunk in enumerate(diff_chunks)
]

raw_chunk_reviews = await parallel(
    review_jobs,
    lambda job: agent(
        prompt=(
            f"You are reviewing HookPilot from the angle: {job[0]['name']} "
            f"(diff chunk {job[1]}/{job[2]}).\n"
            f"Review focus: {job[0]['focus']}\n"
            f"{inspect_hint}\n\n"
            f"Full changed file list ({scope_label}):\n{file_list_text}\n\n"
            f"Unified diff for chunk {job[1]}/{job[2]}:\n{format_diff_chunk(job[3])}\n\n"
            "Focus strictly on real, concrete bugs, security flaws, reliability risks, or "
            "contract violations present in the diff. Zero speculation. Cite exact files and "
            "symbols. Set verdict='pass' if no issues exist in this chunk, 'warn' for "
            "non-blocking issues, or 'block' for concrete bugs/security/contract violations."
        ),
        schema=REVIEW_SCHEMA,
        role=f"{job[0]['role']} ({job[1]}/{job[2]})" if job[2] > 1 else job[0]["role"],
        type_name="research",
        model=reviewer_model,
    ),
)

# Always merge chunk reviews under the canonical angle name from ANGLES.
merged_by_angle: dict[str, dict] = {
    spec["name"]: {
        "angle": spec["name"],
        "summaries": [],
        "findings": [],
        "seen": set(),
    }
    for spec in ANGLES
}

for (spec, _, _, _), review in zip(review_jobs, raw_chunk_reviews, strict=True):
    bucket = merged_by_angle[spec["name"]]
    if review["summary"]:
        bucket["summaries"].append(review["summary"])
    for f in review["findings"]:
        key = (f["file"].strip(), f["issue"].strip()[:120].lower())
        if key not in bucket["seen"]:
            bucket["seen"].add(key)
            bucket["findings"].append(f)

phase("Independent Verification")
# Group high/medium candidate findings by file to keep verification bounded and avoid 429 bursts.
candidates_by_file: dict[str, list[dict]] = {}
total_candidates = 0
for angle_name, bucket in merged_by_angle.items():
    for idx, finding in enumerate(bucket["findings"]):
        if finding["severity"] in ("high", "medium"):
            total_candidates += 1
            file_key = finding["file"].strip()
            candidates_by_file.setdefault(file_key, []).append(
                {
                    "id": f"{angle_name}::{idx}",
                    "angle": angle_name,
                    "finding": finding,
                }
            )

file_groups = list(candidates_by_file.items())
log(
    f"Independently verifying {total_candidates} high/medium candidate finding(s) "
    f"grouped across {len(file_groups)} file(s)..."
)

batched_groups = [
    file_groups[i : i + max(1, verify_concurrency)]
    for i in range(0, len(file_groups), max(1, verify_concurrency))
]

batch_outputs = (
    await pipeline(
        batched_groups,
        lambda group_slice: parallel(
            group_slice,
            lambda item: agent(
                prompt=(
                    "You are an independent code verification agent. Verify every candidate "
                    f"finding below against the actual code at ref `{inspect_ref}`.\n\n"
                    f"File: `{item[0]}`\n"
                    f"Unified diff for `{item[0]}`:\n"
                    f"```diff\n{diff_by_file.get(item[0], '(file not in diff)')}\n```\n\n"
                    f"Candidate findings to verify (return one result per `id`):\n"
                    f"{json.dumps(item[1], indent=2)}\n\n"
                    f"{inspect_hint}\n"
                    "For each candidate `id`, return confirmed=true ONLY if the issue genuinely "
                    "exists at the target ref and is not already mitigated elsewhere; include "
                    "exact file/symbol/line `evidence` and `adjusted_severity`. If speculative, "
                    "inaccurate, or already mitigated, return confirmed=false with a concise "
                    "`reason`."
                ),
                schema=VERIFY_BATCH_SCHEMA,
                role=f"Verify {item[0]} ({len(item[1])})",
                type_name="research",
                model=verifier_model,
            ),
        ),
    )
    if batched_groups
    else []
)

verification_by_id: dict[str, dict] = {}
for slice_results in batch_outputs:
    for file_res in slice_results:
        for entry in file_res.get("results", []):
            verification_by_id[entry["id"]] = entry

phase("Synthesis & Merge Verdict")
confirmed_count = 0
dropped_count = 0
dropped_findings: list[dict] = []
final_reviews: list[dict] = []

for angle_name, bucket in merged_by_angle.items():
    kept_findings: list[dict] = []
    for idx, finding in enumerate(bucket["findings"]):
        cid = f"{angle_name}::{idx}"
        if finding["severity"] in ("high", "medium"):
            vres = verification_by_id.get(cid)
            if vres is not None and vres["confirmed"]:
                confirmed_count += 1
                kept_findings.append(
                    {
                        **finding,
                        "severity": vres["adjusted_severity"],
                        "verified": True,
                        "evidence": vres["evidence"],
                    }
                )
            else:
                dropped_count += 1
                dropped_findings.append(
                    {
                        "angle": angle_name,
                        "file": finding["file"],
                        "severity": finding["severity"],
                        "issue": finding["issue"],
                        "drop_reason": (
                            vres["reason"]
                            if vres is not None
                            else "No confirmation returned by independent verifier."
                        ),
                    }
                )
        else:
            kept_findings.append({**finding, "verified": False, "verification": "skipped_low"})

    verdict = recompute_verdict(kept_findings)
    summary_text = " ".join(bucket["summaries"]).strip() or "No issues reported."
    log(f"[{verdict.upper()}] {angle_name}: {len(kept_findings)} kept finding(s)")
    final_reviews.append(
        {
            "angle": angle_name,
            "verdict": verdict,
            "summary": summary_text,
            "findings": kept_findings,
        }
    )

verdict_rank = {"pass": 0, "warn": 1, "block": 2}
overall = "pass"
total_kept = 0
for rev in final_reviews:
    if verdict_rank[rev["verdict"]] > verdict_rank[overall]:
        overall = rev["verdict"]
    total_kept += len(rev["findings"])

log(
    f"Verification summary: checked={total_candidates} confirmed={confirmed_count} "
    f"dropped={dropped_count} overall_verdict={overall}"
)

report = {
    "scope": scope_label,
    "inspect_ref": inspect_ref,
    "files_reviewed": len(changed_files),
    "diff_chunks": len(diff_chunks),
    "overall_verdict": overall,
    "verification_summary": {
        "checked_high_medium": total_candidates,
        "confirmed": confirmed_count,
        "dropped": dropped_count,
    },
    "reviews": final_reviews,
    "dropped_findings": dropped_findings,
    "total_findings": total_kept,
}
print(json.dumps(report, indent=2))
