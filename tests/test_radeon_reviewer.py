from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.reports import (  # noqa: E402
    render_json_report,
    render_markdown_report,
    write_reports,
)
from radeon_issue.reviewer import Reviewer, review_issue  # noqa: E402
from radeon_issue.screening import validate_review_report  # noqa: E402

FIXED_TIME = datetime(2026, 7, 29, 8, 0, tzinfo=timezone.utc)


def issue(
    number: int,
    title: str,
    body: str,
    *,
    labels: list[str] | None = None,
) -> dict:
    return {
        "number": number,
        "title": title,
        "body": body,
        "html_url": f"https://github.com/example/repo/issues/{number}",
        "state": "open",
        "user": {"login": "reporter"},
        "created_at": "2026-07-28T00:00:00Z",
        "updated_at": "2026-07-29T00:00:00Z",
        "labels": [{"name": label} for label in labels or []],
        "comments": 2,
        "reactions": {"+1": 3, "heart": 1},
    }


class FakeLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls = 0

    def call_json(self, *, system: str, user: str) -> dict:
        self.calls += 1
        self.system = system
        self.user = user
        return self.payload


class ReviewerClassificationTests(unittest.TestCase):
    def review(self, raw: dict, repo: str = "example/repo") -> dict:
        return review_issue(
            raw,
            repo=repo,
            reviewed_at="2026-07-29T08:00:00+00:00",
        )

    def test_deterministic_type_taxonomy_and_relevance(self) -> None:
        cases = (
            (
                issue(
                    1,
                    "[Bug] ROCm Python import fails",
                    "Steps to reproduce show ModuleNotFoundError on Radeon.",
                    labels=["bug"],
                ),
                "bug",
            ),
            (
                issue(
                    2,
                    "ROCm backend is unsupported for an existing CUDA operator",
                    "The operator works on CUDA but is not supported on AMD.",
                ),
                "feature_gap",
            ),
            (
                issue(
                    3,
                    "[RFC] Add support for a new model on ROCm",
                    "This proposal introduces initial AMD support.",
                    labels=["enhancement"],
                ),
                "feature_new",
            ),
            (
                issue(4, "ROCm behavior question", "Please clarify expected behavior."),
                "other",
            ),
        )
        for raw, expected in cases:
            with self.subTest(expected=expected):
                record = self.review(raw)
                self.assertTrue(record["relevance"]["relevant"])
                self.assertEqual(expected, record["classification"]["type"])

        unrelated = self.review(
            issue(5, "CUDA crash on H100", "NVIDIA-only failure in an SM90 kernel.")
        )
        self.assertFalse(unrelated["relevance"]["relevant"])
        self.assertEqual("other", unrelated["classification"]["type"])
        self.assertEqual("dropped", unrelated["decision"]["status"])

    def test_difficulty_value_risk_and_decision_are_deterministic(self) -> None:
        easy = self.review(
            issue(
                6,
                "ROCm Python import fails",
                "Steps to reproduce:\n```python\nimport package\n```\nModule not found.",
                labels=["bug"],
            )
        )
        self.assertEqual("easy", easy["difficulty"]["level"])
        self.assertEqual("accepted", easy["decision"]["status"])
        self.assertGreater(easy["scores"]["value"], easy["scores"]["risk"])

        hard = self.review(
            issue(
                7,
                "ROCm LLVM compiler codegen regression",
                "The GPU compiler emits wrong assembly for this kernel.",
                labels=["bug"],
            )
        )
        self.assertEqual("hard", hard["difficulty"]["level"])
        self.assertEqual("deferred", hard["decision"]["status"])
        self.assertGreater(hard["scores"]["risk"], easy["scores"]["risk"])

    def test_ungrounded_llm_quote_falls_back_to_deterministic(self) -> None:
        raw = issue(
            8,
            "ROCm behavior needs triage",
            "The AMD result differs for this operator.",
        )
        client = FakeLLM(
            {
                "issue_type": "bug",
                "confidence": 0.99,
                "reason": "model guess",
                "evidence_quote": "segfault in graph capture",
            }
        )
        record = review_issue(
            raw,
            repo="example/repo",
            llm_client=client,
            reviewed_at="2026-07-29T08:00:00+00:00",
        )
        self.assertEqual(1, client.calls)
        self.assertEqual("deterministic", record["classification"]["source"])
        self.assertEqual("other", record["classification"]["type"])
        self.assertEqual("rejected", record["classification"]["llm"]["status"])
        self.assertEqual("dropped", record["decision"]["status"])

    def test_grounded_llm_may_classify_low_confidence_issue(self) -> None:
        raw = issue(
            9,
            "ROCm behavior needs triage",
            "The AMD result differs for this operator.",
        )
        quote = "The AMD result differs for this operator."
        client = FakeLLM(
            {
                "issue_type": "feature_gap",
                "confidence": 0.88,
                "reason": "existing operator differs by backend",
                "evidence_quote": quote,
            }
        )
        record = review_issue(
            raw,
            repo="example/repo",
            llm_client=client,
            reviewed_at="2026-07-29T08:00:00+00:00",
        )
        self.assertEqual("llm", record["classification"]["source"])
        self.assertEqual("feature_gap", record["classification"]["type"])
        self.assertEqual(quote, record["classification"]["llm"]["evidence_quote"])


class ReviewerCollectionAndReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.good_issue = issue(
            10,
            "ROCm Python import fails",
            "Steps to reproduce show ModuleNotFoundError on AMD.",
            labels=["bug"],
        )

        class GitHub:
            def __init__(inner_self, good_issue: dict) -> None:
                inner_self.good_issue = good_issue
                inner_self.calls: list[tuple[str, int]] = []

            def collect_open_issues(inner_self, repo: str, *, days: int):
                inner_self.calls.append((repo, days))
                if repo == "broken/repo":
                    raise RuntimeError("simulated repository outage")
                return [inner_self.good_issue], {
                    "repo": repo,
                    "issues": 1,
                    "complete": True,
                }

        self.github = GitHub(self.good_issue)
        self.report = Reviewer(
            self.github,
            clock=lambda: FIXED_TIME,
        ).review_repositories(["good/repo", "broken/repo"], days=3, now=FIXED_TIME)

    def test_repository_failure_is_isolated_and_recorded(self) -> None:
        self.assertEqual(
            [("good/repo", 3), ("broken/repo", 3)], self.github.calls
        )
        self.assertEqual("review-report.v1", self.report["schema_version"])
        self.assertEqual(1, len(self.report["records"]))
        self.assertFalse(self.report["completeness"]["complete"])
        self.assertEqual(1, self.report["completeness"]["repositories_complete"])
        self.assertEqual(1, self.report["completeness"]["repositories_failed"])
        self.assertEqual("broken/repo", self.report["errors"][0]["repo"])
        self.assertEqual(
            "review-record.v1", self.report["records"][0]["schema_version"]
        )
        validate_review_report(self.report)

    def test_json_markdown_and_file_reports(self) -> None:
        rendered_json = render_json_report(self.report)
        self.assertEqual("review-report.v1", json.loads(rendered_json)["schema_version"])
        rendered_markdown = render_markdown_report(self.report)
        self.assertIn("# AMD/ROCm Issue Review Report", rendered_markdown)
        self.assertIn("broken/repo", rendered_markdown)
        self.assertIn("ROCm Python import fails", rendered_markdown)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        json_path = Path(temporary.name) / "review.json"
        markdown_path = Path(temporary.name) / "review.md"
        write_reports(self.report, json_path, markdown_path)
        self.assertEqual(
            self.report, json.loads(json_path.read_text(encoding="utf-8"))
        )
        self.assertEqual(
            rendered_markdown, markdown_path.read_text(encoding="utf-8")
        )


if __name__ == "__main__":
    unittest.main()
