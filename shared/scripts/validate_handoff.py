#!/usr/bin/env python3
"""Validate a handoff artifact against its real schema.

The engine writes contract JSON but never validates it at runtime -- the 19
schemas under github-agent-project/schemas/ are only exercised by its test
suite. The skills validate at every boundary instead: once when a stage emits
an artifact, once when the next stage consumes it.

Errors are split into two classes, because they mean different things:

  breaking  -- missing required keys, wrong types, bad enum values. The next
               stage cannot trust the artifact. Always fails.
  additive  -- properties the schema does not declare, under
               additionalProperties:false. The engine grew a field the checked-in
               schema has not caught up with. Forward compatible, so this is
               reported and allowed unless --strict is given.

The split matters in practice: the engine ships fields such as
gpu_requirements.locally_reproducible that its own intake schema still rejects.
Failing on that would block the suite while telling us nothing about data
quality.

Usage:
    validate_handoff.py --file plan.json --contract location-plan.v1
    validate_handoff.py --file plan.json              # infer from schema_version
    validate_handoff.py --file plan.json --strict     # additive drift also fails
    validate_handoff.py --list
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gh_env import resolve_project_root  # noqa: E402


class Contract:
    """One handoff contract: how to name it, validate it, and find it on disk."""

    def __init__(self, version: str, schema_file: str, artifact_kind: str,
                 producer: str, label: str) -> None:
        self.version = version
        self.schema_file = schema_file
        self.artifact_kind = artifact_kind
        self.producer = producer
        self.label = label


# The intake contract is the one asymmetry: its file is named
# intake-handoff.v1 but the schema_version string inside is intake.v1.
CONTRACTS: dict[str, Contract] = {
    c.version: c
    for c in (
        Contract("intake.v1", "intake-handoff.v1.schema.json",
                 "intake-handoffs", "gh-screen", "Intake handoff"),
        Contract("location-plan.v1", "location-plan.v1.schema.json",
                 "location-plans", "gh-locate", "Location plan"),
        Contract("reproduction-report.v1", "reproduction-report.v1.schema.json",
                 "reproduction-reports", "gh-locate", "Reproduction report"),
        Contract("implementation-plan.v1", "implementation-plan.v1.schema.json",
                 "implementation-plans", "gh-fix-plan", "Implementation plan"),
        Contract("change-set.v1", "change-set.v1.schema.json",
                 "change-sets", "gh-implement", "Change set"),
        Contract("validation-report.v1", "validation-report.v1.schema.json",
                 "validation-reports", "gh-validate", "Validation report"),
        Contract("solution-report.v1", "solution-report.v1.schema.json",
                 "solution-reports", "gh-publish", "Solution report"),
        Contract("pipeline-run.v1", "pipeline-run.v1.schema.json",
                 "pipeline-runs", "github-agent pipeline", "Pipeline run"),
    )
}

# Convenience aliases so callers can say "intake" or "intake-handoff.v1".
ALIASES = {
    "intake": "intake.v1",
    "intake-handoff.v1": "intake.v1",
    "intake-handoff": "intake.v1",
    "location-plan": "location-plan.v1",
    "reproduction-report": "reproduction-report.v1",
    "implementation-plan": "implementation-plan.v1",
    "change-set": "change-set.v1",
    "validation-report": "validation-report.v1",
    "solution-report": "solution-report.v1",
    "pipeline-run": "pipeline-run.v1",
}


def canonical(name: str) -> str:
    """Normalise any accepted spelling of a contract name."""
    if name in CONTRACTS:
        return name
    if name in ALIASES:
        return ALIASES[name]
    raise KeyError(
        f"unknown contract {name!r}; known: {', '.join(sorted(CONTRACTS))}"
    )


def load_schema(contract: str, root: Path | None = None) -> dict:
    root = root or resolve_project_root()
    if root is None:
        raise FileNotFoundError(
            "github-agent-project not found; set GH_PROJECT_ROOT"
        )
    path = root / "schemas" / CONTRACTS[canonical(contract)].schema_file
    if not path.is_file():
        raise FileNotFoundError(f"schema not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


class Result:
    """Outcome of one validation, with drift kept separate from breakage."""

    def __init__(self, contract: str, breaking: list[str] | None = None,
                 additive: list[str] | None = None, note: str = "") -> None:
        self.contract = contract
        self.breaking = breaking or []
        self.additive = additive or []
        self.note = note

    def ok(self, strict: bool = False) -> bool:
        return not self.breaking and not (strict and self.additive)

    @property
    def messages(self) -> list[str]:
        return self.breaking + [f"(drift) {m}" for m in self.additive]


def validate(payload: dict, contract: str | None = None,
             root: Path | None = None) -> Result:
    """Validate a payload. A missing jsonschema package degrades to a
    required-keys check rather than silently passing everything."""
    declared = payload.get("schema_version")
    if contract is None:
        if not declared:
            return Result("unknown",
                          ["artifact has no schema_version and no --contract given"])
        contract = declared

    try:
        name = canonical(str(contract))
    except KeyError as error:
        return Result(str(contract), [str(error)])

    if declared and declared != name:
        return Result(name, [
            f"schema_version mismatch: artifact says {declared!r}, expected {name!r}"
        ])

    try:
        schema = load_schema(name, root)
    except (FileNotFoundError, OSError, json.JSONDecodeError) as error:
        return Result(name, [f"cannot load schema: {error}"])

    try:
        import jsonschema
    except ImportError:
        missing = [key for key in schema.get("required", []) if key not in payload]
        if missing:
            return Result(name, [f"missing required keys: {', '.join(missing)}"])
        return Result(name, note="jsonschema unavailable; only required keys checked")

    breaking: list[str] = []
    additive: list[str] = []
    validator = jsonschema.Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
        location = "/".join(str(p) for p in err.path) or "<root>"
        message = f"{location}: {err.message}"
        if err.validator == "additionalProperties":
            additive.append(message)
        else:
            breaking.append(message)
    return Result(name, breaking, additive)


def validate_file(path: Path, contract: str | None = None,
                  root: Path | None = None) -> Result:
    if not path.is_file():
        return Result(str(contract or "unknown"), [f"artifact not found: {path}"])
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return Result(str(contract or "unknown"), [f"invalid JSON: {error}"])
    if not isinstance(payload, dict):
        return Result(str(contract or "unknown"), ["artifact root must be a JSON object"])
    return validate(payload, contract, root)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a handoff artifact")
    parser.add_argument("--file", type=Path, help="artifact to validate")
    parser.add_argument("--contract", help="expected contract (default: infer)")
    parser.add_argument("--root", type=Path, help="github-agent-project path")
    parser.add_argument("--list", action="store_true", help="list known contracts")
    parser.add_argument("--strict", action="store_true",
                        help="treat undeclared properties as failures too")
    parser.add_argument("--quiet", action="store_true", help="only print on failure")
    args = parser.parse_args()

    if args.list:
        width = max(len(v) for v in CONTRACTS)
        print(f"\n  {'contract':<{width}}  produced by      artifact kind")
        print("  " + "-" * (width + 40))
        for version, c in CONTRACTS.items():
            print(f"  {version:<{width}}  {c.producer:<16} artifacts/{c.artifact_kind}/")
        print()
        return 0

    if not args.file:
        parser.error("--file is required unless --list is given")

    result = validate_file(args.file, args.contract, args.root)

    if result.ok(args.strict):
        if not args.quiet:
            note = f"  ({result.note})" if result.note else ""
            print(f"[OK]   {args.file.name} satisfies {result.contract}{note}")
        for message in result.additive[:10]:
            print(f"[DRIFT] {message}  -- engine is ahead of the checked-in schema",
                  file=sys.stderr)
        return 0

    print(f"[FAIL] {args.file} does not satisfy {result.contract}", file=sys.stderr)
    for message in result.messages[:20]:
        print(f"         {message}", file=sys.stderr)
    if len(result.messages) > 20:
        print(f"         ... and {len(result.messages) - 20} more", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
