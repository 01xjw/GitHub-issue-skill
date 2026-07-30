"""Public surface for the standard-library review semantics."""

from .contracts import validate_review_record, validate_review_report
from .llm import (
    DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    evidence_quote_is_grounded,
    select_classification,
)
from .models import (
    REVIEW_RECORD_SCHEMA,
    REVIEW_REPORT_SCHEMA,
    ClassificationAssessment,
    Decision,
    DecisionAssessment,
    Difficulty,
    DifficultyAssessment,
    IssueType,
    NormalizedIssue,
    RelevanceAssessment,
    ReviewRecord,
    TypeAssessment,
    ValueRiskAssessment,
)
from .normalize import normalize_issue
from .semantics import (
    DeterministicAssessment,
    assess_difficulty,
    assess_value_risk,
    classify_issue_type,
    classify_relevance,
    deterministic_assessment,
    make_decision,
    score_risk,
    score_value,
)

classify_type = classify_issue_type
difficulty_score = assess_difficulty
value_score = score_value
risk_score = score_risk
screen_issue = deterministic_assessment

__all__ = [
    "ClassificationAssessment",
    "DEFAULT_LOW_CONFIDENCE_THRESHOLD",
    "Decision",
    "DecisionAssessment",
    "DeterministicAssessment",
    "Difficulty",
    "DifficultyAssessment",
    "IssueType",
    "NormalizedIssue",
    "REVIEW_RECORD_SCHEMA",
    "REVIEW_REPORT_SCHEMA",
    "RelevanceAssessment",
    "ReviewRecord",
    "TypeAssessment",
    "ValueRiskAssessment",
    "assess_difficulty",
    "assess_value_risk",
    "classify_issue_type",
    "classify_relevance",
    "classify_type",
    "deterministic_assessment",
    "difficulty_score",
    "evidence_quote_is_grounded",
    "make_decision",
    "normalize_issue",
    "risk_score",
    "screen_issue",
    "score_risk",
    "score_value",
    "select_classification",
    "validate_review_record",
    "validate_review_report",
    "value_score",
]
