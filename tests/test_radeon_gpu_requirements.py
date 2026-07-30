from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.gpu_requirements import classify_gpu_requirements  # noqa: E402


ENV_DUMP = """
### Operating System

Ubuntu 24.04 LTS

### GPU

Radeon RX 7900 XTX (gfx1100)

### Versions of relevant libraries

pip install amd_aiter-0.1.12-cp312-cp312-linux_x86_64.whl
PyTorch version: 2.12.0+rocm7.2
"""


def hardware(*architectures: str) -> SimpleNamespace:
    return SimpleNamespace(
        architectures=architectures,
        gpu_count=len(architectures),
        vram_gb=24.0 if architectures else None,
    )


def issue(title: str, body: str = "") -> dict:
    return {
        "number": 1,
        "title": title,
        "body": body,
        "labels": [],
        "comments": [],
    }


class GPURequirementsTests(unittest.TestCase):
    def test_cpu_packaging_separates_reproduction_from_validation(self) -> None:
        result = classify_gpu_requirements(
            issue(
                "ROCm install selects the wrong wheel",
                "pip install falls back to a CUDA abi3 wheel." + ENV_DUMP,
            ),
            hardware("gfx1201"),
        )

        self.assertEqual("packaging", result["failure_stage"])
        self.assertFalse(result["reproduction_required"])
        self.assertTrue(result["validation_required"])
        self.assertEqual("single_gpu", result["topology"])
        self.assertIn("software_only", result["test_types"])
        self.assertEqual("short", result["duration_class"])
        # A target mismatch does not block reproduction of a pre-device bug.
        self.assertTrue(result["locally_reproducible"]["verdict"])

    def test_gpu_runtime_ignores_collect_env_packaging_noise(self) -> None:
        result = classify_gpu_requirements(
            issue(
                "GPU memory access fault in fused attention",
                "### Problem Description\n\n"
                "A memory access fault occurs during kernel launch."
                + ENV_DUMP,
            ),
            hardware("gfx1100"),
        )

        self.assertEqual("device_runtime", result["failure_stage"])
        self.assertNotIn("packaging", result["failure_stage_signals"])
        self.assertTrue(result["reproduction_required"])
        self.assertTrue(result["validation_required"])
        self.assertIn("stability", result["test_types"])
        self.assertEqual("medium", result["duration_class"])

    def test_multi_gpu_requirement_checks_local_gpu_count(self) -> None:
        result = classify_gpu_requirements(
            issue(
                "Dual-GPU RCCL hang on gfx1100",
                "The multi-GPU job deadlocks with tensor parallel = 2.",
            ),
            hardware("gfx1100"),
        )

        self.assertEqual("device_runtime", result["failure_stage"])
        self.assertEqual("multi_gpu", result["topology"])
        self.assertEqual("long", result["duration_class"])
        self.assertFalse(result["locally_reproducible"]["verdict"])

    def test_exact_local_architecture_match_is_reproducible(self) -> None:
        result = classify_gpu_requirements(
            issue(
                "gfx1100 kernel crash",
                "The kernel crashes during inference on RX 7900 XTX.",
            ),
            hardware("gfx1100"),
        )

        self.assertEqual("exact", result["architecture_match"]["status"])
        self.assertEqual(["gfx1100"], result["hardware_targets"])
        self.assertEqual(result["hardware_targets"], result["gfx_targets"])
        self.assertTrue(result["locally_reproducible"]["verdict"])

    def test_architecture_mismatch_blocks_runtime_reproduction(self) -> None:
        result = classify_gpu_requirements(
            issue(
                "MI300X memory access fault",
                "The gfx942 kernel crashes while decoding.",
            ),
            hardware("gfx1100"),
        )

        self.assertEqual("mismatch", result["architecture_match"]["status"])
        self.assertFalse(result["locally_reproducible"]["verdict"])

    def test_no_local_gpu_blocks_runtime_reproduction(self) -> None:
        result = classify_gpu_requirements(
            issue(
                "gfx1100 GPU runtime hang",
                "The kernel hangs during execution.",
            ),
            hardware(),
        )

        self.assertEqual("unknown", result["architecture_match"]["status"])
        self.assertFalse(result["locally_reproducible"]["verdict"])

    def test_result_is_json_serializable_and_input_is_not_mutated(self) -> None:
        source = issue("HTTP 400 from /v1/responses", "The endpoint rejects JSON.")
        before = json.dumps(source, sort_keys=True)

        result = classify_gpu_requirements(source)

        json.dumps(result, ensure_ascii=False)
        self.assertEqual(before, json.dumps(source, sort_keys=True))
        self.assertEqual("api", result["failure_stage"])
        self.assertFalse(result["reproduction_required"])


if __name__ == "__main__":
    unittest.main()
