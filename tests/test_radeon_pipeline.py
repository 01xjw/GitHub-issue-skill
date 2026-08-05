from __future__ import annotations

import os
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
from radeon_issue.github_api import CommandResult  # noqa: E402
from radeon_issue.pipeline import (  # noqa: E402
    Pipeline,
    PipelineError,
    _validate_plan_target_files,
    _validation_gpu_requirements,
)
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


class FakePublishGitHub:
    def default_branch(self, repo: str) -> str:
        return "main"

    def ensure_fork(self, repo: str, owner: str) -> str:
        return f"{owner}/{repo.split('/', 1)[1]}"

    def open_draft_pr(self, **_kwargs) -> str:
        return "https://github.com/owner/repo/pull/99"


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

    def test_feature_gap_without_issue_command_uses_generated_failing_baseline(self) -> None:
        issue = {
            "number": 9,
            "state": "open",
            "title": "Feature gap: `value` should return two on RX 7900",
            "body": "The expected ROCm behavior is currently not implemented.",
            "created_at": "2026-07-25T00:00:00Z",
            "updated_at": "2026-07-27T00:00:00Z",
            "html_url": "https://github.com/owner/repo/issues/9",
            "labels": ["feature"],
        }
        state = RunState.create(
            "owner/repo",
            parent=self.root / "runs-feature-gap",
            config={"execute": True, "backend": "local", "timeout": 60},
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
            execute=True,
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
        self.assertEqual("implement_api", reproduction["command_source"])
        self.assertEqual("reproduced", reproduction["execution"]["status"])
        self.assertTrue(reproduction["mandatory_for_plan"])

    def test_user_supplement_rejects_forbidden_reproduction_command(self) -> None:
        state = RunState.create(
            "owner/repo",
            parent=self.root / "unsafe-supplement",
            config={"execute": True, "backend": "local", "timeout": 60},
        )
        state.set_value(
            "selected_issue",
            {"number": 10, "title": "Unsafe command", "body": ""},
        )
        state.set_value("checkout", str(self.fixture))
        state.set_value(
            "interactive_input",
            {"supplements": {"commands": [["bash", "-c", "id"]]}},
        )
        executed: list[list[str]] = []

        def runner(argv, **_kwargs):
            executed.append(argv)
            return CommandResult(0, "", "")

        pipeline = Pipeline(
            state,
            {},
            {},
            command_runner=runner,
            hardware_detector=lambda: LocalHardware(
                ("gfx1100",), 1, 24.0, "test"
            ),
            execute=True,
        )

        with self.assertRaisesRegex(Exception, "forbidden executable"):
            pipeline.phase_reproduce(None)  # type: ignore[arg-type]
        self.assertEqual([], executed)

    def test_validation_prefers_child_gpu_requirements_with_legacy_fallback(
        self,
    ) -> None:
        issue = {
            "score": {
                "gpu_requirements": {
                    "test_types": ["performance"],
                    "source": "legacy",
                }
            }
        }
        child = RunState.create(
            "owner/repo",
            parent=self.root / "canonical-requirements",
        )
        child.set_value(
            "gpu_requirements",
            {"test_types": ["correctness"], "source": "child"},
        )
        legacy = RunState.create(
            "owner/repo",
            parent=self.root / "legacy-requirements",
        )

        self.assertEqual(
            {"test_types": ["correctness"], "source": "child"},
            _validation_gpu_requirements(child, issue),
        )
        self.assertEqual(
            {"test_types": ["performance"], "source": "legacy"},
            _validation_gpu_requirements(legacy, issue),
        )

    def test_locate_includes_documentation_and_notebook_path_hints(self) -> None:
        (self.fixture / "CONTRIBUTE.md").write_text(
            "Install ruff 0.15.7.\n", encoding="utf-8"
        )
        docs = self.fixture / "docs" / "how-to"
        docs.mkdir(parents=True)
        (docs / "run-with-containers.rst").write_text(
            "Container mode\n==============\n", encoding="utf-8"
        )
        notebook = self.fixture / "workshop.ipynb"
        notebook.write_text(
            '{"cells": [{"source": ["OpenAIModel()"]}]}',
            encoding="utf-8",
        )
        state = RunState.create(
            "owner/repo",
            parent=self.root / "locate-docs",
        )
        pipeline = Pipeline(state, {}, {})

        candidates = pipeline._locate_candidates(
            self.fixture,
            {
                "title": "Documentation is stale",
                "body": (
                    "Update `CONTRIBUTE.md`, "
                    "`docs/how-to/run-with-containers.rst`, and "
                    "`workshop.ipynb`."
                ),
            },
        )
        paths = {item["path"] for item in candidates}

        self.assertTrue(
            {
                "CONTRIBUTE.md",
                "docs/how-to/run-with-containers.rst",
                "workshop.ipynb",
            }
            <= paths
        )

    def test_publication_uses_new_signed_branch_and_mocked_draft_pr(self) -> None:
        (self.fixture / "bug.py").write_text(
            "def value():\n    return 2\n", encoding="utf-8"
        )
        state = RunState.create("owner/repo", parent=self.root / "publish-run")
        state.set_value("checkout", str(self.fixture))
        state.set_value("github_user", "contributor")
        state.set_value("changed_files", ["bug.py"])

        def runner(argv, **kwargs):
            if argv[:3] == ["git", "remote", "get-url"]:
                return CommandResult(2, "", "missing")
            if argv[:3] == ["git", "remote", "add"] or argv[:3] == [
                "git",
                "remote",
                "set-url",
            ]:
                return CommandResult(0, "", "")
            if argv[:2] == ["git", "push"]:
                return CommandResult(0, "pushed", "")
            environment = dict(os.environ)
            environment.update(kwargs.get("env") or {})
            environment.update(
                {
                    "GIT_AUTHOR_NAME": "Test User",
                    "GIT_AUTHOR_EMAIL": "test@example.com",
                    "GIT_COMMITTER_NAME": "Test User",
                    "GIT_COMMITTER_EMAIL": "test@example.com",
                }
            )
            return subprocess.run(
                argv,
                cwd=kwargs.get("cwd"),
                env=environment,
                capture_output=kwargs.get("capture_output", True),
                text=kwargs.get("text", True),
                timeout=kwargs.get("timeout"),
                check=kwargs.get("check", False),
            )

        pipeline = Pipeline(
            state,
            {
                "implement_api_key_env": "IMPL_KEY",
                "validate_api_key_env": "VALID_KEY",
            },
            {"IMPL_KEY": "secret-a", "VALID_KEY": "secret-b"},
            github=FakePublishGitHub(),
            implement_client=FakeImplementClient(),
            validate_client=FakeValidateClient(),
            hardware_detector=lambda: LocalHardware(
                ("gfx1100",), 1, 24.0, "test"
            ),
            command_runner=runner,
            publish=True,
        )
        body = state.phase_dir("publish") / "pr-body.md"
        body.write_text("Draft body\n", encoding="utf-8")
        result = pipeline._publish_draft(
            {"number": 9, "title": "Fix value"}, body
        )
        self.assertEqual("draft_pr_opened", result["status"])
        self.assertEqual(
            "https://github.com/owner/repo/pull/99", result["pr_url"]
        )
        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=self.fixture,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.assertTrue(branch.startswith("radeon-issue/9-"))
        message = subprocess.run(
            ["git", "log", "-1", "--format=%B"],
            cwd=self.fixture,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("Signed-off-by: Test User <test@example.com>", message)


class PlanTargetValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.checkout = Path(self.temp.name)
        (self.checkout / "src").mkdir()
        (self.checkout / "src" / "lib.rs").write_text(
            "pub fn value() {}\n",
            encoding="utf-8",
        )

    def test_existing_and_exact_new_target_paths_are_allowed(self) -> None:
        result = _validate_plan_target_files(
            self.checkout,
            ["src/lib.rs", "src/current_user.rs"],
        )

        self.assertEqual(
            [
                {"path": "src/lib.rs", "exists": True, "new_file": False},
                {
                    "path": "src/current_user.rs",
                    "exists": False,
                    "new_file": True,
                },
            ],
            result,
        )

    def test_descriptive_or_escaping_target_paths_are_rejected(self) -> None:
        with self.assertRaisesRegex(PipelineError, "annotation characters"):
            _validate_plan_target_files(
                self.checkout,
                ["src/lib.rs (or src/current_user.rs - new)"],
            )
        with self.assertRaisesRegex(PipelineError, "inside the checkout"):
            _validate_plan_target_files(self.checkout, ["../outside.rs"])


if __name__ == "__main__":
    unittest.main()
