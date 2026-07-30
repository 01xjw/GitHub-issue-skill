"""Deterministic AMD/ROCm issue semantics.

All decisions in this module are pure functions of a normalized issue.  The
patterns intentionally favour explainable false negatives over accepting
NVIDIA-only reports that merely contain an ``AMD EPYC`` CPU or a ``ROCm: N/A``
environment line.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Pattern

from .models import (
    DecisionAssessment,
    DifficultyAssessment,
    NormalizedIssue,
    RelevanceAssessment,
    TypeAssessment,
    ValueRiskAssessment,
)
from .normalize import normalize_issue

AMD_HEADLINE_RE = re.compile(
    r"\b(?:amd|rocm|radeon|hip|aiter|instinct|gfx\d{3,4}[a-z]?|"
    r"mi\s?(?:50|60|100|200|210|250x?|300[axk]?|308x?|325x?|"
    r"350x?|355x?|450|455x?)|rx\s?\d{4}(?:\s?(?:xt|xtx))?)\b",
    re.IGNORECASE,
)
AMD_DEVICE_RE = re.compile(
    r"\b(?:radeon|instinct|aiter|cdna\d?|rdna\d?(?:\.\d)?|"
    r"gfx\d{3,4}[a-z]?|mi\s?\d{2,3}[axk]?|rx\s?\d{4}(?:\s?(?:xt|xtx))?)\b",
    re.IGNORECASE,
)
AMD_GENERIC_RE = re.compile(r"\b(?:amd|rocm|hip)\b", re.IGNORECASE)
BOILERPLATE_RE = re.compile(
    r"(?:amd\s+epyc|rocm[^\n:]{0,40}:\s*(?:n/?a|none|false|not available)|"
    r"hip[^\n:]{0,40}:\s*(?:n/?a|none|false|not available))",
    re.IGNORECASE,
)
NVIDIA_RE = re.compile(
    r"\b(?:nvidia|cuda|cudnn|nccl|cutlass|cublas|tensor[ -]?rt|"
    r"flashinfer|nvfp\d+|nvlink|hopper|blackwell|ampere|"
    r"[abgh]\s?100|[bgh]\s?200|rtx\s?\d{3,4}|sm_?\d{2,3})\b",
    re.IGNORECASE,
)

BUG_PATTERNS: tuple[tuple[Pattern[str], float], ...] = (
    (
        re.compile(
            r"\b(?:bug|crash(?:es|ed)?|segfault|segmentation fault|hang(?:s|ing)?|"
            r"regression|fail(?:s|ed|ure)?|error|exception|traceback|"
            r"incorrect|wrong|corrupt(?:s|ion|ed)?|deadlock|assertion|oom|nan)\b",
            re.IGNORECASE,
        ),
        1.35,
    ),
    (re.compile(r"\b(?:does not|doesn't|did not|won't)\s+work\b", re.I), 1.2),
)
GAP_PATTERNS: tuple[tuple[Pattern[str], float], ...] = (
    (
        re.compile(
            r"\b(?:not supported|unsupported|not implemented|unimplemented|"
            r"missing support|support is missing|lacks? support|parity gap)\b",
            re.IGNORECASE,
        ),
        1.9,
    ),
    (
        re.compile(
            r"\b(?:works?|available|supported)\s+(?:on|with)\s+"
            r"(?:cuda|nvidia).{0,100}\b(?:rocm|amd|hip)\b",
            re.IGNORECASE | re.DOTALL,
        ),
        1.7,
    ),
    (
        re.compile(
            r"\b(?:rocm|amd|hip)\b.{0,80}\b(?:lacks?|missing|unsupported)\b",
            re.IGNORECASE | re.DOTALL,
        ),
        1.5,
    ),
)
NEW_PATTERNS: tuple[tuple[Pattern[str], float], ...] = (
    (
        re.compile(
            r"\b(?:feature request|new feature|new model|new architecture|"
            r"new dtype|new backend|roadmap|proposal|request for comments|rfc)\b",
            re.IGNORECASE,
        ),
        1.7,
    ),
    (
        re.compile(
            r"\b(?:add|introduce|implement|enable)\s+(?:initial\s+)?support\b",
            re.IGNORECASE,
        ),
        1.45,
    ),
    (
        re.compile(
            r"\bsupport\s+for\s+(?:a\s+)?(?:new|latest)\b",
            re.IGNORECASE,
        ),
        1.35,
    ),
)

HARD_STRONG_RE = re.compile(
    r"\b(?:compiler|llvm|mlir|codegen|assembly|isa|linker|driver|firmware)\b",
    re.IGNORECASE,
)
HARD_SCOPE_RE = re.compile(
    r"\b(?:multi[- ]node|distributed|collective|rccl|race condition|"
    r"numerical accuracy|memory consistency|cross[- ]repository)\b",
    re.IGNORECASE,
)
KERNEL_RE = re.compile(
    r"\b(?:gpu kernel|triton kernel|hip kernel|kernel launch|aotriton)\b",
    re.IGNORECASE,
)
EASY_RE = re.compile(
    r"\b(?:documentation|docs?|typo|readme|config(?:uration)?|yaml|json|"
    r"python import|module not found|dependency|package|argument|validation|"
    r"version check|error message)\b",
    re.IGNORECASE,
)
REPRO_RE = re.compile(
    r"\b(?:steps? to reproduce|reproduction|reproducer|minimal example|"
    r"expected behavior|actual behavior|traceback|error log)\b",
    re.IGNORECASE,
)
SEVERITY_RE = re.compile(
    r"\b(?:crash|segfault|corrupt|deadlock|hang|regression|incorrect|wrong|"
    r"data loss|oom|nan)\b",
    re.IGNORECASE,
)
BLOCKER_RE = re.compile(
    r"\b(?:blocker|blocking|critical|production|security|cannot deploy)\b",
    re.IGNORECASE,
)
NUMERICAL_RE = re.compile(
    r"\b(?:accuracy|precision|numerical|quantization|fp8|fp4|nan|overflow)\b",
    re.IGNORECASE,
)
BROAD_RE = re.compile(
    r"\b(?:roadmap|umbrella|rfc|request for comments|refactor|redesign|"
    r"new architecture|multi[- ]backend)\b",
    re.IGNORECASE,
)
NOISE_LABELS = frozenset(
    {"duplicate", "invalid", "wontfix", "wont fix", "not planned", "question"}
)


@dataclass(frozen=True, slots=True)
class DeterministicAssessment:
    relevance: RelevanceAssessment
    classification: TypeAssessment
    difficulty: DifficultyAssessment
    scores: ValueRiskAssessment


def classify_relevance(
    issue: Mapping[str, Any] | NormalizedIssue,
    *,
    repo: str | None = None,
) -> RelevanceAssessment:
    candidate = normalize_issue(issue, repo=repo)
    score = 0.0
    reasons: list[str] = []
    evidence: list[str] = []

    owner = candidate.repo.split("/", 1)[0].casefold()
    if owner in {"rocm", "amd"}:
        score += 0.78
        reasons.append("repository is owned by the AMD/ROCm organization")
        evidence.append(f"repository:{candidate.repo}")

    headline = "\n".join((candidate.title, " ".join(candidate.labels)))
    headline_hits = _unique_matches(AMD_HEADLINE_RE, headline)
    if headline_hits:
        score += 0.68
        reasons.append("title or labels explicitly name AMD/ROCm hardware")
        evidence.extend(headline_hits)

    body_lines = [*candidate.body.splitlines(), *candidate.comments]
    device_hits: list[str] = []
    generic_hits: list[str] = []
    for line in body_lines:
        if not line.strip():
            continue
        device_hits.extend(_unique_matches(AMD_DEVICE_RE, line))
        if not BOILERPLATE_RE.search(line):
            generic_hits.extend(_unique_matches(AMD_GENERIC_RE, line))
    device_hits = _unique(device_hits)
    generic_hits = _unique(generic_hits)
    if device_hits:
        score += 0.58
        reasons.append("issue text names an AMD device or architecture")
        evidence.extend(device_hits)
    elif generic_hits:
        score += 0.48
        reasons.append("issue text explicitly names ROCm/AMD/HIP")
        evidence.extend(generic_hits)

    has_real_amd_signal = bool(
        owner in {"rocm", "amd"} or headline_hits or device_hits or generic_hits
    )
    nvidia_hits = _unique_matches(NVIDIA_RE, candidate.semantic_text)
    if nvidia_hits and not has_real_amd_signal:
        return RelevanceAssessment(
            relevant=False,
            score=0.0,
            confidence=0.98,
            reasons=("issue is NVIDIA/CUDA-only and has no genuine AMD target",),
            evidence=tuple(nvidia_hits[:8]),
        )

    score = round(_clamp(score), 3)
    relevant = score >= 0.45
    if not reasons:
        reasons.append("no auditable AMD/ROCm target was found")
    confidence = (
        min(0.99, 0.72 + score * 0.25)
        if relevant
        else min(0.98, 0.82 + (0.45 - score) * 0.3)
    )
    return RelevanceAssessment(
        relevant=relevant,
        score=score,
        confidence=round(confidence, 3),
        reasons=tuple(reasons),
        evidence=tuple(_unique(evidence)[:12]),
    )


def classify_issue_type(
    issue: Mapping[str, Any] | NormalizedIssue,
    relevance: RelevanceAssessment | None = None,
    *,
    repo: str | None = None,
) -> TypeAssessment:
    candidate = normalize_issue(issue, repo=repo)
    relevance = relevance or classify_relevance(candidate)
    if not relevance.relevant:
        return TypeAssessment(
            issue_type="other",
            confidence=0.98,
            reasons=("non-AMD/ROCm issues are outside the executable taxonomy",),
            evidence=(),
        )

    text = candidate.semantic_text
    labels = {label.casefold() for label in candidate.labels}
    scores = {"bug": 0.0, "feature_gap": 0.0, "feature_new": 0.0}
    evidence: dict[str, list[str]] = {name: [] for name in scores}

    if "bug" in labels or "regression" in labels:
        scores["bug"] += 2.6
        evidence["bug"].append("label:bug")
    if {"feature gap", "missing feature", "parity"} & labels:
        scores["feature_gap"] += 2.3
        evidence["feature_gap"].append("label:feature gap")
    if {"enhancement", "feature", "feature request", "rfc"} & labels:
        scores["feature_new"] += 1.2
        evidence["feature_new"].append("label:feature/enhancement")

    for name, patterns in (
        ("bug", BUG_PATTERNS),
        ("feature_gap", GAP_PATTERNS),
        ("feature_new", NEW_PATTERNS),
    ):
        for pattern, weight in patterns:
            hits = _unique_matches(pattern, text)
            if hits:
                scores[name] += weight * min(len(hits), 3)
                evidence[name].extend(hits)

    best = max(("bug", "feature_gap", "feature_new"), key=lambda item: scores[item])
    best_score = scores[best]
    if best_score == 0:
        return TypeAssessment(
            issue_type="other",
            confidence=0.55,
            reasons=("AMD/ROCm relevance is clear but issue intent is ambiguous",),
            evidence=(),
        )

    ordered = sorted(scores.values(), reverse=True)
    margin = best_score - ordered[1]
    confidence = _clamp(0.56 + 0.065 * min(best_score, 4.5) + 0.07 * min(margin, 2.0))
    if margin < 0.35:
        confidence = min(confidence, 0.66)
    descriptions = {
        "bug": "failure, regression, or incorrect-behavior signals dominate",
        "feature_gap": "an existing backend capability is missing on AMD/ROCm",
        "feature_new": "the issue requests a new capability or roadmap item",
    }
    return TypeAssessment(
        issue_type=best,  # type: ignore[arg-type]
        confidence=round(confidence, 3),
        reasons=(descriptions[best],),
        evidence=tuple(_unique(evidence[best])[:10]),
    )


def assess_difficulty(
    issue: Mapping[str, Any] | NormalizedIssue,
    classification: TypeAssessment | None = None,
    *,
    repo: str | None = None,
) -> DifficultyAssessment:
    candidate = normalize_issue(issue, repo=repo)
    text = candidate.semantic_text
    strong = _unique_matches(HARD_STRONG_RE, text)
    broad_scope = _unique_matches(HARD_SCOPE_RE, text)
    kernels = _unique_matches(KERNEL_RE, text)
    easy = _unique_matches(EASY_RE, text)
    classification = classification or classify_issue_type(candidate)

    weight = 3 * len(strong) + 2 * len(broad_scope) + len(kernels)
    broad_feature = (
        classification.issue_type == "feature_new" and bool(BROAD_RE.search(text))
    )
    if broad_feature:
        weight += 2
    reasons: list[str] = []
    if strong:
        reasons.append("low-level compiler/driver scope: " + ", ".join(strong[:5]))
    if broad_scope:
        reasons.append("cross-component or distributed scope: " + ", ".join(broad_scope[:5]))
    if kernels:
        reasons.append("GPU kernel work may require hardware-specific validation")
    if broad_feature:
        reasons.append("new feature is framed as an RFC, roadmap, or broad capability")

    if weight >= 3:
        return DifficultyAssessment("hard", 0.9, tuple(reasons))
    if easy and weight == 0:
        return DifficultyAssessment(
            "easy",
            0.25,
            ("likely documentation, configuration, packaging, or Python-layer change",),
        )
    if weight:
        return DifficultyAssessment("medium", 0.58, tuple(reasons))
    if not candidate.body.strip():
        return DifficultyAssessment(
            "medium", 0.55, ("missing issue body prevents a narrow scope estimate",)
        )
    return DifficultyAssessment(
        "medium", 0.5, ("code ownership and change scope require repository inspection",)
    )


def assess_value_risk(
    issue: Mapping[str, Any] | NormalizedIssue,
    relevance: RelevanceAssessment | None = None,
    classification: TypeAssessment | None = None,
    difficulty: DifficultyAssessment | None = None,
    *,
    repo: str | None = None,
) -> ValueRiskAssessment:
    candidate = normalize_issue(issue, repo=repo)
    relevance = relevance or classify_relevance(candidate)
    classification = classification or classify_issue_type(candidate, relevance)
    difficulty = difficulty or assess_difficulty(candidate, classification)
    text = candidate.semantic_text

    value = 0.25 if relevance.relevant else 0.0
    value_reasons: list[str] = []
    engagement = (
        candidate.reactions.get("+1", 0) * 2
        + candidate.reactions.get("heart", 0)
        + candidate.reactions.get("rocket", 0) * 2
        + candidate.comments_count
    )
    if engagement:
        increment = min(math.log1p(engagement) / 8.0, 0.3)
        value += increment
        value_reasons.append("community engagement indicates user impact")
    if SEVERITY_RE.search(text):
        value += 0.2
        value_reasons.append("failure can block or corrupt normal execution")
    if BLOCKER_RE.search(text):
        value += 0.15
        value_reasons.append("issue is described as production-critical or blocking")
    if REPRO_RE.search(text) or "```" in text:
        value += 0.12
        value_reasons.append("reproduction evidence makes the work actionable")
    if (
        classification.issue_type == "feature_gap"
        and NVIDIA_RE.search(text)
        and relevance.relevant
    ):
        value += 0.1
        value_reasons.append("cross-backend parity evidence increases user value")
    if classification.issue_type == "feature_new":
        value += 0.06
        value_reasons.append("new AMD capability has strategic value")
    if not value_reasons:
        value_reasons.append("baseline value for an in-scope AMD/ROCm issue")

    risk = 0.12
    risk_reasons: list[str] = []
    if difficulty.difficulty == "medium":
        risk += 0.18
        risk_reasons.append("scope is not yet localized")
    elif difficulty.difficulty == "hard":
        risk += 0.43
        risk_reasons.append("low-level or distributed work has a wide regression surface")
    if NUMERICAL_RE.search(text):
        risk += 0.12
        risk_reasons.append("numerical behavior requires precision-sensitive validation")
    if BROAD_RE.search(text):
        risk += 0.14
        risk_reasons.append("roadmap/RFC scope is broader than one bounded fix")
    if not (REPRO_RE.search(text) or "```" in text):
        risk += 0.1
        risk_reasons.append("no explicit reproduction evidence was found")
    if not risk_reasons:
        risk_reasons.append("bounded change with no elevated risk signal")

    value = round(_clamp(value), 3)
    risk = round(_clamp(risk), 3)
    priority = round(
        _clamp(0.45 * relevance.score + 0.35 * value + 0.20 * (1.0 - risk)),
        3,
    )
    return ValueRiskAssessment(
        value=value,
        risk=risk,
        priority=priority,
        value_reasons=tuple(value_reasons),
        risk_reasons=tuple(risk_reasons),
    )


def make_decision(
    issue: Mapping[str, Any] | NormalizedIssue,
    relevance: RelevanceAssessment,
    classification: TypeAssessment,
    difficulty: DifficultyAssessment,
    scores: ValueRiskAssessment,
    *,
    repo: str | None = None,
) -> DecisionAssessment:
    candidate = normalize_issue(issue, repo=repo)
    labels = {label.casefold() for label in candidate.labels}
    noise = sorted(labels & NOISE_LABELS)
    if candidate.state != "open":
        return DecisionAssessment("dropped", ("issue is not open",))
    if noise:
        return DecisionAssessment(
            "dropped", ("terminal/noise label: " + ", ".join(noise),)
        )
    if not relevance.relevant:
        return DecisionAssessment("dropped", tuple(relevance.reasons))
    if classification.issue_type == "other":
        return DecisionAssessment(
            "dropped", ("issue lacks an executable bug or feature classification",)
        )
    if difficulty.difficulty == "hard":
        return DecisionAssessment(
            "deferred", ("hard scope requires specialist or human decomposition",)
        )
    if scores.risk >= 0.7:
        return DecisionAssessment(
            "deferred", (f"risk score {scores.risk:.2f} exceeds the automatic gate",)
        )
    if classification.confidence < 0.62:
        return DecisionAssessment(
            "deferred", ("classification confidence is below the acceptance gate",)
        )
    if scores.priority >= 0.5 and scores.value >= 0.3:
        return DecisionAssessment(
            "accepted",
            (
                f"priority {scores.priority:.2f}, value {scores.value:.2f}, "
                f"and risk {scores.risk:.2f} pass deterministic gates",
            ),
        )
    return DecisionAssessment(
        "deferred",
        (
            f"priority/value gate not met (priority={scores.priority:.2f}, "
            f"value={scores.value:.2f})",
        ),
    )


def deterministic_assessment(
    issue: Mapping[str, Any] | NormalizedIssue,
    *,
    repo: str | None = None,
) -> DeterministicAssessment:
    candidate = normalize_issue(issue, repo=repo)
    relevance = classify_relevance(candidate)
    classification = classify_issue_type(candidate, relevance)
    difficulty = assess_difficulty(candidate, classification)
    scores = assess_value_risk(
        candidate, relevance, classification, difficulty
    )
    return DeterministicAssessment(relevance, classification, difficulty, scores)


def score_value(
    issue: Mapping[str, Any] | NormalizedIssue,
    *,
    repo: str | None = None,
) -> float:
    return deterministic_assessment(issue, repo=repo).scores.value


def score_risk(
    issue: Mapping[str, Any] | NormalizedIssue,
    *,
    repo: str | None = None,
) -> float:
    return deterministic_assessment(issue, repo=repo).scores.risk


def _unique_matches(pattern: Pattern[str], text: str) -> list[str]:
    return _unique(match.group(0).strip() for match in pattern.finditer(text or ""))


def _unique(values: Any) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if str(value)))


def _clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, value))
