#!/usr/bin/env python3
"""Validate standalone Radeon phase artifacts at consumption boundaries."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Contract:
    version: str
    schema_version: str
    label: str
    required: tuple[str, ...]


CONTRACTS = {
    contract.version: contract
    for contract in (
        Contract(
            "location-plan.v1",
            "radeon-location-plan.v1",
            "Location plan",
            ("task_id", "repo", "issue", "hardware_gate", "checkout", "candidates"),
        ),
        Contract(
            "reproduction-report.v1",
            "radeon-reproduction-report.v1",
            "Reproduction report",
            ("task_id", "hardware", "commands", "execution", "repro_script"),
        ),
        Contract(
            "implementation-plan.v1",
            "radeon-implementation-plan.v1",
            "Implementation plan",
            ("task_id", "root_cause", "approaches", "selected_approach", "target_files"),
        ),
        Contract(
            "change-set.v1",
            "radeon-change-set.v1",
            "Change set",
            ("task_id", "changed_files", "edits", "test_report", "patch_ref"),
        ),
        Contract(
            "validation-report.v1",
            "radeon-validation-report.v1",
            "Validation report",
            ("task_id", "hardware", "deterministic_gates", "fix_confirmed"),
        ),
        Contract(
            "solution-report.v1",
            "radeon-solution-report.v1",
            "Solution report",
            ("task_id", "repo", "fix_confirmed", "publication"),
        ),
        Contract(
            "hardware-gate.v1",
            "radeon-hardware-gate.v1",
            "Hardware gate",
            ("stage", "target_architecture", "local_hardware", "summary", "records"),
        ),
    )
}
ALIASES = {
    name.removesuffix(".v1"): name for name in CONTRACTS
} | {contract.schema_version: name for name, contract in CONTRACTS.items()}


def canonical(name: str) -> str:
    if name in CONTRACTS:
        return name
    if name in ALIASES:
        return ALIASES[name]
    raise KeyError(f"unknown standalone contract: {name}")


@dataclass(slots=True)
class Result:
    contract: str
    errors: list[str]

    def ok(self, _strict: bool = False) -> bool:
        return not self.errors

    @property
    def messages(self) -> list[str]:
        return self.errors

    @property
    def additive(self) -> list[str]:
        return []


def validate(payload: dict, contract: str | None = None) -> Result:
    declared = str(payload.get("schema_version", ""))
    try:
        name = canonical(contract or declared)
    except KeyError as error:
        return Result(str(contract or declared or "unknown"), [str(error)])
    definition = CONTRACTS[name]
    errors = []
    if declared != definition.schema_version:
        errors.append(
            f"schema_version must be {definition.schema_version!r}, got {declared!r}"
        )
    missing = [key for key in definition.required if key not in payload]
    if missing:
        errors.append("missing required keys: " + ", ".join(missing))
    return Result(name, errors)


def validate_file(
    path: Path, contract: str | None = None, _root: Path | None = None
) -> Result:
    if not path.is_file():
        return Result(str(contract or "unknown"), [f"artifact not found: {path}"])
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return Result(str(contract or "unknown"), [f"invalid JSON: {error}"])
    if not isinstance(payload, dict):
        return Result(str(contract or "unknown"), ["artifact root must be an object"])
    return validate(payload, contract)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate standalone phase artifact")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--contract")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if args.list:
        for name, contract in CONTRACTS.items():
            print(f"{name:<26} {contract.schema_version}")
        return 0
    if not args.file:
        parser.error("--file is required")
    result = validate_file(args.file, args.contract)
    if result.ok(args.strict):
        if not args.quiet:
            print(f"[OK] {args.file} satisfies {result.contract}")
        return 0
    print(f"[FAIL] {args.file} does not satisfy {result.contract}", file=sys.stderr)
    for error in result.errors:
        print(f"  {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
