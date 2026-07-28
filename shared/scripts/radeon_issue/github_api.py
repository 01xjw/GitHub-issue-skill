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
