"""JSON and Markdown renderers for ``review-report.v1``."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .screening import validate_review_report


def render_json_report(
    report: Mapping[str, Any],
    *,
    indent: int | None = 2,
) -> str:
    validate_review_report(report)
    return json.dumps(
        report,
        ensure_ascii=False,
        indent=indent,
        sort_keys=False,
        separators=(",", ":") if indent is None else None,
    ) + "\n"


def render_markdown_report(report: Mapping[str, Any]) -> str:
    validate_review_report(report)
    summary = report["summary"]
    completeness = report["completeness"]
    lines = [
        "# AMD/ROCm Issue Review Report",
        "",
        f"- Schema: `{report['schema_version']}`",
        f"- Generated: `{_md(report['generated_at'])}`",
        (
            "- Completeness: "
            f"`{'complete' if completeness['complete'] else 'partial'}` "
            f"({completeness['repositories_complete']}/"
            f"{completeness['repositories_requested']} repositories, "
            f"{completeness['issues_reviewed']}/"
            f"{completeness['issues_collected']} issues reviewed)"
        ),
        "",
        "## Summary",
        "",
        f"- Total records: {summary['total']}",
        "- Decisions: " + _counts(summary["decisions"]),
        "- Types: " + _counts(summary["types"]),
        "- Difficulties: " + _counts(summary["difficulties"]),
        (
            "- Target-scope skips: "
            f"{int(completeness.get('issues_scope_skipped') or 0)} "
            f"of {int(completeness.get('issues_discovered') or completeness['issues_collected'])} "
            "discovered issues"
        ),
        "",
        "## Repository completeness",
        "",
        "| Repository | Complete | Discovered | Scope skipped | Collected | Reviewed | Errors |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    target_scope = report.get("target_scope")
    if isinstance(target_scope, Mapping):
        lines.insert(4, f"- Target scope: `{_scope_text(target_scope)}`")
    for repository in report["repositories"]:
        lines.append(
            "| "
            + " | ".join(
                (
                    _md(repository["repo"]),
                    "yes" if repository["complete"] else "no",
                    str(repository.get("discovered", repository["collected"])),
                    str(repository.get("scope_skipped", 0)),
                    str(repository["collected"]),
                    str(repository["reviewed"]),
                    str(len(repository["errors"])),
                )
            )
            + " |"
        )

    lines.extend(("", "## Review records", ""))
    if not report["records"]:
        lines.extend(("_No reviewable issues._", ""))
    for record in report["records"]:
        issue = record["issue"]
        relevance = record["relevance"]
        classification = record["classification"]
        difficulty = record["difficulty"]
        scores = record["scores"]
        decision = record["decision"]
        discussion = record.get("discussion") or {}
        reference = (
            f"[{_md(issue['repo'])}#{issue['number']}]({issue['url']})"
            if issue["url"]
            else f"{_md(issue['repo'])}#{issue['number']}"
        )
        lines.extend(
            (
                f"### {reference} — {_md(issue['title'])}",
                "",
                f"- Decision: `{decision['status']}` — {_join(decision['reasons'])}",
                (
                    f"- Relevance: `{relevance['relevant']}` "
                    f"(score `{relevance['score']:.3f}`) — "
                    f"{_join(relevance['reasons'])}"
                ),
                (
                    f"- Type: `{classification['type']}` "
                    f"(confidence `{classification['confidence']:.3f}`, "
                    f"source `{classification['source']}`)"
                ),
                (
                    f"- Difficulty: `{difficulty['level']}` "
                    f"(score `{difficulty['score']:.3f}`) — "
                    f"{_join(difficulty['reasons'])}"
                ),
                (
                    f"- Value / risk / priority: `{scores['value']:.3f}` / "
                    f"`{scores['risk']:.3f}` / `{scores['priority']:.3f}`"
                ),
                (
                    f"- Discussion: {_md(discussion.get('summary') or 'not captured')} "
                    f"(comments `{discussion.get('comments_count', 0)}`, "
                    f"linked PRs `{len(discussion.get('linked_pull_requests') or [])}`)"
                ),
            )
        )
        llm = classification["llm"]
        if llm["status"] not in {"not_requested", "skipped"}:
            lines.append(
                f"- LLM assistance: `{llm['status']}`"
                + (f" — {_md(llm['detail'])}" if llm["detail"] else "")
            )
        lines.append("")

    lines.extend(("## Errors", ""))
    if not report["errors"]:
        lines.extend(("_None._", ""))
    else:
        for error in report["errors"]:
            location = _md(error["repo"])
            if error.get("issue_number"):
                location += f"#{error['issue_number']}"
            lines.append(
                f"- `{_md(error['type'])}` at {location}: {_md(error['message'])}"
            )
        lines.append("")
    return "\n".join(lines)


def _scope_text(scope: Mapping[str, Any]) -> str:
    gpus = scope.get("display_gpus")
    rendered_gpus = (
        ", ".join(str(value) for value in gpus)
        if isinstance(gpus, list) and gpus
        else "all GPUs"
    )
    rocm = scope.get("rocm_major_minor")
    rendered_rocm = f"ROCm {rocm}" if rocm else "all ROCm"
    return f"{rendered_gpus}; {rendered_rocm}"


def write_reports(
    report: Mapping[str, Any],
    json_path: Path | str,
    markdown_path: Path | str,
) -> tuple[Path, Path]:
    json_destination = Path(json_path)
    markdown_destination = Path(markdown_path)
    json_destination.parent.mkdir(parents=True, exist_ok=True)
    markdown_destination.parent.mkdir(parents=True, exist_ok=True)
    json_destination.write_text(render_json_report(report), encoding="utf-8")
    markdown_destination.write_text(render_markdown_report(report), encoding="utf-8")
    return json_destination, markdown_destination


def write_json_report(report: Mapping[str, Any], path: Path | str) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_json_report(report), encoding="utf-8")
    return destination


def write_markdown_report(report: Mapping[str, Any], path: Path | str) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_markdown_report(report), encoding="utf-8")
    return destination


render_json = render_json_report
render_markdown = render_markdown_report


def _counts(values: Mapping[str, Any]) -> str:
    return ", ".join(f"`{_md(name)}` {count}" for name, count in values.items())


def _join(values: list[str]) -> str:
    return "; ".join(_md(value) for value in values)


def _md(value: Any) -> str:
    return (
        str(value if value is not None else "")
        .replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("\r", " ")
        .replace("\n", " ")
    )


__all__ = [
    "render_json",
    "render_json_report",
    "render_markdown",
    "render_markdown_report",
    "write_json_report",
    "write_markdown_report",
    "write_reports",
]
