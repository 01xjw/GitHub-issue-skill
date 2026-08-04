from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.patching import (  # noqa: E402
    PatchError,
    affected_test_commands,
    normalize_reproduction_commands,
    test_integrity_findings,
)


class ReproductionCommandValidationTests(unittest.TestCase):
    def test_allowed_command_is_normalized(self) -> None:
        self.assertEqual(
            [["python3", "-m", "pytest", "-q"]],
            normalize_reproduction_commands(
                [["python3", "-m", "pytest", "-q"]]
            ),
        )

    def test_forbidden_binary_and_shell_operator_are_rejected(self) -> None:
        with self.assertRaisesRegex(PatchError, "forbidden executable"):
            normalize_reproduction_commands([["bash", "-c", "id"]])
        with self.assertRaisesRegex(PatchError, "shell operator"):
            normalize_reproduction_commands([["python3", "-c", "print(1);id"]])

    def test_nul_and_newline_are_rejected(self) -> None:
        for value in ("bad\x00value", "bad\nvalue"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(PatchError, "invalid character"):
                    normalize_reproduction_commands([["python3", value]])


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

