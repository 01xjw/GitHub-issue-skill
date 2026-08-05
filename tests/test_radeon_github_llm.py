from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.github_api import CommandResult, GitHubCLI  # noqa: E402
from radeon_issue.llm import OpenCodeRoleClient, RoleClient  # noqa: E402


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

    def test_opencode_role_client_parses_streamed_json_events(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        class Process:
            returncode = 0

            def __init__(self):
                self.input = None

            def communicate(self, input=None, timeout=None):
                self.input = input
                output = "\n".join(
                    [
                        json.dumps(
                            {
                                "type": "text",
                                "sessionID": "session-1",
                                "part": {"text": '{"answer":"ok"}'},
                            }
                        ),
                        json.dumps(
                            {
                                "type": "step_finish",
                                "sessionID": "session-1",
                                "part": {"tokens": {"input": 10, "output": 3}},
                            }
                        ),
                    ]
                )
                return output, ""

            def kill(self):
                return None

        client = OpenCodeRoleClient(
            role="validate",
            model="deepseek/reasoner",
            family="deepseek",
            trace_dir=Path(temp.name),
        )
        process = Process()
        with mock.patch("radeon_issue.llm.shutil.which", return_value="/usr/bin/opencode"):
            with mock.patch(
                "radeon_issue.llm.subprocess.Popen", return_value=process
            ) as popen:
                self.assertEqual(
                    {"answer": "ok"}, client.call_json(system="review", user="evidence")
                )
        command = popen.call_args.args[0]
        self.assertNotIn("evidence", command)
        self.assertIn("REQUEST:\nevidence", process.input)
        self.assertIs(subprocess.PIPE, popen.call_args.kwargs["stdin"])
        trace = next(Path(temp.name).glob("*.json"))
        payload = json.loads(trace.read_text(encoding="utf-8"))
        self.assertEqual("opencode", payload["backend"])
        self.assertEqual("session-1", payload["session_id"])


if __name__ == "__main__":
    unittest.main()
