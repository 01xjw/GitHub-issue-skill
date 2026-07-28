from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
