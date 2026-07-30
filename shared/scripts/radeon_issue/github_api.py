"""GitHub CLI integration without token-bearing URLs or public test traffic."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Sequence

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
PR_URL_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)"
)


class GitHubError(RuntimeError):
    """A local ``gh`` or GitHub operation failed."""


def validate_repo(repo: str) -> str:
    repo = repo.strip()
    if not REPO_RE.fullmatch(repo):
        raise ValueError("repository must be exactly one owner/name")
    return repo


def parse_github_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


@dataclass(slots=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


Runner = Callable[..., subprocess.CompletedProcess[str] | CommandResult]


def run_command(
    argv: Sequence[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 900,
    runner: Runner = subprocess.run,
) -> CommandResult:
    process = runner(
        list(argv),
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return CommandResult(
        int(process.returncode), str(process.stdout or ""), str(process.stderr or "")
    )


class GitHubCLI:
    def __init__(
        self,
        *,
        runner: Runner = subprocess.run,
        env: dict[str, str] | None = None,
    ) -> None:
        self.runner = runner
        self.env = env

    def _run(
        self, argv: Sequence[str], *, cwd: Path | None = None, timeout: int = 900
    ) -> CommandResult:
        return run_command(
            argv, cwd=cwd, env=self.env, timeout=timeout, runner=self.runner
        )

    def auth_user(self) -> str:
        result = self._run(["gh", "api", "user", "--jq", ".login"], timeout=60)
        if result.returncode != 0 or not result.stdout.strip():
            raise GitHubError(
                "GitHub authentication failed; run `radeon-issue configure github`"
            )
        return result.stdout.strip().splitlines()[-1]

    def repository_permissions(self, repo: str) -> dict[str, bool]:
        repo = validate_repo(repo)
        result = self._run(
            [
                "gh",
                "api",
                f"repos/{repo}",
                "--jq",
                "{admin:.permissions.admin,push:.permissions.push,"
                "maintain:.permissions.maintain,triage:.permissions.triage,"
                "pull:.permissions.pull}",
            ],
            timeout=60,
        )
        if result.returncode != 0:
            raise GitHubError(f"cannot inspect repository permissions for {repo}")
        try:
            value = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise GitHubError("repository permission response was not JSON") from error
        if not isinstance(value, dict):
            raise GitHubError("repository permission response was not an object")
        return {
            name: bool(value.get(name))
            for name in ("admin", "push", "maintain", "triage", "pull")
        }

    def get_issue(self, repo: str, number: int, *, enrich: bool = True) -> dict:
        repo = validate_repo(repo)
        if number < 1:
            raise ValueError("issue number must be positive")
        result = self._run(
            [
                "gh",
                "api",
                f"repos/{repo}/issues/{number}",
            ],
            timeout=60,
        )
        if result.returncode != 0:
            raise GitHubError(
                f"GitHub issue fetch failed for {repo}#{number} "
                f"(gh exited {result.returncode})"
            )
        try:
            issue = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise GitHubError("GitHub issue response was not valid JSON") from error
        if not isinstance(issue, dict) or "pull_request" in issue:
            raise GitHubError(f"{repo}#{number} is not an Issue")
        issue["repo"] = repo
        return self.enrich_issue(repo, issue) if enrich else issue

    def collect_open_issues(
        self,
        repo: str,
        *,
        days: int = 7,
        now: datetime | None = None,
    ) -> tuple[list[dict], dict]:
        repo = validate_repo(repo)
        if days < 1:
            raise ValueError("--days must be at least 1")
        end = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        start = end - timedelta(days=days)
        since = start.isoformat().replace("+00:00", "Z")
        result = self._run(
            [
                "gh",
                "api",
                "--paginate",
                "--method",
                "GET",
                f"repos/{repo}/issues",
                "-f",
                "state=open",
                "-f",
                f"since={since}",
                "-f",
                "per_page=100",
                "--jq",
                ".[]",
            ],
            timeout=300,
        )
        if result.returncode != 0:
            raise GitHubError(
                f"GitHub issue collection failed (gh exited {result.returncode})"
            )

        issues: list[dict] = []
        malformed = 0
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(item, dict) or "pull_request" in item:
                continue
            if str(item.get("state", "")).casefold() != "open":
                continue
            try:
                created = parse_github_time(str(item["created_at"]))
            except (KeyError, ValueError):
                malformed += 1
                continue
            if start <= created <= end:
                item["repo"] = repo
                issues.append(item)

        issues.sort(key=lambda item: (item.get("created_at", ""), item.get("number", 0)))
        manifest = {
            "schema_version": "radeon-scan-manifest.v1",
            "repo": repo,
            "window_kind": "created_at",
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "days": days,
            "issues": len(issues),
            "malformed_records": malformed,
            "complete": True,
        }
        return issues, manifest

    def enrich_issue(self, repo: str, issue: dict) -> dict:
        """Attach comments, timeline events, and linked-PR title/state evidence.

        Enrichment errors are recorded on the issue instead of aborting the
        repository review, preserving an honest completeness trail.
        """
        validate_repo(repo)
        try:
            number = int(issue["number"])
        except (KeyError, TypeError, ValueError) as error:
            raise GitHubError("cannot enrich an issue without a number") from error
        result = dict(issue)
        errors: list[str] = []

        comments_result = self._run(
            [
                "gh",
                "api",
                "--paginate",
                f"repos/{repo}/issues/{number}/comments",
                "--jq",
                ".[]",
            ],
            timeout=180,
        )
        comments: list[dict] = []
        if comments_result.returncode == 0:
            comments = self._json_objects(comments_result.stdout)
        else:
            errors.append(f"comments collection exited {comments_result.returncode}")
        result["comments"] = comments

        timeline_result = self._run(
            [
                "gh",
                "api",
                "--paginate",
                "-H",
                "Accept: application/vnd.github+json",
                f"repos/{repo}/issues/{number}/timeline",
                "--jq",
                ".[]",
            ],
            timeout=180,
        )
        timeline: list[dict] = []
        if timeline_result.returncode == 0:
            timeline = self._json_objects(timeline_result.stdout)
        else:
            errors.append(f"timeline collection exited {timeline_result.returncode}")
        result["timeline"] = timeline

        linked = self._linked_pr_refs(repo, result, comments, timeline)
        pull_requests: list[dict] = []
        for linked_repo, pull_number in linked[:20]:
            pr_result = self._run(
                [
                    "gh",
                    "api",
                    f"repos/{linked_repo}/pulls/{pull_number}",
                    "--jq",
                    "{number,title,state,merged_at,html_url}",
                ],
                timeout=60,
            )
            if pr_result.returncode != 0:
                errors.append(
                    f"linked PR {linked_repo}#{pull_number} exited "
                    f"{pr_result.returncode}"
                )
                continue
            values = self._json_objects(pr_result.stdout)
            if values:
                pr = values[-1]
                pr["repo"] = linked_repo
                pull_requests.append(pr)
        result["linked_pull_requests"] = pull_requests
        result["enrichment"] = {
            "complete": not errors,
            "comments": len(comments),
            "timeline_events": len(timeline),
            "linked_pull_requests": len(pull_requests),
            "errors": errors,
        }
        return result

    @staticmethod
    def _json_objects(text: str) -> list[dict]:
        values: list[dict] = []
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                values.append(value)
        return values

    @staticmethod
    def _linked_pr_refs(
        repo: str,
        issue: dict,
        comments: list[dict],
        timeline: list[dict],
    ) -> list[tuple[str, int]]:
        refs: list[tuple[str, int]] = []
        texts = [str(issue.get("body") or "")]
        texts.extend(str(comment.get("body") or "") for comment in comments)
        for text in texts:
            for match in PR_URL_RE.finditer(text):
                refs.append((match.group(1), int(match.group(2))))
            for number in re.findall(r"(?<!\w)#(\d+)\b", text):
                refs.append((repo, int(number)))
        for event in timeline:
            source = event.get("source") or {}
            linked_issue = (
                source.get("issue") if isinstance(source, dict) else None
            ) or {}
            if isinstance(linked_issue, dict) and linked_issue.get("pull_request"):
                try:
                    refs.append((repo, int(linked_issue["number"])))
                except (KeyError, TypeError, ValueError):
                    pass
        return list(dict.fromkeys(refs))

    def clone(self, repo: str, destination: Path) -> Path:
        validate_repo(repo)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if (destination / ".git").is_dir():
            return destination
        result = self._run(
            [
                "gh",
                "repo",
                "clone",
                repo,
                str(destination),
                "--",
                "--depth=1",
            ],
            timeout=1200,
        )
        if result.returncode != 0:
            raise GitHubError(f"gh repo clone failed (exit {result.returncode})")
        return destination

    def default_branch(self, repo: str) -> str:
        result = self._run(
            ["gh", "repo", "view", repo, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"],
            timeout=60,
        )
        if result.returncode != 0 or not result.stdout.strip():
            raise GitHubError("could not determine the upstream default branch")
        return result.stdout.strip()

    def ensure_fork(self, repo: str, owner: str) -> str:
        name = repo.split("/", 1)[1]
        fork = f"{owner}/{name}"
        probe = self._run(["gh", "repo", "view", fork, "--json", "name"], timeout=60)
        if probe.returncode == 0:
            return fork
        created = self._run(
            ["gh", "repo", "fork", repo, "--clone=false", "--remote=false"],
            timeout=300,
        )
        if created.returncode != 0:
            raise GitHubError("could not create the authenticated user's fork")
        return fork

    def open_draft_pr(
        self,
        *,
        repo: str,
        checkout: Path,
        branch: str,
        base: str,
        owner: str,
        title: str,
        body_file: Path,
    ) -> str:
        result = self._run(
            [
                "gh",
                "pr",
                "create",
                "--repo",
                repo,
                "--head",
                f"{owner}:{branch}",
                "--base",
                base,
                "--draft",
                "--title",
                title,
                "--body-file",
                str(body_file),
            ],
            cwd=checkout,
            timeout=180,
        )
        if result.returncode != 0:
            raise GitHubError(f"Draft PR creation failed (exit {result.returncode})")
        url = next(
            (line.strip() for line in result.stdout.splitlines() if line.startswith("http")),
            "",
        )
        if not url:
            raise GitHubError("gh reported success but returned no PR URL")
        return url
