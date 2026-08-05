from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.cli import build_parser  # noqa: E402
from radeon_issue.coordinator import EndToEndCoordinator  # noqa: E402
from radeon_issue.contracts import validate_contract  # noqa: E402
from radeon_issue.hardware import LocalHardware, require_arch  # noqa: E402
from radeon_issue.pipeline import IssuePipeline, PipelineError  # noqa: E402
from radeon_issue.reviewer import Reviewer, ReviewerPipeline  # noqa: E402
from radeon_issue.review_scope import resolve_review_target_scope  # noqa: E402
from radeon_issue.state import RunState, read_json  # noqa: E402
from radeon_issue.validation import (  # noqa: E402
    ArtifactValidationAdapter,
    requires_specialized_validation,
)


class FakeGitHub:
    def __init__(self) -> None:
        self.enriched_numbers: list[int] = []
        self.issues = {
            "ROCm/demo": [
                {
                    "repo": "ROCm/demo",
                    "number": 1,
                    "state": "open",
                    "title": "gfx1100 illegal memory access regression",
                    "body": (
                        "ROCm kernel crashes with illegal memory access on gfx1100.\n"
                        "Steps to reproduce are included."
                    ),
                    "html_url": "https://github.com/ROCm/demo/issues/1",
                    "created_at": "2026-07-28T00:00:00Z",
                    "updated_at": "2026-07-28T00:00:00Z",
                    "labels": [{"name": "bug"}],
                    "comments": 2,
                },
                {
                    "repo": "ROCm/demo",
                    "number": 2,
                    "state": "open",
                    "title": "ROCm LLVM compiler redesign RFC",
                    "body": "New architecture proposal for ROCm compiler codegen.",
                    "html_url": "https://github.com/ROCm/demo/issues/2",
                    "created_at": "2026-07-28T00:00:00Z",
                    "updated_at": "2026-07-28T00:00:00Z",
                    "labels": [{"name": "enhancement"}],
                },
            ]
        }

    def collect_open_issues(self, repo: str, *, days: int, now=None):
        return self.issues[repo], {
            "schema_version": "radeon-scan-manifest.v1",
            "repo": repo,
            "days": days,
            "complete": True,
        }

    def enrich_issue(self, repo: str, issue: dict):
        self.enriched_numbers.append(int(issue["number"]))
        return {**issue, "comments": [], "timeline": [], "linked_pull_requests": []}


class FakeAdvisoryClient:
    def call_json(self, **_kwargs):
        return {
            "root_cause_hypothesis": "compiler lowering requires specialist review",
            "approaches": ["inspect the target-specific lowering"],
            "risks": ["wide compiler scope"],
            "next_steps": ["reproduce on matching hardware"],
        }


class ModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_mode_aware_state_has_only_reviewer_phases(self) -> None:
        state = RunState.create(
            None,
            mode="reviewer",
            repos=["ROCm/demo"],
            parent=self.root,
        )
        self.assertEqual(("collect", "classify", "report"), state.phase_names)
        self.assertEqual(
            {"collect", "classify", "report"},
            set(state.progress["phases"]),
        )
        self.assertEqual("reviewer", state.mode)

    def test_reviewer_pipeline_writes_portable_reports_and_canvas_request(self) -> None:
        state = RunState.create(
            None,
            mode="reviewer",
            repos=["ROCm/demo"],
            parent=self.root,
        )
        pipeline = ReviewerPipeline(
            state,
            FakeGitHub(),
            repos=["ROCm/demo"],
            clock=lambda: datetime(2026, 7, 29, tzinfo=timezone.utc),
        )
        pipeline.run()
        artifacts = state.data["artifacts"]
        report = read_json(Path(artifacts["review_report_json"]))
        self.assertEqual(2, report["summary"]["total"])
        self.assertTrue(Path(artifacts["review_report_markdown"]).is_file())
        self.assertEqual("done", state.progress["phases"]["report"]["status"])
        self.assertEqual("cursor", state.data["canvas_request"]["renderer"])

    def test_reviewer_target_scope_skips_mismatch_before_enrichment(self) -> None:
        github = FakeGitHub()
        github.issues["ROCm/demo"].append(
            {
                "repo": "ROCm/demo",
                "number": 3,
                "state": "open",
                "title": "MI355 regression on ROCm 6.4",
                "body": "gfx950 kernel fails on ROCm 6.4.",
                "html_url": "https://github.com/ROCm/demo/issues/3",
                "created_at": "2026-07-28T00:00:00Z",
                "updated_at": "2026-07-28T00:00:00Z",
                "labels": [{"name": "bug"}],
            }
        )
        state = RunState.create(
            None,
            mode="reviewer",
            repos=["ROCm/demo"],
            parent=self.root,
        )
        scope = resolve_review_target_scope(
            hardware={
                "architectures": ["gfx1100"],
                "rocm_version": "7.2.1",
            }
        )
        pipeline = ReviewerPipeline(
            state,
            github,
            repos=["ROCm/demo"],
            target_scope=scope,
        )

        pipeline.run()

        collection = read_json(Path(state.data["artifacts"]["review_collection"]))
        self.assertEqual([1, 2], github.enriched_numbers)
        self.assertEqual(3, collection["repositories"][0]["discovered"])
        self.assertEqual(2, collection["repositories"][0]["collected"])
        self.assertEqual(1, collection["repositories"][0]["scope_skipped"])
        self.assertEqual(1, len(collection["skipped"]))
        report = read_json(Path(state.data["artifacts"]["review_report_json"]))
        self.assertEqual(["gfx1100"], report["target_scope"]["architectures"])
        self.assertEqual(3, report["completeness"]["issues_discovered"])
        self.assertEqual(1, report["completeness"]["issues_scope_skipped"])
        markdown = Path(state.data["artifacts"]["review_report_markdown"]).read_text(
            encoding="utf-8"
        )
        self.assertIn("gfx1100 (RX 7900); ROCm 7.2", markdown)

    def test_end_to_end_prepares_child_and_unverified_advisory(self) -> None:
        review = Reviewer(None, clock=lambda: datetime(2026, 7, 29, tzinfo=timezone.utc))
        records = [
            review.review_issue(issue, repo="ROCm/demo")
            for issue in FakeGitHub().issues["ROCm/demo"]
        ]
        report = {
            "schema_version": "review-report.v1",
            "generated_at": "2026-07-29T00:00:00+00:00",
            "repositories": [
                {
                    "repo": "ROCm/demo",
                    "complete": True,
                    "collected": 2,
                    "reviewed": 2,
                    "manifest": {},
                    "errors": [],
                }
            ],
            "records": records,
            "summary": {
                "total": 2,
                "decisions": {
                    key: sum(r["decision"]["status"] == key for r in records)
                    for key in ("accepted", "deferred", "dropped")
                },
                "types": {
                    key: sum(r["classification"]["type"] == key for r in records)
                    for key in ("bug", "feature_gap", "feature_new", "other")
                },
                "difficulties": {
                    key: sum(r["difficulty"]["level"] == key for r in records)
                    for key in ("easy", "medium", "hard")
                },
            },
            "completeness": {
                "complete": True,
                "repositories_requested": 1,
                "repositories_complete": 1,
                "repositories_failed": 0,
                "issues_collected": 2,
                "issues_reviewed": 2,
            },
            "errors": [],
        }
        state = RunState.create(
            None,
            mode="end_to_end",
            repos=["ROCm/demo"],
            parent=self.root,
        )
        coordinator = EndToEndCoordinator(
            state,
            report,
            LocalHardware(("gfx1100",), 1, 24.0, "test"),
        )
        eligibility = coordinator.compute_eligibility()
        selectable = [
            row["record_id"]
            for row in eligibility["records"]
            if row["status"] in {"ready_to_reproduce", "plan_only"}
        ]
        coordinator.select(selectable)
        batch = coordinator.prepare(implement_client=FakeAdvisoryClient())
        self.assertEqual(1, len(batch["children"]))
        self.assertEqual(1, len(batch["advisories"]))
        child = RunState.open(Path(batch["children"][0]["run_dir"]))
        self.assertEqual("skipped", child.progress["phases"]["screen"]["status"])
        self.assertEqual("locate", child.next_phase())
        advisory = read_json(Path(batch["advisories"][0]["advisory_ref"]))
        self.assertEqual("unverified", advisory["evidence_status"])
        self.assertFalse(advisory["patch_allowed"])

    def test_hardware_target_is_parameterized(self) -> None:
        hardware = LocalHardware(("gfx1201",), 4, 32.0, "test")
        require_arch(hardware, "gfx1201")
        with self.assertRaises(RuntimeError):
            require_arch(hardware, "gfx1100")

    def test_cli_exposes_three_modes_and_legacy_run(self) -> None:
        parser = build_parser()
        review = parser.parse_args(
            [
                "review",
                "--repo",
                "ROCm/ROCm",
                "--target-gpu",
                "MI355",
                "--target-rocm",
                "7.2",
            ]
        )
        self.assertEqual("review", review.command)
        self.assertEqual("MI355", review.target_gpu)
        self.assertEqual("7.2", review.target_rocm)
        self.assertEqual(
            "solve",
            parser.parse_args(["solve", "/tmp/review"]).command,
        )
        self.assertEqual(
            "interactive",
            parser.parse_args(
                ["interactive", "ROCm/ROCm", "--issue", "1"]
            ).command,
        )
        self.assertEqual(
            "run",
            parser.parse_args(["run", "ROCm/ROCm"]).command,
        )

    def test_advisory_contract_cannot_claim_patch_or_publish(self) -> None:
        valid = {
            "schema_version": "advisory-plan.v1",
            "record_id": "ROCm/demo#2",
            "evidence_status": "unverified",
            "patch_allowed": False,
            "publish_allowed": False,
            "proposal": {},
        }
        validate_contract(valid)
        with self.assertRaises(ValueError):
            validate_contract({**valid, "patch_allowed": True})

    def test_retry_limit_writes_structured_escalation(self) -> None:
        state = RunState.create(
            "ROCm/demo",
            parent=self.root,
            config={"target_arch": "gfx1100"},
        )
        for phase in ("preflight", "scan", "screen", "locate", "reproduce"):
            state.phase_finish(phase, status="skipped")

        class AlwaysFailImplement(IssuePipeline):
            def _run_phase(self, phase: str) -> None:
                self.state.phase_start(phase)
                if phase == "implement":
                    self.state.phase_finish(
                        phase, status="failed", error="synthetic failure"
                    )
                    raise PipelineError("synthetic failure")
                self.state.phase_finish(phase, status="done")

        pipeline = AlwaysFailImplement(
            state,
            {},
            {},
            hardware_detector=lambda: LocalHardware(
                ("gfx1100",), 1, 24.0, "test"
            ),
            execute=True,
            auto_retry=True,
            max_retries=1,
        )
        with self.assertRaises(PipelineError):
            pipeline.run(from_phase="plan", stop_after="implement")
        escalation = read_json(state.path / "escalation.v1.json")
        self.assertTrue(escalation["human_action_required"])
        self.assertEqual("implement", escalation["phase"])

    def test_contribution_policy_reads_repository_files(self) -> None:
        checkout = self.root / "contributing"
        (checkout / ".github").mkdir(parents=True)
        (checkout / "CONTRIBUTING.md").write_text(
            "Use Conventional Commits and Signed-off-by (DCO).\n",
            encoding="utf-8",
        )
        (checkout / ".github" / "pull_request_template.md").write_text(
            "## Checklist\n- [ ] tests\n", encoding="utf-8"
        )
        policy = IssuePipeline._contribution_policy(checkout)
        self.assertTrue(policy["contributing_read"])
        self.assertTrue(policy["dco_required"])
        self.assertTrue(policy["pr_template_filled"])

    def test_inference_evidence_adapter_requires_structured_pass(self) -> None:
        path = self.root / "inference-evidence.json"
        path.write_text(
            '{"status":"passed","passed":true,'
            '"evidence_refs":["results/benchmark.json"]}\n',
            encoding="utf-8",
        )
        evidence = ArtifactValidationAdapter(path).validate()
        self.assertTrue(evidence["passed"])
        self.assertIn(str(path.resolve()), evidence["evidence_refs"])
        self.assertTrue(
            requires_specialized_validation(["correctness", "performance"])
        )


if __name__ == "__main__":
    unittest.main()
