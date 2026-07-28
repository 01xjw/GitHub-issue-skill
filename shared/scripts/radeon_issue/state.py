"""Atomic run state, phase results, resume, and rewind support."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PHASES: tuple[tuple[str, str], ...] = (
    ("preflight", "00-preflight"),
    ("scan", "01-scan"),
    ("screen", "02-screen"),
    ("locate", "03-locate"),
    ("reproduce", "04-reproduce"),
    ("plan", "05-plan"),
    ("implement", "06-implement"),
    ("validate", "07-validate"),
    ("publish", "08-publish"),
)
PHASE_NAMES = tuple(name for name, _ in PHASES)
PHASE_DIRS = dict(PHASES)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "__", value)


def atomic_write_json(path: Path, payload: Any, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(slots=True)
class RunState:
    path: Path

    @property
    def progress_path(self) -> Path:
        return self.path / "progress.json"

    @property
    def state_path(self) -> Path:
        return self.path / "state.json"

    @property
    def config_path(self) -> Path:
        return self.path / "config.redacted.json"

    @property
    def logs_dir(self) -> Path:
        return self.path / "logs"

    @classmethod
    def create(
        cls,
        repo: str,
        *,
        days: int = 7,
        parent: Path | None = None,
        run_dir: Path | None = None,
        config: dict[str, Any] | None = None,
    ) -> "RunState":
        if run_dir is None:
            owner, name = repo.split("/", 1)
            run_dir = (parent or Path.cwd()) / (
                f"radeon_issue_{_safe(owner)}__{_safe(name)}_{_stamp()}"
            )
        state = cls(run_dir.expanduser().resolve())
        state.path.mkdir(parents=True, exist_ok=True)
        state.logs_dir.mkdir(exist_ok=True)
        (state.path / "llm-traces" / "implement").mkdir(parents=True, exist_ok=True)
        (state.path / "llm-traces" / "validate").mkdir(parents=True, exist_ok=True)
        (state.path / "report").mkdir(exist_ok=True)
        for _, directory in PHASES:
            (state.path / "phases" / directory).mkdir(parents=True, exist_ok=True)

        existing = read_json(state.config_path, {})
        merged = {
            **existing,
            "schema_version": "radeon-run-config.v1",
            "repo": repo,
            "days": days,
            "run_dir": str(state.path),
            "created_at": existing.get("created_at", utc_now()),
            **(config or {}),
        }
        atomic_write_json(state.config_path, merged)

        if not state.progress_path.exists():
            atomic_write_json(
                state.progress_path,
                {
                    "schema_version": "radeon-progress.v1",
                    "repo": repo,
                    "status": "idle",
                    "current_phase": None,
                    "phases_completed": [],
                    "phases": {
                        name: {"status": "pending", "attempts": []}
                        for name in PHASE_NAMES
                    },
                    "updated_at": utc_now(),
                },
            )
        if not state.state_path.exists():
            atomic_write_json(
                state.state_path,
                {
                    "schema_version": "radeon-state.v1",
                    "repo": repo,
                    "run_dir": str(state.path),
                    "selected_issue": None,
                    "checkout": None,
                    "artifacts": {},
                    "history": [],
                },
            )
        return state

    @classmethod
    def open(cls, path: Path) -> "RunState":
        state = cls(path.expanduser().resolve())
        if not state.progress_path.is_file() or not state.config_path.is_file():
            raise FileNotFoundError(f"not a radeon-issue run directory: {state.path}")
        return state

    @property
    def config(self) -> dict[str, Any]:
        return read_json(self.config_path, {})

    @property
    def progress(self) -> dict[str, Any]:
        return read_json(self.progress_path, {})

    @property
    def data(self) -> dict[str, Any]:
        return read_json(self.state_path, {})

    def merge_config(self, values: dict[str, Any]) -> None:
        payload = self.config
        payload.update(values)
        atomic_write_json(self.config_path, payload)

    def phase_dir(self, phase: str) -> Path:
        if phase not in PHASE_DIRS:
            raise ValueError(f"unknown phase {phase!r}")
        return self.path / "phases" / PHASE_DIRS[phase]

    def log_path(self, phase: str) -> Path:
        index = PHASE_NAMES.index(phase)
        return self.logs_dir / f"phase_{index}_{phase}.log"

    def phase_start(self, phase: str) -> dict[str, Any]:
        progress = self.progress
        entry = progress["phases"][phase]
        attempt = {"started_at": utc_now(), "status": "running"}
        entry.setdefault("attempts", []).append(attempt)
        entry["status"] = "running"
        progress.update(
            {
                "status": "running",
                "current_phase": phase,
                "updated_at": utc_now(),
            }
        )
        atomic_write_json(self.progress_path, progress)
        self._history("phase_start", phase=phase, attempt=len(entry["attempts"]))
        return attempt

    def phase_finish(
        self,
        phase: str,
        *,
        status: str,
        outputs: dict[str, Any] | None = None,
        metrics: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        if status not in {"done", "failed", "skipped"}:
            raise ValueError(f"invalid phase status: {status}")
        result = {
            "schema_version": "radeon-phase-result.v1",
            "phase": phase,
            "status": status,
            "finished_at": utc_now(),
            "outputs": outputs or {},
            "metrics": metrics or {},
            "error": error,
            "log": str(self.log_path(phase)),
        }
        atomic_write_json(self.phase_dir(phase) / "result.json", result)

        progress = self.progress
        entry = progress["phases"][phase]
        attempts = entry.setdefault("attempts", [])
        if not attempts or attempts[-1].get("status") != "running":
            attempts.append({"started_at": utc_now(), "status": "running"})
        attempts[-1].update(
            {
                "status": status,
                "finished_at": result["finished_at"],
                "error": error,
            }
        )
        entry.update(
            {
                "status": status,
                "result": str(self.phase_dir(phase) / "result.json"),
            }
        )
        completed = [
            name
            for name in PHASE_NAMES
            if progress["phases"][name]["status"] in {"done", "skipped"}
        ]
        progress.update(
            {
                "phases_completed": completed,
                "current_phase": phase if status == "failed" else None,
                "status": "failed" if status == "failed" else "idle",
                "updated_at": utc_now(),
            }
        )
        atomic_write_json(self.progress_path, progress)
        self._history(
            "phase_finish", phase=phase, status=status, outputs=outputs or {}, error=error
        )
        return result

    def set_value(self, key: str, value: Any) -> None:
        payload = self.data
        payload[key] = value
        payload.setdefault("history", []).append(
            {"at": utc_now(), "event": "state_update", "key": key}
        )
        atomic_write_json(self.state_path, payload)

    def record_artifact(self, name: str, path: Path) -> None:
        payload = self.data
        payload.setdefault("artifacts", {})[name] = str(path.resolve())
        payload.setdefault("history", []).append(
            {
                "at": utc_now(),
                "event": "artifact",
                "name": name,
                "path": str(path.resolve()),
            }
        )
        atomic_write_json(self.state_path, payload)

    def _history(self, event: str, **fields: Any) -> None:
        payload = self.data
        payload.setdefault("history", []).append(
            {"at": utc_now(), "event": event, **fields}
        )
        atomic_write_json(self.state_path, payload)

    def rewind(self, phase: str) -> None:
        if phase not in PHASE_NAMES:
            raise ValueError(
                f"unknown phase {phase!r}; choose from {', '.join(PHASE_NAMES)}"
            )
        progress = self.progress
        start = PHASE_NAMES.index(phase)
        for name in PHASE_NAMES[start:]:
            progress["phases"][name]["status"] = "pending"
            progress["phases"][name].pop("result", None)
        progress["phases_completed"] = [
            name
            for name in PHASE_NAMES[:start]
            if progress["phases"][name]["status"] in {"done", "skipped"}
        ]
        progress.update(
            {
                "status": "idle",
                "current_phase": None,
                "updated_at": utc_now(),
            }
        )
        atomic_write_json(self.progress_path, progress)
        self._history("rewind", from_phase=phase)

    def next_phase(self, from_phase: str | None = None) -> str | None:
        if from_phase:
            if from_phase not in PHASE_NAMES:
                raise ValueError(
                    f"unknown phase {from_phase!r}; choose from {', '.join(PHASE_NAMES)}"
                )
            return from_phase
        progress = self.progress
        current = progress.get("current_phase")
        if progress.get("status") == "failed" and current in PHASE_NAMES:
            return str(current)
        for name in PHASE_NAMES:
            if progress["phases"][name]["status"] not in {"done", "skipped"}:
                return name
        return None
