from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.state import RunState  # noqa: E402


class RunStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = RunState.create(
            "owner/repo", parent=Path(self.temp.name), config={"execute": False}
        )

    def test_layout_and_atomic_progress(self) -> None:
        for name in (
            "config.redacted.json",
            "progress.json",
            "state.json",
        ):
            self.assertTrue((self.state.path / name).is_file())
        self.assertTrue((self.state.path / "phases" / "08-publish").is_dir())
        self.assertTrue((self.state.path / "llm-traces" / "validate").is_dir())
        self.assertFalse(list(self.state.path.rglob("*.tmp")))

    def test_resume_failed_phase_and_rewind(self) -> None:
        self.state.phase_start("preflight")
        self.state.phase_finish("preflight", status="done")
        self.state.phase_start("scan")
        self.state.phase_finish("scan", status="failed", error="network")
        self.assertEqual("scan", self.state.next_phase())
        self.state.rewind("preflight")
        self.assertEqual("preflight", self.state.next_phase())
        self.assertEqual([], self.state.progress["phases_completed"])

    def test_create_merges_config_for_existing_run(self) -> None:
        same = RunState.create(
            "owner/repo",
            run_dir=self.state.path,
            config={"execute": True, "backend": "docker"},
        )
        self.assertTrue(same.config["execute"])
        self.assertEqual("docker", same.config["backend"])
        self.assertEqual("owner/repo", same.config["repo"])

    def test_compatibility_cli_merges_set_and_validates_resolved_artifact(self) -> None:
        script = ROOT / "shared" / "scripts" / "run_state.py"
        run_dir = Path(self.temp.name) / "compat-run"
        first = subprocess.run(
            [
                sys.executable,
                str(script),
                "init",
                "--repo",
                "owner/repo",
                "--run-dir",
                str(run_dir),
                "--set",
                "execute=false",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, first.returncode, first.stderr)
        second = subprocess.run(
            [
                sys.executable,
                str(script),
                "init",
                "--run-dir",
                str(run_dir),
                "--set",
                'backend="docker"',
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, second.returncode, second.stderr)
        config = json.loads(
            (run_dir / "config.redacted.json").read_text(encoding="utf-8")
        )
        self.assertIs(False, config["execute"])
        self.assertEqual("docker", config["backend"])

        artifact = Path(self.temp.name) / "location.json"
        artifact.write_text(
            json.dumps(
                {
                    "schema_version": "radeon-location-plan.v1",
                    "task_id": "task",
                    "repo": "owner/repo",
                    "issue": {},
                    "hardware_gate": {},
                    "checkout": "/tmp/checkout",
                    "candidates": [],
                }
            ),
            encoding="utf-8",
        )
        recorded = subprocess.run(
            [
                sys.executable,
                str(script),
                "record",
                "--run-dir",
                str(run_dir),
                "--contract",
                "location-plan.v1",
                "--file",
                str(artifact),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, recorded.returncode, recorded.stderr)
        recorded_path = Path(recorded.stdout.strip())
        payload = json.loads(recorded_path.read_text(encoding="utf-8"))
        payload["schema_version"] = "wrong.v1"
        recorded_path.write_text(json.dumps(payload), encoding="utf-8")
        resolved = subprocess.run(
            [
                sys.executable,
                str(script),
                "resolve",
                "--run-dir",
                str(run_dir),
                "--contract",
                "location-plan.v1",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(1, resolved.returncode)
        self.assertIn("fails location-plan.v1", resolved.stderr)


if __name__ == "__main__":
    unittest.main()
