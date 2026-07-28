#!/usr/bin/env python3
"""Shared run-directory state for the six skills.

Six independently invocable skills behave like one pipeline because they all
read and write a single run directory. This module owns that directory: it
creates it, tracks phase progress, records accepted handoffs, and resolves each
skill's upstream inputs.

Recording a handoff copies it into handoffs/ under a timestamped name. The
engine overwrites artifacts/<kind>/<task_id>.json on every re-run, so without
the copy a cross-agent retry would destroy the evidence of the previous attempt.

Usage:
    run_state.py init        --task-id gh-vllm-12345 [--run-dir DIR]
    run_state.py resolve     --contract location-plan.v1 [--input PATH]
    run_state.py record      --contract change-set.v1 --file F --skill gh-implement
    run_state.py phase-start --phase locate
    run_state.py phase-done  --phase locate --metric "12 candidates"
    run_state.py phase-fail  --phase locate --reason "no checkout"
    run_state.py show
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gh_env import resolve_project_root  # noqa: E402
from validate_handoff import CONTRACTS, canonical, validate_file  # noqa: E402

RUN_DIR_PREFIX = "gh_fix_"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "__", value)


class RunState:
    """Read/write access to one run directory."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self.handoffs = self.path / "handoffs"
        self.logs = self.path / "logs"
        self.config_file = self.path / "config.json"
        self.progress_file = self.path / "progress.json"
        self.state_file = self.path / "state.json"

    # -- lifecycle ---------------------------------------------------------

    @classmethod
    def create(cls, task_id: str, run_dir: Path | None = None,
               config: dict | None = None) -> "RunState":
        path = run_dir or Path.cwd() / f"{RUN_DIR_PREFIX}{safe(task_id)}_{stamp()}"
        state = cls(path)
        state.handoffs.mkdir(parents=True, exist_ok=True)
        state.logs.mkdir(parents=True, exist_ok=True)

        if not state.config_file.exists():
            state.write_json(state.config_file, {
                "task_id": task_id,
                "run_dir": str(state.path),
                "created_at": now(),
                **(config or {}),
            })
        if not state.progress_file.exists():
            state.write_json(state.progress_file, {
                "task_id": task_id,
                "phases": [],
                "current_phase": None,
                "status": "idle",
            })
        if not state.state_file.exists():
            state.write_json(state.state_file, {
                "task_id": task_id,
                "run_dir": str(state.path),
                "artifacts": {},
                "history": [],
            })
        return state

    @classmethod
    def discover(cls, run_dir: str | None = None, task_id: str | None = None,
                 create_if_missing: bool = False) -> "RunState | None":
        """Find the run directory: explicit, env, then newest match in CWD."""
        if run_dir:
            path = Path(run_dir).expanduser()
            if path.is_dir() or create_if_missing:
                return cls(path)
            return None
        if os.environ.get("GH_RUN_DIR"):
            return cls(Path(os.environ["GH_RUN_DIR"]).expanduser())

        pattern = f"{RUN_DIR_PREFIX}{safe(task_id)}_*" if task_id else f"{RUN_DIR_PREFIX}*"
        matches = [p for p in Path.cwd().glob(pattern) if (p / "state.json").is_file()]
        if not matches:
            return None
        return cls(max(matches, key=lambda p: p.stat().st_mtime))

    # -- io ----------------------------------------------------------------

    @staticmethod
    def write_json(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        tmp.replace(path)

    @staticmethod
    def read_json(path: Path, default: dict | None = None) -> dict:
        if not path.is_file():
            return dict(default or {})
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return dict(default or {})

    @property
    def config(self) -> dict:
        return self.read_json(self.config_file)

    @property
    def state(self) -> dict:
        return self.read_json(self.state_file, {"artifacts": {}, "history": []})

    @property
    def task_id(self) -> str:
        return str(self.config.get("task_id") or self.state.get("task_id") or "")

    # -- progress ----------------------------------------------------------

    def phase_start(self, phase: str) -> None:
        progress = self.read_json(self.progress_file, {"phases": []})
        progress["current_phase"] = phase
        progress["status"] = "running"
        progress.setdefault("phases", []).append(
            {"phase": phase, "status": "running", "started_at": now()}
        )
        self.write_json(self.progress_file, progress)

    def phase_finish(self, phase: str, status: str, detail: str = "") -> None:
        progress = self.read_json(self.progress_file, {"phases": []})
        for entry in reversed(progress.get("phases", [])):
            if entry["phase"] == phase and entry["status"] == "running":
                entry.update({"status": status, "finished_at": now(), "detail": detail})
                break
        else:
            progress.setdefault("phases", []).append({
                "phase": phase, "status": status,
                "started_at": now(), "finished_at": now(), "detail": detail,
            })
        progress["current_phase"] = None if status != "failed" else phase
        progress["status"] = "failed" if status == "failed" else "idle"
        self.write_json(self.progress_file, progress)

    # -- handoffs ----------------------------------------------------------

    def record(self, contract: str, source: Path, skill: str,
               strict: bool = False) -> tuple[Path, list[str]]:
        """Validate, copy into handoffs/, and point state.json at the copy.

        Returns the recorded path plus any schema drift worth showing the user.
        """
        name = canonical(contract)
        result = validate_file(source, name)
        if not result.ok(strict):
            raise ValueError(
                f"{source} is not a valid {name}:\n  "
                + "\n  ".join(result.messages[:10])
            )
        self.handoffs.mkdir(parents=True, exist_ok=True)
        archived = self.handoffs / f"{name}_{stamp()}.json"
        shutil.copy2(source, archived)
        current = self.handoffs / f"{name}.json"
        shutil.copy2(source, current)

        state = self.state
        state.setdefault("artifacts", {})[name] = str(current)
        state.setdefault("history", []).append({
            "contract": name,
            "skill": skill,
            "at": now(),
            "source": str(source),
            "archived": str(archived),
            "schema_drift": result.additive,
        })
        self.write_json(self.state_file, state)
        return current, result.additive

    def resolve(self, contract: str, explicit: str | None = None) -> Path | None:
        """Explicit path, then state.json, then the engine's own artifacts dir."""
        name = canonical(contract)
        if explicit:
            path = Path(explicit).expanduser()
            return path if path.is_file() else None

        recorded = self.state.get("artifacts", {}).get(name)
        if recorded and Path(recorded).is_file():
            return Path(recorded)

        task_id = self.task_id
        root = resolve_project_root()
        if root and task_id:
            kind = CONTRACTS[name].artifact_kind
            fallback = root / "artifacts" / kind / f"{safe(task_id)}.json"
            if fallback.is_file():
                return fallback
        return None

    # -- reporting ---------------------------------------------------------

    def summary(self) -> str:
        state, progress = self.state, self.read_json(self.progress_file, {"phases": []})
        lines = [
            "",
            f"  Run directory : {self.path}",
            f"  Task          : {self.task_id or '(unset)'}",
            f"  Status        : {progress.get('status', 'unknown')}",
            "",
            "  Contracts",
        ]
        artifacts = state.get("artifacts", {})
        for version, contract in CONTRACTS.items():
            if version == "pipeline-run.v1":
                continue
            if version in artifacts:
                lines.append(f"    [have]    {version:<24} {contract.label}")
            else:
                lines.append(f"    [missing] {version:<24} run {contract.producer}")

        phases = progress.get("phases", [])
        if phases:
            lines += ["", "  Phases"]
            for entry in phases[-12:]:
                detail = f"  {entry.get('detail')}" if entry.get("detail") else ""
                lines.append(f"    [{entry.get('status', '?'):<8}] {entry['phase']}{detail}")
        lines.append("")
        return "\n".join(lines)


# --- CLI -------------------------------------------------------------------


def _require_state(args, create: bool = False) -> RunState:
    state = RunState.discover(args.run_dir, getattr(args, "task_id", None),
                              create_if_missing=create)
    if state is None:
        print(
            "ERROR: no run directory found.\n"
            "       Pass --run-dir, export GH_RUN_DIR, or start one with:\n"
            "         run_state.py init --task-id <task-id>",
            file=sys.stderr,
        )
        sys.exit(1)
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Run-directory state for github-agent skills")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create or reuse a run directory")
    p_init.add_argument("--task-id", required=True)
    p_init.add_argument("--run-dir")
    p_init.add_argument("--set", action="append", default=[], metavar="K=V",
                        help="extra config entries; repeatable")

    p_resolve = sub.add_parser("resolve", help="print the path to an upstream contract")
    p_resolve.add_argument("--contract", required=True)
    p_resolve.add_argument("--input", help="explicit path, wins over discovery")
    p_resolve.add_argument("--run-dir")
    p_resolve.add_argument("--task-id")
    p_resolve.add_argument("--optional", action="store_true",
                           help="exit 0 with empty output when not found")

    p_record = sub.add_parser("record", help="validate and register a produced contract")
    p_record.add_argument("--contract", required=True)
    p_record.add_argument("--file", required=True, type=Path)
    p_record.add_argument("--skill", required=True)
    p_record.add_argument("--run-dir")
    p_record.add_argument("--task-id")
    p_record.add_argument("--strict", action="store_true",
                          help="reject undeclared properties instead of warning")

    for name, helptext in (("phase-start", "mark a phase running"),
                           ("phase-done", "mark a phase finished"),
                           ("phase-fail", "mark a phase failed")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--phase", required=True)
        p.add_argument("--run-dir")
        p.add_argument("--task-id")
        if name == "phase-done":
            p.add_argument("--metric", default="")
        if name == "phase-fail":
            p.add_argument("--reason", default="unknown error")

    p_show = sub.add_parser("show", help="print run state")
    p_show.add_argument("--run-dir")
    p_show.add_argument("--task-id")
    p_show.add_argument("--json", dest="as_json", action="store_true")

    args = parser.parse_args()

    if args.command == "init":
        extra = {}
        for item in args.set:
            key, _, value = item.partition("=")
            if key:
                extra[key.strip()] = value.strip()
        state = RunState.create(
            args.task_id,
            Path(args.run_dir).expanduser() if args.run_dir else None,
            extra,
        )
        print(state.path)
        return 0

    if args.command == "resolve":
        state = RunState.discover(args.run_dir, args.task_id)
        found = state.resolve(args.contract, args.input) if state else (
            Path(args.input) if args.input and Path(args.input).is_file() else None
        )
        if found:
            print(found)
            return 0
        if args.optional:
            return 0
        name = canonical(args.contract)
        print(
            f"ERROR: {name} not available.\n"
            f"       It is produced by {CONTRACTS[name].producer}. Run that skill "
            f"first, or pass --input <path>.",
            file=sys.stderr,
        )
        return 1

    if args.command == "record":
        state = _require_state(args)
        try:
            destination, drift = state.record(args.contract, args.file,
                                              args.skill, args.strict)
        except (ValueError, KeyError) as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 1
        for message in drift[:5]:
            print(f"[DRIFT] {message}", file=sys.stderr)
        if drift:
            print("[DRIFT] engine emits fields the checked-in schema does not "
                  "declare; recorded anyway (use --strict to reject)",
                  file=sys.stderr)
        print(destination)
        return 0

    if args.command in {"phase-start", "phase-done", "phase-fail"}:
        state = _require_state(args)
        if args.command == "phase-start":
            state.phase_start(args.phase)
        elif args.command == "phase-done":
            state.phase_finish(args.phase, "done", args.metric)
        else:
            state.phase_finish(args.phase, "failed", args.reason)
        return 0

    if args.command == "show":
        state = _require_state(args)
        if args.as_json:
            print(json.dumps({
                "config": state.config,
                "state": state.state,
                "progress": state.read_json(state.progress_file),
            }, ensure_ascii=False, indent=2))
        else:
            print(state.summary())
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
