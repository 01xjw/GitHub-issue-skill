"""Normalize GitHub-shaped dictionaries without depending on a GitHub adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .models import NormalizedIssue

REACTION_KEYS = (
    "+1",
    "-1",
    "laugh",
    "hooray",
    "confused",
    "heart",
    "rocket",
    "eyes",
)


def normalize_issue(
    issue: Mapping[str, Any] | NormalizedIssue,
    *,
    repo: str | None = None,
) -> NormalizedIssue:
    """Return a deterministic issue snapshot suitable for review.

    The function intentionally accepts ordinary mappings so callers can inject
    any GitHub implementation.  It neither imports nor reaches ``github_api``.
    """

    if isinstance(issue, NormalizedIssue):
        if repo is not None and repo != issue.repo:
            raise ValueError("injected repository does not match normalized issue")
        return issue
    if not isinstance(issue, Mapping):
        raise TypeError("issue must be a mapping")
    if "pull_request" in issue:
        raise ValueError("pull requests are not reviewable issue records")

    repository = str(repo or issue.get("repo") or "").strip()
    if not repository or "/" not in repository:
        raise ValueError("issue repository must be owner/name")
    number = _required_positive_int(issue.get("number"), "issue number")

    labels = tuple(
        dict.fromkeys(
            label
            for label in (_label_name(item) for item in issue.get("labels") or ())
            if label
        )
    )
    comments = tuple(
        body
        for body in (
            _text(item.get("body")) if isinstance(item, Mapping) else ""
            for item in issue.get("comments_data") or issue.get("comment_records") or ()
        )
        if body
    )
    # Some injected collectors use ``comments`` for expanded records while the
    # REST issue shape uses it as an integer count.
    raw_comments = issue.get("comments")
    if isinstance(raw_comments, (list, tuple)):
        comments = tuple(
            body
            for body in (
                _text(item.get("body")) if isinstance(item, Mapping) else ""
                for item in raw_comments
            )
            if body
        )
        comments_count = len(raw_comments)
    else:
        comments_count = _nonnegative_int(raw_comments, default=len(comments))

    reactions_raw = issue.get("reactions")
    reactions_map = reactions_raw if isinstance(reactions_raw, Mapping) else {}
    reactions = {
        key: _nonnegative_int(reactions_map.get(key), default=0)
        for key in REACTION_KEYS
    }
    raw_pull_requests = issue.get("linked_pull_requests") or ()
    linked_pull_requests = tuple(
        dict(value)
        for value in raw_pull_requests
        if isinstance(value, Mapping)
    )
    raw_timeline = issue.get("timeline") or ()
    timeline_count = len(raw_timeline) if isinstance(raw_timeline, (list, tuple)) else 0

    user = issue.get("user")
    author = ""
    if isinstance(user, Mapping):
        author = _text(user.get("login"))
    if not author:
        raw_author = issue.get("author")
        author = (
            _text(raw_author.get("login"))
            if isinstance(raw_author, Mapping)
            else _text(raw_author)
        )

    return NormalizedIssue(
        repo=repository,
        number=number,
        title=_text(issue.get("title")),
        body=_text(issue.get("body")),
        url=_text(issue.get("html_url") or issue.get("url")),
        state=_text(issue.get("state") or "open").casefold(),
        author=author or "unknown",
        created_at=_text(issue.get("created_at")),
        updated_at=_text(issue.get("updated_at")),
        labels=labels,
        comments_count=comments_count,
        reactions=reactions,
        comments=comments,
        linked_pull_requests=linked_pull_requests,
        timeline_count=timeline_count,
    )


def _label_name(value: Any) -> str:
    if isinstance(value, Mapping):
        return _text(value.get("name")).strip()
    return _text(value).strip()


def _required_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive integer") from error
    if parsed < 1:
        raise ValueError(f"{name} must be a positive integer")
    return parsed


def _nonnegative_int(value: Any, *, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(parsed, 0)


def _text(value: Any) -> str:
    return "" if value is None else str(value)
