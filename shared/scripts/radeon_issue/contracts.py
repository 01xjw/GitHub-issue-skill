"""Runtime validators for cross-mode workflow artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .screening import validate_review_record, validate_review_report


def validate_contract(payload: Mapping[str, Any]) -> None:
    if not isinstance(payload, Mapping):
        raise ValueError("artifact must be a JSON object")
    schema = payload.get("schema_version")
    if schema == "review-record.v1":
        validate_review_record(payload)
    elif schema == "review-report.v1":
        validate_review_report(payload)
    elif schema == "local-eligibility.v1":
        _validate_local_eligibility(payload)
    elif schema == "solve-selection.v1":
        _records(payload, "records")
        _string_list(payload.get("record_ids"), "record_ids")
    elif schema == "solve-batch.v1":
        _records(payload, "children")
        _records(payload, "advisories")
    elif schema == "advisory-plan.v1":
        if payload.get("evidence_status") != "unverified":
            raise ValueError("advisory plan must remain unverified")
        if payload.get("patch_allowed") is not False:
            raise ValueError("advisory plan must forbid patches")
        if payload.get("publish_allowed") is not False:
            raise ValueError("advisory plan must forbid publication")
        _nonempty(payload.get("record_id"), "record_id")
        _mapping(payload.get("proposal"), "proposal")
    elif schema == "review-collection.v1":
        _records(payload, "issues")
        _records(payload, "repositories")
        if payload.get("target_scope") is not None:
            _mapping(payload.get("target_scope"), "target_scope")
        if "skipped" in payload:
            _records(payload, "skipped")
        if not isinstance(payload.get("errors"), list):
            raise ValueError("collection errors must be a list")
    else:
        raise ValueError(f"unsupported workflow artifact schema: {schema!r}")


def _validate_local_eligibility(payload: Mapping[str, Any]) -> None:
    rows = _records(payload, "records")
    allowed = {"ready_to_reproduce", "plan_only", "blocked_environment"}
    for row in rows:
        _nonempty(row.get("record_id"), "eligibility.record_id")
        if row.get("status") not in allowed:
            raise ValueError("eligibility status is invalid")
        _mapping(row.get("gpu_requirements"), "gpu_requirements")
        _mapping(row.get("review_record"), "review_record")
    summary = _mapping(payload.get("summary"), "summary")
    for status in allowed:
        value = summary.get(status)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"summary.{status} must be non-negative")
    if sum(int(summary[status]) for status in allowed) != len(rows):
        raise ValueError("eligibility summary must equal record count")


def _records(payload: Mapping[str, Any], name: str) -> list[Mapping[str, Any]]:
    value = payload.get(name)
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError(f"{name} entries must be objects")
    return value


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _string_list(value: Any, name: str) -> None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{name} must be a string list")


def _nonempty(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


__all__ = ["validate_contract"]
