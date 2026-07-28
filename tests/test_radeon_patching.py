from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.patching import test_integrity_findings  # noqa: E402


class TestIntegrityTests(unittest.TestCase):
    def test_removed_assertion_skip_and_widened_tolerance_are_flagged(self) -> None:
        patch = """\
diff --git a/tests/test_op.py b/tests/test_op.py
--- a/tests/test_op.py
+++ b/tests/test_op.py
@@ -1,3 +1,3 @@
-assert allclose(actual, expected, rtol=1e-5)
+assert allclose(actual, expected, rtol=1e-1)
+@pytest.mark.skipif(is_rocm(), reason="flaky")
"""
        kinds = {item["kind"] for item in test_integrity_findings(patch)}
        self.assertIn("assertion_removed", kinds)
        self.assertIn("skip_added", kinds)
        self.assertIn("tolerance_widened", kinds)

    def test_production_only_patch_is_clean(self) -> None:
        patch = """\
diff --git a/src/op.py b/src/op.py
--- a/src/op.py
+++ b/src/op.py
@@ -1 +1 @@
-return 1
+return 2
"""
        self.assertEqual([], test_integrity_findings(patch))


if __name__ == "__main__":
    unittest.main()

