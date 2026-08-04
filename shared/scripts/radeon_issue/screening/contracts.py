"""Runtime validation for the public review JSON contracts."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .models import REVIEW_RECORD_SCHEMA, REVIEW_REPORT_SCHEMA

ISSUE_TYPES = frozenset({"bug", "feature_gap", "feature_new", "other"})
DIFFICULTIES = frozenset({"easy", "medium", "hard"})
DECISIONS = frozenset({"accepted", "deferred", "dropped"})
LLM_STATUSES = frozenset(
    {"not_requested", "skipped", "accepted", "rejected", "error"}
)


def validate_review_record(record: Mapping[str, Any]) -> None:
    data = _mapping(record, "review record")
    if data.get("schema_version") != REVIEW_RECORD_SCHEMA:
        raise ValueError(f"review record must use {REVIEW_RECORD_SCHEMA}")
    _nonempty_string(data.get("record_id"), "record_id")
    _nonempty_string(data.get("reviewed_at"), "reviewed_at")

    issue = _mapping(data.get("issue"), "issue")
    _nonempty_string(issue.get("repo"), "issue.repo")
    _positive_int(issue.get("number"), "issue.number")
    if not isinstance(issue.get("labels"), list):
        raise ValueError("issue.labels must be a list")

    relevance = _mapping(data.get("relevance"), "relevance")
    if not isinstance(relevance.get("relevant"), bool):
        raise ValueError("relevance.relevant must be boolean")
    _unit_score(relevance.get("score"), "relevance.score")
    _unit_score(relevance.get("confidence"), "relevance.confidence")
    _string_list(relevance.get("reasons"), "relevance.reasons", nonempty=True)
    _string_list(relevance.get("evidence"), "relevance.evidence")

    classification = _mapping(data.get("classification"), "classification")
    if classification.get("type") not in ISSUE_TYPES:
        raise ValueError("classification.type is invalid")
    _unit_score(classification.get("confidence"), "classification.confidence")
    if classification.get("source") not in {"deterministic", "llm"}:
        raise ValueError("classification.source is invalid")
    _string_list(classification.get("reasons"), "classification.reasons", nonempty=True)
    deterministic = _mapping(
        classification.get("deterministic"), "classification.deterministic"
    )
    if deterministic.get("type") not in ISSUE_TYPES:
        raise ValueError("classification.deterministic.type is invalid")
    _unit_score(
        deterministic.get("confidence"), "classification.deterministic.confidence"
    )
    llm = _mapping(classification.get("llm"), "classification.llm")
    if llm.get("status") not in LLM_STATUSES:
        raise ValueError("classification.llm.status is invalid")
    if classification.get("source") == "llm":
        quote = llm.get("evidence_quote")
        _nonempty_string(quote, "classification.llm.evidence_quote")
        if llm.get("status") != "accepted":
            raise ValueError("LLM-sourced classification must have accepted status")

    difficulty = _mapping(data.get("difficulty"), "difficulty")
    if difficulty.get("level") not in DIFFICULTIES:
        raise ValueError("difficulty.level is invalid")
    _unit_score(difficulty.get("score"), "difficulty.score")
    _string_list(difficulty.get("reasons"), "difficulty.reasons", nonempty=True)

    scores = _mapping(data.get("scores"), "scores")
    for name in ("value", "risk", "priority"):
        _unit_score(scores.get(name), f"scores.{name}")
    _string_list(scores.get("value_reasons"), "scores.value_reasons", nonempty=True)
    _string_list(scores.get("risk_reasons"), "scores.risk_reasons", nonempty=True)

    decision = _mapping(data.get("decision"), "decision")
    if decision.get("status") not in DECISIONS:
        raise ValueError("decision.status is invalid")
    _string_list(decision.get("reasons"), "decision.reasons", nonempty=True)
    _mapping(data.get("completeness"), "completeness")
    if not isinstance(data.get("errors"), list):
        raise ValueError("review record errors must be a list")


def validate_review_report(report: Mapping[str, Any]) -> None:
    data = _mapping(report, "review report")
    if data.get("schema_version") != REVIEW_REPORT_SCHEMA:
        raise ValueError(f"review report must use {REVIEW_REPORT_SCHEMA}")
    _nonempty_string(data.get("generated_at"), "generated_at")
    repositories = data.get("repositories")
    records = data.get("records")
    errors = data.get("errors")
    if not isinstance(repositories, list):
        raise ValueError("repositories must be a list")
    if not isinstance(records, list):
        raise ValueError("records must be a list")
    if not isinstance(errors, list):
        raise ValueError("errors must be a list")
    if data.get("target_scope") is not None:
        _mapping(data.get("target_scope"), "target_scope")
    if "skipped" in data and not isinstance(data.get("skipped"), list):
        raise ValueError("skipped must be a list")
    for entry in repositories:
        item = _mapping(entry, "repository result")
        _nonempty_string(item.get("repo"), "repository result repo")
        if not isinstance(item.get("complete"), bool):
            raise ValueError("repository result complete must be boolean")
        for name in ("collected", "reviewed"):
            _nonnegative_int(item.get(name), f"repository result {name}")
        for name in ("discovered", "scope_skipped"):
            if name in item:
                _nonnegative_int(item.get(name), f"repository result {name}")
        if not isinstance(item.get("errors"), list):
            raise ValueError("repository result errors must be a list")

    ids: set[str] = set()
    for record in records:
        validate_review_record(record)
        record_id = str(record["record_id"])
        if record_id in ids:
            raise ValueError(f"duplicate record_id: {record_id}")
        ids.add(record_id)

    completeness = _mapping(data.get("completeness"), "completeness")
    if not isinstance(completeness.get("complete"), bool):
        raise ValueError("completeness.complete must be boolean")
    for name in (
        "repositories_requested",
        "repositories_complete",
        "repositories_failed",
        "issues_collected",
        "issues_reviewed",
    ):
        _nonnegative_int(completeness.get(name), f"completeness.{name}")
    for name in ("issues_discovered", "issues_scope_skipped"):
        if name in completeness:
            _nonnegative_int(completeness.get(name), f"completeness.{name}")
    if completeness.get("issues_reviewed") != len(records):
        raise ValueError("completeness.issues_reviewed must equal record count")

    summary = _mapping(data.get("summary"), "summary")
    if summary.get("total") != len(records):
        raise ValueError("summary.total must equal record count")
    for group, choices in (
        ("decisions", DECISIONS),
        ("types", ISSUE_TYPES),
        ("difficulties", DIFFICULTIES),
    ):
        counts = _mapping(summary.get(group), f"summary.{group}")
        for choice in choices:
            _nonnegative_int(counts.get(choice), f"summary.{group}.{choice}")
        if sum(int(counts[choice]) for choice in choices) != len(records):
            raise ValueError(f"summary.{group} counts must equal record count")


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _nonempty_string(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _string_list(value: Any, name: str, *, nonempty: bool = False) -> None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{name} must be a string list")
    if nonempty and not value:
        raise ValueError(f"{name} must not be empty")


def _positive_int(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def _nonnegative_int(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _unit_score(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
