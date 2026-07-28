#!/usr/bin/env python3
"""Render a handoff artifact as a short readable digest.

Contract JSON runs to hundreds of lines. Skills print these digests instead so
the reviewer sees what changed without opening the file, and so an agent
driving the pipeline can quote a real value rather than paraphrasing.

Usage:
    summarize.py --file handoffs/change-set.v1.json
    summarize.py --run-dir ./gh_fix_gh-vllm-12345_20260728_143000
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_handoff import CONTRACTS  # noqa: E402

MISSING = "-"


def trim(value, limit: int = 88) -> str:
    # Only None is "absent". A count of 0 and False are real values.
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def bullet(label: str, value, indent: int = 4, limit: int = 88) -> str:
    return f"{' ' * indent}{label:<22} {trim(value, limit) or MISSING}"


def tri(value) -> str:
    """Render a tri-state field. None means 'no evidence', not 'false'."""
    if value is True:
        return "yes"
    if value is False:
        return "no"
    return "unknown (no evidence)"


# --- per-contract renderers ------------------------------------------------


def render_intake(d: dict) -> list[str]:
    issue = d.get("issue_ref", {})
    problem = d.get("problem", {})
    snap = d.get("screening_snapshot", {})
    repro = d.get("repro_hints", {})
    gpu = (d.get("environment_hints", {}) or {}).get("gpu_requirements", {}) or {}
    seeds = d.get("locate_seeds", {})
    return [
        bullet("issue", f"{issue.get('repo')}#{issue.get('number')}"),
        bullet("url", issue.get("url")),
        bullet("type", problem.get("type")),
        bullet("title", problem.get("title")),
        bullet("difficulty", snap.get("difficulty")),
        bullet("overall score", snap.get("overall_score")),
        bullet("repro readiness", repro.get("readiness")),
        bullet("gpu for repro", tri(gpu.get("reproduction_required"))),
        bullet("gpu for validation", tri(gpu.get("validation_required"))),
        bullet("topology", gpu.get("topology")),
        bullet("locate seeds", f"{len(seeds.get('symbols', []))} symbols, "
                               f"{len(seeds.get('priority_paths', []))} paths"),
    ]


def render_location_plan(d: dict) -> list[str]:
    src = d.get("source_ref", {})
    scope = d.get("code_scope", {})
    unc = d.get("uncertainty", {})
    rocm = d.get("rocm_focus", {})
    candidates = d.get("candidate_locations", []) or []
    lines = [
        bullet("repo", src.get("repo")),
        bullet("clone status", src.get("clone_status")),
        bullet("commit", (src.get("commit") or MISSING)[:12]),
        bullet("difficulty", scope.get("difficulty")),
        bullet("confidence", scope.get("confidence")),
        bullet("candidates", len(candidates)),
        bullet("kernel paths", len(rocm.get("kernel_paths", []) or [])),
        bullet("test targets", len(d.get("test_targets", []) or [])),
        bullet("uncertainty", unc.get("level")),
    ]
    primary = [c for c in candidates if c.get("role") == "primary"][:5]
    if primary:
        lines.append("    top candidates:")
        for c in primary:
            lines.append(f"      {c.get('score'):>4}  {trim(c.get('path'), 70)}")
    for reason in (unc.get("clarifications_needed") or [])[:3]:
        lines.append(f"    needs: {trim(reason, 76)}")
    return lines


def render_reproduction_report(d: dict) -> list[str]:
    plan = d.get("reproduction_plan", {})
    env = d.get("environment", {})
    ex = d.get("execution", {})
    match = env.get("match", {}) or {}
    container = match.get("container") or {}
    lines = [
        bullet("strategy", plan.get("strategy")),
        bullet("readiness", plan.get("readiness")),
        bullet("container", f"{match.get('status')} {container.get('name') or ''}"),
        bullet("backend", (env.get("backend", {}) or {}).get("type")),
        bullet("execution status", ex.get("status")),
        bullet("outcome", ex.get("outcome")),
        bullet("reproduced", tri(ex.get("reproduced"))),
        bullet("repro rate", ex.get("repro_rate")),
        bullet("exit code", ex.get("exit_code")),
    ]
    if ex.get("reserved_reason"):
        lines.append(f"    reason: {trim(ex['reserved_reason'], 76)}")
    fp = env.get("fingerprint", {}) or {}
    if fp.get("captured"):
        lines.append(bullet("fingerprint", f"ROCm {fp.get('rocm_version')} "
                                           f"{fp.get('gfx_arch') or ''}"))
    return lines


def render_implementation_plan(d: dict) -> list[str]:
    root = d.get("root_cause", {})
    candidates = d.get("candidate_solutions", []) or []
    lines = [
        bullet("problem type", d.get("problem_type")),
        bullet("root cause", root.get("hypothesis")),
        bullet("confidence", root.get("confidence")),
        bullet("candidates", len(candidates)),
        bullet("recommended", d.get("recommended")),
    ]
    for c in candidates[:4]:
        marker = "*" if c.get("id") == d.get("recommended") else " "
        est = c.get("estimated_change", {}) or {}
        lines.append(
            f"    {marker} {c.get('id'):<8} {trim(c.get('title'), 34):<34} "
            f"risk={(c.get('risk', {}) or {}).get('level', '?'):<6} "
            f"files={est.get('file_count', '?')}"
        )
    return lines


def render_change_set(d: dict) -> list[str]:
    edits = d.get("edits", []) or []
    build = d.get("build", {}) or {}
    tests = d.get("tests", {}) or {}
    report = tests.get("report", {}) or {}
    gate = d.get("quality_gate", {}) or {}
    ex = d.get("execution", {}) or {}
    feedback = d.get("feedback", {}) or {}
    applied = sum(1 for e in edits if e.get("status") == "applied")
    with_diff = sum(1 for e in edits if e.get("diff"))
    lines = [
        bullet("edits", f"{len(edits)} planned, {applied} applied, {with_diff} with diff"),
        bullet("static checks", (d.get("static_checks", {}) or {}).get("status")),
        bullet("build", f"{build.get('status')} ({build.get('system') or 'n/a'})"),
        bullet("tests", f"{tests.get('status')} "
                        f"passed={report.get('passed')} failed={report.get('failed')}"),
        bullet("execution", ex.get("status")),
        bullet("quality gate", tri(gate.get("passed"))),
    ]
    for e in edits[:5]:
        lines.append(f"      {e.get('change_kind', '?'):<7} {trim(e.get('path'), 66)}")
    for reason in (gate.get("reasons") or [])[:3]:
        lines.append(f"    gate: {trim(reason, 76)}")
    if feedback.get("to_module"):
        lines.append(f"    FEEDBACK -> {feedback['to_module']}: "
                     f"{trim(feedback.get('reason'), 60)}")
    return lines


def render_validation_report(d: dict) -> list[str]:
    gpu = d.get("gpu_eval", {}) or {}
    verdict = d.get("verdict", {}) or {}
    targeted = d.get("targeted_validation", {}) or {}
    tol = gpu.get("tolerance", {}) or {}
    baseline = gpu.get("baseline_vs_fixed", {}) or {}
    regression = baseline.get("regression", {}) or {}
    lines = [
        bullet("gpu eval", f"triggered={gpu.get('triggered')} status={gpu.get('status')}"),
        bullet("method", ", ".join(gpu.get("method", []) or []) or MISSING),
        bullet("reference", (gpu.get("reference", {}) or {}).get("kind")),
        bullet("tolerance", f"{tol.get('dtype') or '?'} rtol={tol.get('rtol')} "
                            f"atol={tol.get('atol')} ({tol.get('source')})"),
        bullet("fixed orig issue", tri(baseline.get("fixed_original_issue"))),
        bullet("perf regression", tri(regression.get("performance"))),
        bullet("precision regr.", tri(regression.get("precision"))),
        bullet("tests rerun", len(targeted.get("tests_rerun", []) or [])),
        bullet("fix confirmed", tri(verdict.get("fix_confirmed"))),
        bullet("confidence", verdict.get("confidence")),
        bullet("evidence refs", len(verdict.get("evidence_refs", []) or [])),
    ]
    for reason in (gpu.get("trigger_reasons") or [])[:3]:
        lines.append(f"    trigger: {trim(reason, 74)}")
    return lines


def render_solution_report(d: dict) -> list[str]:
    comp = d.get("completeness", {}) or {}
    pr = d.get("pr_draft", {}) or {}
    publish = d.get("publish", {}) or {}
    compliance = d.get("contribution_compliance", {}) or {}
    lines = [
        bullet("completeness", comp.get("verdict")),
        bullet("rollback to", comp.get("rollback_to")),
        bullet("pr title", pr.get("title")),
        bullet("de-AI applied", tri(pr.get("de_ai_applied"))),
        bullet("disclosure", "present" if pr.get("ai_disclosure") else "MISSING"),
        bullet("contributing read", tri(compliance.get("contributing_read"))),
        bullet("dco signoff", tri(compliance.get("dco_signoff"))),
        bullet("publish status", publish.get("status")),
        bullet("needs confirm", tri(publish.get("requires_user_confirmation"))),
        bullet("branch", publish.get("branch")),
        bullet("pr url", publish.get("pr_url")),
    ]
    for reason in (comp.get("reasons") or [])[:3]:
        lines.append(f"    reason: {trim(reason, 74)}")
    return lines


RENDERERS = {
    "intake.v1": render_intake,
    "location-plan.v1": render_location_plan,
    "reproduction-report.v1": render_reproduction_report,
    "implementation-plan.v1": render_implementation_plan,
    "change-set.v1": render_change_set,
    "validation-report.v1": render_validation_report,
    "solution-report.v1": render_solution_report,
}


def summarize(payload: dict, source: Path | None = None) -> str:
    version = str(payload.get("schema_version", ""))
    contract = CONTRACTS.get(version)
    label = contract.label if contract else (version or "unknown artifact")
    head = f"  {label}"
    if payload.get("task_id"):
        head += f"  [{payload['task_id']}]"
    lines = ["", head, "  " + "-" * 74]

    renderer = RENDERERS.get(version)
    if renderer:
        lines += renderer(payload)
    else:
        for key in sorted(payload):
            if not isinstance(payload[key], (dict, list)):
                lines.append(bullet(key, payload[key]))

    if payload.get("next_module"):
        lines.append(bullet("next module", payload["next_module"]))
    if source:
        lines.append(bullet("source", source, limit=400))
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize handoff artifacts")
    parser.add_argument("--file", type=Path, help="one artifact")
    parser.add_argument("--run-dir", type=Path, help="summarize every recorded contract")
    args = parser.parse_args()

    if not args.file and not args.run_dir:
        parser.error("pass --file or --run-dir")

    targets: list[Path] = []
    if args.file:
        targets.append(args.file)
    if args.run_dir:
        state_file = args.run_dir / "state.json"
        if state_file.is_file():
            recorded = json.loads(state_file.read_text(encoding="utf-8"))
            ordered = [v for v in CONTRACTS if v in recorded.get("artifacts", {})]
            targets += [Path(recorded["artifacts"][v]) for v in ordered]
        else:
            targets += sorted((args.run_dir / "handoffs").glob("*.v1.json"))

    if not targets:
        print("No artifacts recorded yet.", file=sys.stderr)
        return 1

    failures = 0
    for path in targets:
        if not path.is_file():
            print(f"  (missing: {path})", file=sys.stderr)
            failures += 1
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            print(f"  (invalid JSON: {path}: {error})", file=sys.stderr)
            failures += 1
            continue
        print(summarize(payload, path))
    return 1 if failures and failures == len(targets) else 0


if __name__ == "__main__":
    sys.exit(main())
