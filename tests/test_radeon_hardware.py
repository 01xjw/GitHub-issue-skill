from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.hardware import (  # noqa: E402
    LocalHardware,
    classify_issue,
    require_gfx1100,
)


class HardwareGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.hardware = LocalHardware(("gfx1100",), 1, 24.0, "test")

    @staticmethod
    def issue(text: str) -> dict:
        return {"number": 1, "title": text, "body": text, "labels": []}

    def assert_class(self, text: str, expected: str, accepted: bool) -> None:
        result = classify_issue(self.issue(text), self.hardware)
        self.assertEqual(expected, result.classification)
        self.assertEqual(accepted, result.accepted)

    def test_exact_generic_and_multi_arch(self) -> None:
        self.assert_class("Crash on RX 7900 XTX (gfx1100) Linux", "exact", True)
        self.assert_class("ROCm import fails on Linux", "generic", True)
        self.assert_class(
            "Kernel fails on gfx1100 and gfx1101 under Linux", "multi_arch", True
        )

    def test_other_amd_and_nvidia_only_rejected(self) -> None:
        self.assert_class("MI300X gfx942 crash", "rejected", False)
        self.assert_class("Only fails on NVIDIA H100", "rejected", False)
        self.assert_class(
            "Works on H100 but the same operator fails on ROCm Linux",
            "generic",
            True,
        )

    def test_platform_and_topology_rejected(self) -> None:
        self.assert_class("Requires Windows 11", "rejected", False)
        self.assert_class("gfx1100 multi-node hang", "rejected", False)
        self.assert_class("gfx1100 tensor parallel 2 crash", "rejected", False)

    def test_over_vram_rejected(self) -> None:
        self.assert_class(
            "gfx1100 requires at least 48 GB VRAM to reproduce", "rejected", False
        )

    def test_startup_requires_exact_gfx1100(self) -> None:
        require_gfx1100(self.hardware)
        with self.assertRaises(RuntimeError):
            require_gfx1100(LocalHardware(("gfx1201",), 1, 32.0, "test"))
        with self.assertRaises(RuntimeError):
            require_gfx1100(LocalHardware((), 0, None, "test"))


if __name__ == "__main__":
    unittest.main()
