#!/usr/bin/env python3
"""Compatibility CLI over the standalone atomic Radeon run state."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from radeon_issue.state import PHASE_NAMES, RunState, read_json  # noqa: E402
from validate_handoff import canonical, validate_file  # noqa: E402

ARTIFACT_KEYS = {
    "location-plan.v1": "location_plan",
    "reproduction-report.v1": "reproduction_report",
    "implementation-plan.v1": "implementation_plan",
    "change-set.v1": "change_set",
    "validation-report.v1": "validation_report",
    "solution-report.v1": "solution_report",
    "hardware-gate.v1": "hardware_gate",
}


def discover(path: str | None) -> RunState | None:
    if path:
        try:
            return RunState.open(Path(path))
        except FileNotFoundError:
            return None
    matches = [
        candidate
        for candidate in Path.cwd().glob("radeon_issue_*")
        if (candidate / "progress.json").is_file()
    ]
    return RunState.open(max(matches, key=lambda item: item.stat().st_mtime)) if matches else None


def parse_value(raw: str):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def require_state(path: str | None) -> RunState:
    state = discover(path)
    if state is None:
        raise ValueError("no standalone run found; pass --run-dir")
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone Radeon run state")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init")
    init.add_argument("--repo")
    init.add_argument("--task-id")
    init.add_argument("--run-dir")
    init.add_argument("--set", action="append", default=[])

    resolve = subparsers.add_parser("resolve")
    resolve.add_argument("--contract", required=True)
    resolve.add_argument("--input")
    resolve.add_argument("--run-dir")
    resolve.add_argument("--task-id")
    resolve.add_argument("--optional", action="store_true")

    record = subparsers.add_parser("record")
    record.add_argument("--contract", required=True)
    record.add_argument("--file", type=Path, required=True)
    record.add_argument("--skill", default="standalone")
    record.add_argument("--run-dir")
    record.add_argument("--task-id")
    record.add_argument("--strict", action="store_true")

    for command in ("phase-start", "phase-done", "phase-fail"):
        phase = subparsers.add_parser(command)
        phase.add_argument("--phase", required=True, choices=PHASE_NAMES)
        phase.add_argument("--run-dir")
        phase.add_argument("--task-id")
        phase.add_argument("--metric", default="")
        phase.add_argument("--reason", default="unknown error")

    show = subparsers.add_parser("show")
    show.add_argument("--run-dir")
    show.add_argument("--task-id")
    show.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args()

    try:
        if args.command == "init":
            values = {}
            for item in args.set:
                key, separator, raw = item.partition("=")
                if not separator or not key.strip():
                    raise ValueError(f"invalid --set value: {item!r}")
                values[key.strip()] = parse_value(raw.strip())
            if args.run_dir and (Path(args.run_dir) / "config.redacted.json").is_file():
                state = RunState.open(Path(args.run_dir))
                state.merge_config(values)
            else:
                repo = args.repo or str(values.pop("repo", "local/standalone"))
                state = RunState.create(
                    repo,
                    run_dir=Path(args.run_dir) if args.run_dir else None,
                    config={
                        **values,
                        **({"task_id": args.task_id} if args.task_id else {}),
                    },
                )
            print(state.path)
            return 0

        if args.command == "resolve":
            contract = canonical(args.contract)
            candidate = Path(args.input) if args.input else None
            if candidate is None:
                state = discover(args.run_dir)
                recorded = state.data.get("artifacts", {}) if state else {}
                value = recorded.get(ARTIFACT_KEYS[contract])
                candidate = Path(value) if value else None
            if candidate and candidate.is_file():
                result = validate_file(candidate, contract)
                if not result.ok():
                    raise ValueError(
                        f"resolved artifact fails {contract}: {'; '.join(result.errors)}"
                    )
                print(candidate)
                return 0
            return 0 if args.optional else 1

        if args.command == "record":
            state = require_state(args.run_dir)
            contract = canonical(args.contract)
            result = validate_file(args.file, contract)
            if not result.ok():
                raise ValueError("; ".join(result.errors))
            destination = state.path / "artifacts" / f"{contract}.json"
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(args.file, destination)
            state.record_artifact(ARTIFACT_KEYS[contract], destination)
            print(destination)
            return 0

        if args.command.startswith("phase-"):
            state = require_state(args.run_dir)
            if args.command == "phase-start":
                state.phase_start(args.phase)
            elif args.command == "phase-done":
                state.phase_finish(
                    args.phase,
                    status="done",
                    metrics={"metric": args.metric} if args.metric else {},
                )
            else:
                state.phase_finish(
                    args.phase, status="failed", error=args.reason
                )
            return 0

        state = require_state(args.run_dir)
        payload = {
            "config": state.config,
            "progress": state.progress,
            "state": state.data,
        }
        if args.as_json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Run: {state.path}")
            print(f"Repository: {state.config.get('repo')}")
            print(f"Status: {state.progress.get('status')}")
            print(f"Next phase: {state.next_phase() or 'complete'}")
        return 0
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
