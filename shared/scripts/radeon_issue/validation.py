"""Deterministic validation evidence contracts and numerical defaults."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

TOLERANCES: dict[str, dict[str, float]] = {
    "float32": {"rtol": 1e-5, "atol": 1e-6},
    "fp32": {"rtol": 1e-5, "atol": 1e-6},
    "float16": {"rtol": 1e-3, "atol": 1e-3},
    "fp16": {"rtol": 1e-3, "atol": 1e-3},
    "bfloat16": {"rtol": 1e-2, "atol": 1e-2},
    "bf16": {"rtol": 1e-2, "atol": 1e-2},
    "fp8": {"rtol": 5e-2, "atol": 5e-2},
}


class ValidationAdapter(Protocol):
    """Adapter implemented by inference-skill or another trusted harness."""

    def validate(
        self,
        *,
        issue: Mapping[str, Any],
        checkout: str,
        baseline: Mapping[str, Any],
        fixed: Mapping[str, Any],
        hardware: Mapping[str, Any],
        requested_tests: list[str],
    ) -> Mapping[str, Any]: ...


class ArtifactValidationAdapter:
    """Consume evidence exported by inference-skill or another trusted harness.

    The adapter intentionally does not let the Issue pipeline launch arbitrary
    shell. A GPU workflow writes one JSON evidence file; this adapter validates
    and imports it into the deterministic verdict.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser().resolve()

    def validate(self, **_context: Any) -> Mapping[str, Any]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(
                f"specialized validation evidence is unreadable: {self.path}"
            ) from error
        if not isinstance(payload, Mapping):
            raise ValueError("specialized validation evidence must be an object")
        evidence = dict(payload)
        evidence.setdefault("evidence_refs", [str(self.path)])
        evidence["evidence_refs"] = list(
            dict.fromkeys([*evidence["evidence_refs"], str(self.path)])
        )
        return validate_specialized_evidence(evidence, required=True)


def tolerance_for(dtype: str | None) -> dict[str, Any]:
    key = str(dtype or "").casefold()
    preset = TOLERANCES.get(key)
    if not preset:
        return {
            "dtype": key or None,
            "rtol": None,
            "atol": None,
            "source": "unknown",
        }
    return {
        "dtype": key,
        **preset,
        "source": "heuristic",
    }


def validate_specialized_evidence(
    value: Mapping[str, Any] | None,
    *,
    required: bool,
) -> dict[str, Any]:
    if value is None:
        return {
            "required": required,
            "status": "missing" if required else "not_required",
            "passed": None if required else True,
            "evidence_refs": [],
        }
    if not isinstance(value, Mapping):
        raise ValueError("specialized validation evidence must be an object")
    status = str(value.get("status") or "")
    passed = value.get("passed")
    refs = value.get("evidence_refs") or []
    if status not in {"passed", "failed", "skipped", "error"}:
        raise ValueError("specialized validation status is invalid")
    if passed not in {True, False, None}:
        raise ValueError("specialized validation passed must be boolean or null")
    if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
        raise ValueError("specialized validation evidence_refs must be strings")
    if required and status == "passed" and passed is not True:
        raise ValueError("passed specialized validation must set passed=true")
    return {
        "required": required,
        **dict(value),
        "evidence_refs": refs,
    }


def requires_specialized_validation(test_types: list[str]) -> bool:
    return bool({"correctness", "performance"} & set(test_types))


__all__ = [
    "TOLERANCES",
    "ArtifactValidationAdapter",
    "ValidationAdapter",
    "requires_specialized_validation",
    "tolerance_for",
    "validate_specialized_evidence",
]
