from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.review_scope import (  # noqa: E402
    issue_in_review_scope,
    resolve_review_target_scope,
)


LOCAL_HARDWARE = {
    "architectures": ["gfx1100"],
    "gpu_count": 1,
    "vram_gb": 48.0,
    "rocm_version": "7.2.1",
}


def issue(body: str, *, title: str = "ROCm issue") -> dict:
    return {
        "title": title,
        "body": body,
        "labels": [],
    }


class ReviewTargetScopeTests(unittest.TestCase):
    def test_local_scope_resolves_gpu_and_rocm_major_minor(self) -> None:
        scope = resolve_review_target_scope(hardware=LOCAL_HARDWARE)

        self.assertEqual("local", scope.mode)
        self.assertEqual(("gfx1100",), scope.architectures)
        self.assertEqual(("rdna",), scope.families)
        self.assertEqual("7.2", scope.rocm_major_minor)
        self.assertIn("RX 7900", scope.describe())

    def test_explicit_mi355_replaces_local_gpu(self) -> None:
        scope = resolve_review_target_scope(
            gpu="MI355",
            hardware=LOCAL_HARDWARE,
        )

        self.assertEqual("explicit", scope.mode)
        self.assertEqual(("gfx950",), scope.architectures)
        self.assertEqual(("cdna",), scope.families)
        self.assertEqual("7.2", scope.rocm_major_minor)

    def test_all_disables_target_filtering(self) -> None:
        scope = resolve_review_target_scope(
            gpu="all",
            rocm="all",
            hardware=LOCAL_HARDWARE,
        )

        self.assertFalse(scope.enabled)
        self.assertTrue(issue_in_review_scope(issue("MI355 on ROCm 6.0"), scope).keep)

    def test_generic_issue_is_kept(self) -> None:
        scope = resolve_review_target_scope(hardware=LOCAL_HARDWARE)

        decision = issue_in_review_scope(
            issue("HIP import fails without an explicit GPU target"),
            scope,
        )

        self.assertTrue(decision.keep)
        self.assertEqual(("generic",), decision.matched_by)

    def test_exact_and_same_family_gpu_issues_are_kept(self) -> None:
        scope = resolve_review_target_scope(hardware=LOCAL_HARDWARE)

        exact = issue_in_review_scope(issue("Failure on gfx1100"), scope)
        same_family = issue_in_review_scope(issue("Failure on RX 9070"), scope)

        self.assertTrue(exact.keep)
        self.assertIn("gpu-exact", exact.matched_by)
        self.assertTrue(same_family.keep)
        self.assertIn("gpu-family", same_family.matched_by)

    def test_matching_rocm_version_keeps_other_gpu_issue(self) -> None:
        scope = resolve_review_target_scope(hardware=LOCAL_HARDWARE)

        decision = issue_in_review_scope(
            issue("MI355 regression introduced in ROCm 7.2"),
            scope,
        )

        self.assertTrue(decision.keep)
        self.assertEqual(("rocm-version",), decision.matched_by)

    def test_explicit_cross_family_and_version_mismatch_is_skipped(self) -> None:
        scope = resolve_review_target_scope(hardware=LOCAL_HARDWARE)

        decision = issue_in_review_scope(
            issue("MI355 kernel failure on ROCm 6.4"),
            scope,
        )

        self.assertFalse(decision.keep)
        self.assertEqual(("gfx950",), decision.issue_architectures)
        self.assertEqual(("6.4",), decision.issue_rocm_versions)

    def test_environment_dump_does_not_create_a_target(self) -> None:
        scope = resolve_review_target_scope(hardware=LOCAL_HARDWARE)
        value = issue(
            "Generic HIP packaging failure\n\n"
            "## Environment Information\n"
            "GPU: MI355\nROCm version: 6.4\n"
        )

        decision = issue_in_review_scope(value, scope)

        self.assertTrue(decision.keep)
        self.assertEqual(("generic",), decision.matched_by)

    def test_unknown_explicit_gpu_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown GPU target"):
            resolve_review_target_scope(
                gpu="mystery-gpu",
                hardware=LOCAL_HARDWARE,
            )


if __name__ == "__main__":
    unittest.main()
