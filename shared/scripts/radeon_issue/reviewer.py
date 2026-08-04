"""Repository-independent Reviewer orchestration.

``Reviewer`` receives a GitHub-like object rather than constructing one.  The
only required collection method is ``collect_open_issues(repo, *, days=...)``;
its return value may be either an issue list or ``(issues, manifest)``.
"""

from __future__ import annotations

import inspect
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .screening import (
    DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    REVIEW_REPORT_SCHEMA,
    ClassificationAssessment,
    ReviewRecord,
    TypeAssessment,
    assess_difficulty,
    assess_value_risk,
    deterministic_assessment,
    make_decision,
    normalize_issue,
    select_classification,
    validate_review_record,
    validate_review_report,
)
from .reports import render_markdown_report
from .contracts import validate_contract
from .review_scope import ReviewTargetScope, issue_in_review_scope
from .state import RunState, atomic_write_json, atomic_write_text, read_json

Clock = Callable[[], datetime]


class Reviewer:
    """Collect and review issues while isolating each repository's failures."""

    def __init__(
        self,
        github: Any | None,
        *,
        llm_client: Any | None = None,
        llm_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE_THRESHOLD,
        clock: Clock | None = None,
    ) -> None:
        if not 0.0 <= llm_confidence_threshold <= 1.0:
            raise ValueError("LLM confidence threshold must be between 0 and 1")
        self.github = github
        self.llm_client = llm_client
        self.llm_confidence_threshold = llm_confidence_threshold
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def review_issue(
        self,
        issue: Mapping[str, Any],
        *,
        repo: str | None = None,
        reviewed_at: str | None = None,
    ) -> dict[str, Any]:
        candidate = normalize_issue(issue, repo=repo)
        deterministic = deterministic_assessment(candidate)
        classification = select_classification(
            candidate,
            deterministic.classification,
            deterministic.relevance,
            llm_client=self.llm_client,
            threshold=self.llm_confidence_threshold,
        )
        selected_type = _selected_type(classification)
        difficulty = assess_difficulty(candidate, selected_type)
        scores = assess_value_risk(
            candidate,
            deterministic.relevance,
            selected_type,
            difficulty,
        )
        decision = make_decision(
            candidate,
            deterministic.relevance,
            selected_type,
            difficulty,
            scores,
        )
        record = ReviewRecord(
            record_id=f"{candidate.repo}#{candidate.number}",
            reviewed_at=reviewed_at or _iso(self.clock()),
            issue=candidate,
            relevance=deterministic.relevance,
            classification=classification,
            difficulty=difficulty,
            scores=scores,
            decision=decision,
        ).to_dict()
        validate_review_record(record)
        return record

    def review_repositories(
        self,
        repos: Sequence[str] | Iterable[str] | str,
        *,
        days: int = 7,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if self.github is None:
            raise ValueError("a GitHub collector is required for repository review")
        if days < 1:
            raise ValueError("days must be at least 1")
        requested = _repositories(repos)
        generated_at = _iso(self.clock())
        records: list[dict[str, Any]] = []
        repository_results: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []

        for repo in requested:
            repo_errors: list[dict[str, Any]] = []
            try:
                issues, manifest = self._collect(repo, days=days, now=now)
            except Exception as error:
                failure = _error("repository", repo, error)
                errors.append(failure)
                repository_results.append(
                    {
                        "repo": repo,
                        "complete": False,
                        "collected": 0,
                        "reviewed": 0,
                        "manifest": None,
                        "errors": [failure],
                    }
                )
                continue

            manifest_complete = bool(manifest.get("complete", True))
            if not manifest_complete:
                incomplete = {
                    "scope": "repository",
                    "repo": repo,
                    "type": "IncompleteCollection",
                    "message": "collector manifest reports incomplete data",
                }
                repo_errors.append(incomplete)
                errors.append(incomplete)

            reviewed = 0
            for raw_issue in sorted(issues, key=_issue_sort_key):
                try:
                    record = self.review_issue(
                        raw_issue, repo=repo, reviewed_at=generated_at
                    )
                except Exception as error:
                    issue_error = _error(
                        "issue",
                        repo,
                        error,
                        issue_number=_possible_issue_number(raw_issue),
                    )
                    repo_errors.append(issue_error)
                    errors.append(issue_error)
                    continue
                records.append(record)
                reviewed += 1

            complete = manifest_complete and not repo_errors and reviewed == len(issues)
            repository_results.append(
                {
                    "repo": repo,
                    "complete": complete,
                    "collected": len(issues),
                    "reviewed": reviewed,
                    "manifest": _json_safe(manifest),
                    "errors": repo_errors,
                }
            )

        report = _build_report(
            generated_at=generated_at,
            requested=requested,
            repositories=repository_results,
            records=records,
            errors=errors,
        )
        validate_review_report(report)
        return report

    def review(
        self,
        repos: Sequence[str] | Iterable[str] | str,
        *,
        days: int = 7,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Alias for callers that treat Reviewer as one operation."""

        return self.review_repositories(repos, days=days, now=now)

    def _collect(
        self,
        repo: str,
        *,
        days: int,
        now: datetime | None,
    ) -> tuple[list[Mapping[str, Any]], dict[str, Any]]:
        method = getattr(self.github, "collect_open_issues", None)
        if not callable(method):
            method = getattr(self.github, "collect_issues", None)
        if not callable(method):
            raise TypeError(
                "injected GitHub object must expose collect_open_issues or collect_issues"
            )

        kwargs: dict[str, Any] = {"days": days}
        if now is not None and _accepts_keyword(method, "now"):
            kwargs["now"] = now
        result = method(repo, **kwargs)
        if isinstance(result, tuple) and len(result) == 2:
            raw_issues, raw_manifest = result
        elif isinstance(result, Mapping) and "issues" in result:
            raw_issues = result["issues"]
            raw_manifest = result.get("manifest") or {}
        else:
            raw_issues, raw_manifest = result, {}
        if not isinstance(raw_issues, (list, tuple)):
            raise TypeError("GitHub collector must return an issue list")
        if not isinstance(raw_manifest, Mapping):
            raise TypeError("GitHub collector manifest must be an object")
        issues: list[Mapping[str, Any]] = []
        for item in raw_issues:
            if not isinstance(item, Mapping):
                raise TypeError("every collected issue must be an object")
            issues.append(item)
        manifest = dict(raw_manifest)
        manifest.setdefault("repo", repo)
        manifest.setdefault("issues", len(issues))
        manifest.setdefault("complete", True)
        return issues, manifest


class ReviewerPipeline:
    """Mode-aware, resumable Reviewer workflow backed by :class:`RunState`.

    Collection, semantic classification, and presentation are deliberately
    separate phases so a partial GitHub failure never discards completed work
    and the user can inspect or resume at every boundary.
    """

    def __init__(
        self,
        state: RunState,
        github: Any,
        *,
        repos: Sequence[str] | Iterable[str],
        days: int = 7,
        target_scope: ReviewTargetScope | None = None,
        llm_client: Any | None = None,
        llm_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE_THRESHOLD,
        clock: Clock | None = None,
    ) -> None:
        if state.mode != "reviewer":
            raise ValueError("ReviewerPipeline requires a reviewer-mode RunState")
        self.state = state
        self.github = github
        self.repos = _repositories(repos)
        self.days = days
        self.target_scope = target_scope
        self.reviewer = Reviewer(
            None,
            llm_client=llm_client,
            llm_confidence_threshold=llm_confidence_threshold,
            clock=clock,
        )
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def run(
        self,
        *,
        from_phase: str | None = None,
        stop_after: str | None = None,
    ) -> RunState:
        if from_phase:
            self.state.rewind(from_phase)
        start = self.state.next_phase(from_phase)
        if start is None:
            return self.state
        phase_names = self.state.phase_names
        for phase in phase_names[phase_names.index(start) :]:
            self._run_phase(phase)
            if phase == stop_after:
                break
        return self.state

    def _run_phase(self, phase: str) -> None:
        self.state.phase_start(phase)
        try:
            outputs, metrics = getattr(self, f"phase_{phase}")()
        except Exception as error:
            self.state.phase_finish(
                phase, status="failed", error=f"{type(error).__name__}: {error}"
            )
            raise
        self.state.phase_finish(
            phase, status="done", outputs=outputs, metrics=metrics
        )

    def phase_collect(self) -> tuple[dict[str, Any], dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        repositories: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        collector = Reviewer(self.github)
        for repo in self.repos:
            try:
                collected, manifest = collector._collect(
                    repo, days=self.days, now=None
                )
            except Exception as error:
                failure = _error("repository", repo, error)
                errors.append(failure)
                repositories.append(
                    {
                        "repo": repo,
                        "complete": False,
                        "discovered": 0,
                        "collected": 0,
                        "scope_skipped": 0,
                        "manifest": None,
                        "errors": [failure],
                    }
                )
                continue

            enriched: list[dict[str, Any]] = []
            repo_skipped: list[dict[str, Any]] = []
            repo_errors: list[dict[str, Any]] = []
            for issue in collected:
                value = dict(issue)
                if self.target_scope is not None:
                    scope_decision = issue_in_review_scope(
                        value,
                        self.target_scope,
                    )
                    if not scope_decision.keep:
                        skipped_item = {
                            "repo": repo,
                            "number": _possible_issue_number(value),
                            "title": str(value.get("title") or ""),
                            "url": str(
                                value.get("html_url") or value.get("url") or ""
                            ),
                            "scope": scope_decision.to_dict(),
                        }
                        repo_skipped.append(skipped_item)
                        skipped.append(skipped_item)
                        continue
                enrich = getattr(self.github, "enrich_issue", None)
                if callable(enrich):
                    try:
                        result = enrich(repo, value)
                        if isinstance(result, Mapping):
                            value = dict(result)
                            enrichment = value.get("enrichment")
                            if isinstance(enrichment, Mapping) and not enrichment.get(
                                "complete", True
                            ):
                                for message in enrichment.get("errors") or [
                                    "issue enrichment is incomplete"
                                ]:
                                    failure = {
                                        "scope": "issue",
                                        "repo": repo,
                                        "issue_number": _possible_issue_number(value),
                                        "type": "IncompleteEnrichment",
                                        "message": str(message)[:500],
                                    }
                                    repo_errors.append(failure)
                                    errors.append(failure)
                    except Exception as error:
                        failure = _error(
                            "issue",
                            repo,
                            error,
                            issue_number=_possible_issue_number(value),
                        )
                        repo_errors.append(failure)
                        errors.append(failure)
                enriched.append(value)
            issues.extend(enriched)
            complete = bool(manifest.get("complete", True)) and not repo_errors
            repositories.append(
                {
                    "repo": repo,
                    "complete": complete,
                    "discovered": len(collected),
                    "collected": len(enriched),
                    "scope_skipped": len(repo_skipped),
                    "manifest": _json_safe(manifest),
                    "errors": repo_errors,
                }
            )

        payload = {
            "schema_version": "review-collection.v1",
            "generated_at": _iso(self.clock()),
            "repositories_requested": self.repos,
            "target_scope": (
                self.target_scope.to_dict() if self.target_scope is not None else None
            ),
            "repositories": repositories,
            "issues": issues,
            "skipped": skipped,
            "errors": errors,
        }
        validate_contract(payload)
        destination = self.state.phase_dir("collect") / "collection.v1.json"
        atomic_write_json(destination, payload)
        self.state.record_artifact("review_collection", destination)
        return (
            {"collection": str(destination)},
            {
                "repositories": len(self.repos),
                "discovered": sum(
                    int(item.get("discovered") or 0) for item in repositories
                ),
                "issues": len(issues),
                "scope_skipped": len(skipped),
                "errors": len(errors),
            },
        )

    def phase_classify(self) -> tuple[dict[str, Any], dict[str, Any]]:
        collection_path = self._artifact("review_collection")
        collection = read_json(collection_path)
        generated_at = _iso(self.clock())
        records: list[dict[str, Any]] = []
        errors = list(collection.get("errors") or [])
        reviewed_by_repo: Counter[str] = Counter()
        issue_errors_by_repo: dict[str, list[dict[str, Any]]] = {}

        for issue in collection.get("issues") or []:
            repo = str(issue.get("repo") or "")
            try:
                record = self.reviewer.review_issue(
                    issue, repo=repo, reviewed_at=generated_at
                )
            except Exception as error:
                failure = _error(
                    "issue",
                    repo,
                    error,
                    issue_number=_possible_issue_number(issue),
                )
                errors.append(failure)
                issue_errors_by_repo.setdefault(repo, []).append(failure)
                continue
            records.append(record)
            reviewed_by_repo[repo] += 1

        repositories: list[dict[str, Any]] = []
        for source in collection.get("repositories") or []:
            repo = str(source["repo"])
            repo_errors = [
                *(source.get("errors") or []),
                *issue_errors_by_repo.get(repo, []),
            ]
            collected = int(source.get("collected") or 0)
            reviewed = reviewed_by_repo[repo]
            repositories.append(
                {
                    "repo": repo,
                    "complete": bool(source.get("complete"))
                    and not repo_errors
                    and reviewed == collected,
                    "discovered": int(source.get("discovered") or collected),
                    "collected": collected,
                    "reviewed": reviewed,
                    "scope_skipped": int(source.get("scope_skipped") or 0),
                    "manifest": source.get("manifest"),
                    "errors": repo_errors,
                }
            )

        report = _build_report(
            generated_at=generated_at,
            requested=self.repos,
            repositories=repositories,
            records=records,
            errors=errors,
            target_scope=collection.get("target_scope"),
            skipped=list(collection.get("skipped") or []),
        )
        validate_review_report(report)
        validate_contract(report)
        destination = self.state.phase_dir("classify") / "review-report.v1.json"
        atomic_write_json(destination, report)
        self.state.record_artifact("review_report", destination)
        return (
            {"review_report": str(destination)},
            {
                "records": len(records),
                "accepted": report["summary"]["decisions"]["accepted"],
                "deferred": report["summary"]["decisions"]["deferred"],
                "dropped": report["summary"]["decisions"]["dropped"],
            },
        )

    def phase_report(self) -> tuple[dict[str, Any], dict[str, Any]]:
        report = read_json(self._artifact("review_report"))
        json_destination = self.state.path / "report" / "review-report.v1.json"
        markdown_destination = self.state.path / "report" / "review-report.md"
        atomic_write_json(json_destination, report)
        atomic_write_text(
            markdown_destination, render_markdown_report(report), mode=0o600
        )
        self.state.record_artifact("review_report_json", json_destination)
        self.state.record_artifact("review_report_markdown", markdown_destination)
        self.state.set_value(
            "canvas_request",
            {
                "schema_version": "review-canvas-request.v1",
                "source": str(json_destination),
                "renderer": "cursor",
                "fallback": str(markdown_destination),
                "target_scope": report.get("target_scope"),
            },
        )
        return (
            {
                "json": str(json_destination),
                "markdown": str(markdown_destination),
            },
            {
                "records": int(report["summary"]["total"]),
                "complete": bool(report["completeness"]["complete"]),
                "scope_skipped": int(
                    report["completeness"].get("issues_scope_skipped") or 0
                ),
            },
        )

    def _artifact(self, name: str) -> Path:
        value = (self.state.data.get("artifacts") or {}).get(name)
        if not value:
            raise ValueError(f"required reviewer artifact is missing: {name}")
        return Path(str(value))


def review_issue(
    issue: Mapping[str, Any],
    *,
    repo: str | None = None,
    llm_client: Any | None = None,
    llm_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    reviewed_at: str | None = None,
) -> dict[str, Any]:
    """Review one issue without requiring a GitHub collector."""

    return Reviewer(
        None,
        llm_client=llm_client,
        llm_confidence_threshold=llm_confidence_threshold,
    ).review_issue(issue, repo=repo, reviewed_at=reviewed_at)


def review_repositories(
    github: Any,
    repos: Sequence[str] | Iterable[str] | str,
    *,
    days: int = 7,
    now: datetime | None = None,
    llm_client: Any | None = None,
    llm_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    clock: Clock | None = None,
) -> dict[str, Any]:
    """Functional facade around :class:`Reviewer`."""

    return Reviewer(
        github,
        llm_client=llm_client,
        llm_confidence_threshold=llm_confidence_threshold,
        clock=clock,
    ).review_repositories(repos, days=days, now=now)


def _selected_type(classification: ClassificationAssessment) -> TypeAssessment:
    return TypeAssessment(
        issue_type=classification.issue_type,
        confidence=classification.confidence,
        reasons=classification.reasons,
        evidence=classification.evidence,
    )


def _build_report(
    *,
    generated_at: str,
    requested: list[str],
    repositories: list[dict[str, Any]],
    records: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    target_scope: Any = None,
    skipped: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    decisions = Counter(record["decision"]["status"] for record in records)
    types = Counter(record["classification"]["type"] for record in records)
    difficulties = Counter(record["difficulty"]["level"] for record in records)
    complete_count = sum(bool(item["complete"]) for item in repositories)
    collected = sum(int(item["collected"]) for item in repositories)
    discovered = sum(
        int(item.get("discovered") or item["collected"]) for item in repositories
    )
    scope_skipped = sum(
        int(item.get("scope_skipped") or 0) for item in repositories
    )
    return {
        "schema_version": REVIEW_REPORT_SCHEMA,
        "generated_at": generated_at,
        "target_scope": target_scope,
        "repositories": repositories,
        "records": records,
        "skipped": list(skipped or []),
        "summary": {
            "total": len(records),
            "decisions": {
                name: decisions[name]
                for name in ("accepted", "deferred", "dropped")
            },
            "types": {
                name: types[name]
                for name in ("bug", "feature_gap", "feature_new", "other")
            },
            "difficulties": {
                name: difficulties[name] for name in ("easy", "medium", "hard")
            },
        },
        "completeness": {
            "complete": complete_count == len(requested),
            "repositories_requested": len(requested),
            "repositories_complete": complete_count,
            "repositories_failed": len(requested) - complete_count,
            "issues_discovered": discovered,
            "issues_scope_skipped": scope_skipped,
            "issues_collected": collected,
            "issues_reviewed": len(records),
        },
        "errors": errors,
    }


def _repositories(repos: Sequence[str] | Iterable[str] | str) -> list[str]:
    values = [repos] if isinstance(repos, str) else list(repos)
    cleaned = [str(repo).strip() for repo in values]
    if any(not repo or "/" not in repo for repo in cleaned):
        raise ValueError("every repository must be owner/name")
    return list(dict.fromkeys(cleaned))


def _accepts_keyword(method: Callable[..., Any], name: str) -> bool:
    try:
        parameters = inspect.signature(method).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == name
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _error(
    scope: str,
    repo: str,
    error: Exception,
    *,
    issue_number: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "scope": scope,
        "repo": repo,
        "type": type(error).__name__,
        "message": str(error)[:500] or type(error).__name__,
    }
    if issue_number is not None:
        payload["issue_number"] = issue_number
    return payload


def _possible_issue_number(issue: Any) -> int | None:
    if not isinstance(issue, Mapping):
        return None
    try:
        value = int(issue.get("number"))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _issue_sort_key(issue: Mapping[str, Any]) -> tuple[str, int]:
    created = str(issue.get("created_at") or "")
    return created, _possible_issue_number(issue) or 0


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
