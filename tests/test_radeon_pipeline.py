from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.hardware import LocalHardware  # noqa: E402
from radeon_issue.pipeline import Pipeline  # noqa: E402
from radeon_issue.state import RunState, read_json  # noqa: E402


class FakeGitHub:
    def __init__(self, source: Path, issue: dict) -> None:
        self.source = source
        self.issue = issue

    def collect_open_issues(self, repo: str, *, days: int):
        return [self.issue], {
            "schema_version": "radeon-scan-manifest.v1",
            "repo": repo,
            "window_kind": "created_at",
            "window_start": "2026-07-21T00:00:00+00:00",
            "window_end": "2026-07-28T00:00:00+00:00",
            "days": days,
            "issues": 1,
            "complete": True,
        }

    def clone(self, repo: str, destination: Path) -> Path:
        shutil.copytree(self.source, destination)
        return destination


class FakeImplementClient:
    def call_json(self, *, system: str, user: str, **_kwargs):
        if "minimal baseline reproduction" in system:
            return {
                "commands": [["python", "-m", "unittest", "test_bug.py"]],
                "expected": "baseline expected-behavior assertion fails",
                "kind": "expected_behavior_failure",
            }
        if "planning half" in system:
            return {
                "root_cause": "value() returns the stale constant",
                "approaches": ["change the constant and run the regression"],
                "selected_approach": "change the constant",
                "target_files": ["bug.py"],
                "risks": ["minimal"],
                "validation": [["python", "-m", "unittest", "test_bug.py"]],
            }
        return {
            "summary": "Return the expected value.",
            "edits": [
                {
                    "path": "bug.py",
                    "old_string": "    return 1\n",
                    "new_string": "    return 2\n",
                    "reason": "match expected behavior",
                }
            ],
            "test_commands": [["python", "-m", "unittest", "test_bug.py"]],
        }


class FakeValidateClient:
    def call_json(self, **_kwargs):
        return {
            "assessment": "Baseline fails and fixed execution passes.",
            "risks": [],
            "recommendation": "ready for maintainer review",
        }


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fixture = self.root / "fixture"
        self.fixture.mkdir()
        (self.fixture / "bug.py").write_text(
            "def value():\n    return 1\n", encoding="utf-8"
        )
        (self.fixture / "test_bug.py").write_text(
            "import unittest\n"
            "from bug import value\n\n"
            "class TestBug(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(2, value())\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "init", "-q"], cwd=self.fixture, check=True)
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "add", "."],
            cwd=self.fixture,
            check=True,
        )
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "commit", "-qm", "fixture"],
            cwd=self.fixture,
            check=True,
        )

    def test_mocked_full_pipeline_through_independent_validation(self) -> None:
        issue = {
            "number": 7,
            "state": "open",
            "title": "Linux regression in `value` from bug.py",
            "body": (
                "The helper returns one instead of two on ROCm.\n\n"
                "```bash\npython -m unittest test_bug.py\n```\n"
            ),
            "created_at": "2026-07-25T00:00:00Z",
            "updated_at": "2026-07-27T00:00:00Z",
            "html_url": "https://github.com/owner/repo/issues/7",
            "labels": [],
        }
        state = RunState.create(
            "owner/repo",
            parent=self.root / "runs",
            config={"execute": True, "backend": "local", "timeout": 60},
        )
        config = {
            "implement_api_key_env": "IMPL_KEY",
            "validate_api_key_env": "VALID_KEY",
        }
        pipeline = Pipeline(
            state,
            config,
            {"IMPL_KEY": "secret-a", "VALID_KEY": "secret-b"},
            github=FakeGitHub(self.fixture, issue),
            implement_client=FakeImplementClient(),
            validate_client=FakeValidateClient(),
            hardware_detector=lambda: LocalHardware(
                ("gfx1100",), 1, 24.0, "test"
            ),
            execute=True,
            selector=lambda candidates: candidates[0],
            timeout=60,
        )
        pipeline.run(from_phase="scan")
        validation = read_json(
            state.path
            / "phases"
            / "07-validate"
            / "validation-report.v1.json"
        )
        test_report = read_json(
            state.path / "phases" / "06-implement" / "test-report.json"
        )
        self.assertIs(
            True,
            validation["fix_confirmed"],
            msg={"validation": validation, "test_report": test_report},
        )
        self.assertTrue(
            (state.path / "report" / "final-report.md").is_file()
        )
        self.assertIn(
            "return 2",
            (state.path / "checkout" / "bug.py").read_text(encoding="utf-8"),
        )
        self.assertEqual("done", state.progress["phases"]["publish"]["status"])

    def test_plan_is_blocked_without_confirmed_reproduction_for_every_difficulty(self) -> None:
        for difficulty in ("easy", "medium", "hard"):
            with self.subTest(difficulty=difficulty):
                issue = {
                    "number": 8,
                    "state": "open",
                    "title": "Linux regression in `value` from bug.py",
                    "body": (
                        f"Difficulty: {difficulty}.\n\n"
                        "```bash\npython -m unittest test_bug.py\n```\n"
                    ),
                    "created_at": "2026-07-25T00:00:00Z",
                    "updated_at": "2026-07-27T00:00:00Z",
                    "html_url": "https://github.com/owner/repo/issues/8",
                    "labels": [difficulty],
                }
                state = RunState.create(
                    "owner/repo",
                    parent=self.root / f"runs-{difficulty}",
                    config={"execute": False, "backend": "local", "timeout": 60},
                )
                pipeline = Pipeline(
                    state,
                    {
                        "implement_api_key_env": "IMPL_KEY",
                        "validate_api_key_env": "VALID_KEY",
                    },
                    {"IMPL_KEY": "secret-a", "VALID_KEY": "secret-b"},
                    github=FakeGitHub(self.fixture, issue),
                    implement_client=FakeImplementClient(),
                    validate_client=FakeValidateClient(),
                    hardware_detector=lambda: LocalHardware(
                        ("gfx1100",), 1, 24.0, "test"
                    ),
                    execute=False,
                    selector=lambda candidates: candidates[0],
                    timeout=60,
                )
                pipeline.run(from_phase="scan", stop_after="reproduce")
                reproduction = read_json(
                    state.path
                    / "phases"
                    / "04-reproduce"
                    / "reproduction-report.v1.json"
                )
                self.assertEqual("not_run", reproduction["execution"]["status"])
                with self.assertRaisesRegex(Exception, "Plan is blocked"):
                    pipeline.run(from_phase="plan", stop_after="plan")


if __name__ == "__main__":
    unittest.main()
