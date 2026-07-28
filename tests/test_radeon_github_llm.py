from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.github_api import CommandResult, GitHubCLI  # noqa: E402
from radeon_issue.llm import RoleClient  # noqa: E402


class GitHubAndLLMTests(unittest.TestCase):
    def test_created_at_window_excludes_old_updated_issue_and_pr(self) -> None:
        records = [
            {
                "number": 1,
                "state": "open",
                "created_at": "2026-07-25T00:00:00Z",
                "updated_at": "2026-07-28T00:00:00Z",
                "title": "new",
            },
            {
                "number": 2,
                "state": "open",
                "created_at": "2026-07-01T00:00:00Z",
                "updated_at": "2026-07-28T00:00:00Z",
                "title": "old but active",
            },
            {
                "number": 3,
                "state": "open",
                "created_at": "2026-07-26T00:00:00Z",
                "pull_request": {},
                "title": "PR",
            },
        ]

        def runner(*_args, **_kwargs):
            return CommandResult(
                0, "\n".join(json.dumps(record) for record in records), ""
            )

        client = GitHubCLI(runner=runner)
        issues, manifest = client.collect_open_issues(
            "owner/repo",
            days=7,
            now=datetime(2026, 7, 28, tzinfo=timezone.utc),
        )
        self.assertEqual([1], [issue["number"] for issue in issues])
        self.assertEqual("created_at", manifest["window_kind"])
        self.assertEqual(1, manifest["issues"])

    def test_clone_uses_authenticated_gh_without_token_url(self) -> None:
        captured = {}

        def runner(argv, **_kwargs):
            captured["argv"] = argv
            return CommandResult(0, "", "")

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        destination = Path(temp.name) / "checkout"
        GitHubCLI(runner=runner).clone("owner/repo", destination)
        self.assertEqual(
            ["gh", "repo", "clone", "owner/repo", str(destination), "--"],
            captured["argv"][:-1],
        )
        self.assertNotIn("token", " ".join(captured["argv"]).casefold())

    def test_llm_trace_has_no_api_key(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        captured = {}

        def transport(url, headers, body, timeout):
            captured.update(
                {"url": url, "headers": headers, "body": body, "timeout": timeout}
            )
            return json.dumps(
                {"choices": [{"message": {"content": '{"answer":"ok"}'}}]}
            ).encode()

        client = RoleClient(
            role="validate",
            endpoint="https://validate.example/v1",
            model="judge",
            family="other",
            api_key="top-secret",
            trace_dir=Path(temp.name),
            transport=transport,
        )
        self.assertEqual({"answer": "ok"}, client.call_json(system="s", user="u"))
        self.assertEqual("Bearer top-secret", captured["headers"]["Authorization"])
        traces = list(Path(temp.name).glob("*.json"))
        self.assertEqual(1, len(traces))
        self.assertNotIn("top-secret", traces[0].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
