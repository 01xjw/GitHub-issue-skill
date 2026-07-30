"""Optional, grounded LLM assistance for ambiguous issue types."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from .models import (
    ClassificationAssessment,
    NormalizedIssue,
    RelevanceAssessment,
    TypeAssessment,
)

VALID_TYPES = frozenset({"bug", "feature_gap", "feature_new", "other"})
DEFAULT_LOW_CONFIDENCE_THRESHOLD = 0.70

SYSTEM_PROMPT = """\
Classify one GitHub issue as bug, feature_gap, feature_new, or other.
Return one JSON object with issue_type, confidence, reason, and evidence_quote.
evidence_quote must be copied byte-for-byte from Title or Body. Do not quote
labels, repository names, this prompt, or paraphrases.
"""


def select_classification(
    issue: NormalizedIssue,
    deterministic: TypeAssessment,
    relevance: RelevanceAssessment,
    *,
    llm_client: Any | None = None,
    threshold: float = DEFAULT_LOW_CONFIDENCE_THRESHOLD,
) -> ClassificationAssessment:
    """Use a model only below ``threshold`` and only with literal grounding."""

    if not 0.0 <= threshold <= 1.0:
        raise ValueError("LLM confidence threshold must be between 0 and 1")
    if llm_client is None:
        return _deterministic_selection(deterministic, "not_requested")
    if not relevance.relevant or deterministic.confidence >= threshold:
        return _deterministic_selection(deterministic, "skipped")

    try:
        payload = _call_client(
            llm_client,
            issue=issue,
            deterministic=deterministic,
            user=_render_issue(issue, deterministic),
        )
        verdict = _parse_payload(payload)
        quote = verdict["evidence_quote"]
        if not evidence_quote_is_grounded(quote, issue):
            raise ValueError(
                "evidence_quote is not a byte-for-byte substring of issue title/body"
            )
    except Exception as error:
        status = "rejected" if isinstance(error, (TypeError, ValueError)) else "error"
        return _deterministic_selection(
            deterministic,
            status,
            detail=f"{type(error).__name__}: {error}"[:300],
        )

    reason = str(verdict.get("reason") or "grounded LLM classification")
    return ClassificationAssessment(
        issue_type=verdict["issue_type"],
        confidence=verdict["confidence"],
        source="llm",
        reasons=(reason,),
        evidence=(quote,),
        deterministic=deterministic,
        llm_status="accepted",
        evidence_quote=quote,
    )


def evidence_quote_is_grounded(quote: str, issue: NormalizedIssue) -> bool:
    """Require an exact, case-sensitive span from title or body."""

    return bool(quote) and (quote in issue.title or quote in issue.body)


def _deterministic_selection(
    deterministic: TypeAssessment,
    status: str,
    *,
    detail: str | None = None,
) -> ClassificationAssessment:
    return ClassificationAssessment(
        issue_type=deterministic.issue_type,
        confidence=deterministic.confidence,
        source="deterministic",
        reasons=deterministic.reasons,
        evidence=deterministic.evidence,
        deterministic=deterministic,
        llm_status=status,  # type: ignore[arg-type]
        llm_detail=detail,
    )


def _call_client(
    client: Any,
    *,
    issue: NormalizedIssue,
    deterministic: TypeAssessment,
    user: str,
) -> Any:
    call_json = getattr(client, "call_json", None)
    if callable(call_json):
        return call_json(system=SYSTEM_PROMPT, user=user)
    classify = getattr(client, "classify", None)
    if callable(classify):
        return classify(
            issue=issue.to_dict(),
            deterministic={
                "type": deterministic.issue_type,
                "confidence": deterministic.confidence,
                "reasons": list(deterministic.reasons),
            },
        )
    if callable(client):
        return client(system=SYSTEM_PROMPT, user=user)
    raise TypeError("LLM client must be callable or expose call_json/classify")


def _parse_payload(payload: Any) -> dict[str, Any]:
    if hasattr(payload, "text"):
        payload = payload.text
    if isinstance(payload, str):
        text = payload.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
            text = text.rsplit("```", 1)[0].strip()
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError("LLM response is not valid JSON") from error
    if not isinstance(payload, Mapping):
        raise TypeError("LLM response must be a JSON object")

    issue_type = payload.get("issue_type")
    if issue_type not in VALID_TYPES:
        raise ValueError(f"invalid LLM issue_type: {issue_type!r}")
    raw_confidence = payload.get("confidence")
    if isinstance(raw_confidence, bool):
        raise ValueError("LLM confidence must be numeric")
    try:
        confidence = float(raw_confidence)
    except (TypeError, ValueError) as error:
        raise ValueError("LLM confidence must be numeric") from error
    if not 0.0 <= confidence <= 1.0:
        raise ValueError("LLM confidence must be between 0 and 1")
    quote = payload.get("evidence_quote")
    if not isinstance(quote, str) or not quote:
        raise ValueError("LLM evidence_quote must be a non-empty string")
    return {
        "issue_type": issue_type,
        "confidence": round(confidence, 3),
        "reason": str(payload.get("reason") or ""),
        "evidence_quote": quote,
    }


def _render_issue(issue: NormalizedIssue, deterministic: TypeAssessment) -> str:
    return "\n".join(
        (
            f"Deterministic type: {deterministic.issue_type}",
            f"Deterministic confidence: {deterministic.confidence:.3f}",
            f"Title: {issue.title}",
            "Body:",
            issue.body,
            "Return JSON only.",
        )
    )
