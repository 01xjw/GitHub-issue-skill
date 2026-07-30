from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.patching import (  # noqa: E402
    affected_test_commands,
    test_integrity_findings,
)


class AffectedTestCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.checkout = Path(self.temp.name)
        (self.checkout / "bug.py").write_text("VALUE = 1\n", encoding="utf-8")

    def test_stdlib_project_does_not_invent_pytest_dependency(self) -> None:
        (self.checkout / "test_bug.py").write_text(
            "import unittest\n\n"
            "class BugTests(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(1, 1)\n",
            encoding="utf-8",
        )

        self.assertEqual(
            [["python", "-m", "unittest", "test_bug.py"]],
            affected_test_commands(self.checkout, ["bug.py"]),
        )

    def test_pytest_project_keeps_pytest_runner(self) -> None:
        (self.checkout / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        (self.checkout / "test_bug.py").write_text(
            "def test_value():\n"
            "    assert 1 == 1\n",
            encoding="utf-8",
        )

        self.assertEqual(
            [["python", "-m", "pytest", "-q", "test_bug.py"]],
            affected_test_commands(self.checkout, ["bug.py"]),
        )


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

