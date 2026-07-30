"""Small immutable models for deterministic issue review."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

IssueType = Literal["bug", "feature_gap", "feature_new", "other"]
Difficulty = Literal["easy", "medium", "hard"]
Decision = Literal["accepted", "deferred", "dropped"]

REVIEW_RECORD_SCHEMA = "review-record.v1"
REVIEW_REPORT_SCHEMA = "review-report.v1"


@dataclass(frozen=True, slots=True)
class NormalizedIssue:
    """The stable subset of a GitHub issue consumed by the semantic kernel."""

    repo: str
    number: int
    title: str
    body: str
    url: str
    state: str
    author: str
    created_at: str
    updated_at: str
    labels: tuple[str, ...] = ()
    comments_count: int = 0
    reactions: dict[str, int] = field(default_factory=dict)
    comments: tuple[str, ...] = ()
    linked_pull_requests: tuple[dict[str, Any], ...] = ()
    timeline_count: int = 0

    @property
    def original_text(self) -> str:
        """Text authored as the issue title/body, without prompt scaffolding."""

        return f"{self.title}\n{self.body}"

    @property
    def semantic_text(self) -> str:
        parts = [self.title, self.body, " ".join(self.labels), *self.comments]
        return "\n".join(part for part in parts if part)

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "number": self.number,
            "title": self.title,
            "body": self.body,
            "url": self.url,
            "state": self.state,
            "author": self.author,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "labels": list(self.labels),
            "comments_count": self.comments_count,
            "reactions": dict(self.reactions),
            "linked_pull_requests": [
                dict(value) for value in self.linked_pull_requests
            ],
            "timeline_count": self.timeline_count,
        }


@dataclass(frozen=True, slots=True)
class RelevanceAssessment:
    relevant: bool
    score: float
    confidence: float
    reasons: tuple[str, ...]
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "relevant": self.relevant,
            "score": self.score,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True, slots=True)
class TypeAssessment:
    issue_type: IssueType
    confidence: float
    reasons: tuple[str, ...]
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ClassificationAssessment:
    issue_type: IssueType
    confidence: float
    source: Literal["deterministic", "llm"]
    reasons: tuple[str, ...]
    evidence: tuple[str, ...]
    deterministic: TypeAssessment
    llm_status: Literal["not_requested", "skipped", "accepted", "rejected", "error"]
    llm_detail: str | None = None
    evidence_quote: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.issue_type,
            "confidence": self.confidence,
            "source": self.source,
            "reasons": list(self.reasons),
            "evidence": list(self.evidence),
            "deterministic": {
                "type": self.deterministic.issue_type,
                "confidence": self.deterministic.confidence,
                "reasons": list(self.deterministic.reasons),
            },
            "llm": {
                "status": self.llm_status,
                "detail": self.llm_detail,
                "evidence_quote": self.evidence_quote,
            },
        }


@dataclass(frozen=True, slots=True)
class DifficultyAssessment:
    difficulty: Difficulty
    score: float
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.difficulty,
            "score": self.score,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class ValueRiskAssessment:
    value: float
    risk: float
    priority: float
    value_reasons: tuple[str, ...]
    risk_reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "risk": self.risk,
            "priority": self.priority,
            "value_reasons": list(self.value_reasons),
            "risk_reasons": list(self.risk_reasons),
        }


@dataclass(frozen=True, slots=True)
class DecisionAssessment:
    status: Decision
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "reasons": list(self.reasons)}


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    record_id: str
    reviewed_at: str
    issue: NormalizedIssue
    relevance: RelevanceAssessment
    classification: ClassificationAssessment
    difficulty: DifficultyAssessment
    scores: ValueRiskAssessment
    decision: DecisionAssessment

    def to_dict(self) -> dict[str, Any]:
        issue = self.issue.to_dict()
        return {
            "schema_version": REVIEW_RECORD_SCHEMA,
            "record_id": self.record_id,
            "reviewed_at": self.reviewed_at,
            "issue": issue,
            "issue_ref": {
                key: issue[key]
                for key in ("repo", "number", "url", "state", "title", "updated_at")
            },
            "relevance": self.relevance.to_dict(),
            "classification": self.classification.to_dict(),
            "difficulty": self.difficulty.to_dict(),
            "scores": self.scores.to_dict(),
            "decision": self.decision.to_dict(),
            "discussion": {
                "comments_count": self.issue.comments_count,
                "timeline_events": self.issue.timeline_count,
                "summary": (
                    "active discussion with linked implementation evidence"
                    if self.issue.comments_count
                    and self.issue.linked_pull_requests
                    else "active discussion"
                    if self.issue.comments_count
                    else "no discussion captured"
                ),
                "linked_pull_requests": [
                    dict(value) for value in self.issue.linked_pull_requests
                ],
            },
            "completeness": {
                "title_present": bool(self.issue.title.strip()),
                "body_present": bool(self.issue.body.strip()),
                "url_present": bool(self.issue.url.strip()),
                "timestamps_present": bool(
                    self.issue.created_at.strip() and self.issue.updated_at.strip()
                ),
            },
            "errors": [],
        }
