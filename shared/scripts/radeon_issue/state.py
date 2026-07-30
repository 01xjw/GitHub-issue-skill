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

REVIEW_PHASES: tuple[tuple[str, str], ...] = (
    ("collect", "00-collect"),
    ("classify", "01-classify"),
    ("report", "02-report"),
)
END_TO_END_PHASES: tuple[tuple[str, str], ...] = (
    ("eligibility", "00-eligibility"),
    ("selection", "01-selection"),
    ("solve", "02-solve"),
    ("report", "03-report"),
)
MODE_PHASES: dict[str, tuple[tuple[str, str], ...]] = {
    "issue": PHASES,
    "interactive": PHASES,
    "reviewer": REVIEW_PHASES,
    "end_to_end": END_TO_END_PHASES,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "__", value)


def atomic_write_json(path: Path, payload: Any, *, mode: int = 0o600) -> None:
    atomic_write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        mode=mode,
    )


def atomic_write_text(path: Path, text: str, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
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
        repo: str | None,
        *,
        mode: str = "issue",
        repos: list[str] | tuple[str, ...] | None = None,
        days: int = 7,
        parent: Path | None = None,
        run_dir: Path | None = None,
        config: dict[str, Any] | None = None,
    ) -> "RunState":
        if mode not in MODE_PHASES:
            raise ValueError(
                f"unknown run mode {mode!r}; choose from {', '.join(MODE_PHASES)}"
            )
        selected_phases = MODE_PHASES[mode]
        phase_names = tuple(name for name, _ in selected_phases)
        phase_dirs = dict(selected_phases)
        repo_values = list(dict.fromkeys(str(value).strip() for value in (repos or []) if str(value).strip()))
        if repo and repo not in repo_values:
            repo_values.insert(0, repo)
        if not repo and len(repo_values) == 1:
            repo = repo_values[0]
        if mode in {"issue", "interactive"} and not repo:
            raise ValueError(f"{mode} mode requires one repository")
        if run_dir is None:
            if mode in {"issue", "interactive"}:
                assert repo is not None
                owner, name = repo.split("/", 1)
                prefix = "radeon_interactive" if mode == "interactive" else "radeon_issue"
                name_part = f"{_safe(owner)}__{_safe(name)}"
            elif mode == "reviewer":
                prefix, name_part = "radeon_review", f"{len(repo_values)}repos"
            else:
                prefix, name_part = "radeon_solve", f"{len(repo_values)}issues"
            run_dir = (parent or Path.cwd()) / f"{prefix}_{name_part}_{_stamp()}"
        state = cls(run_dir.expanduser().resolve())
        state.path.mkdir(parents=True, exist_ok=True)
        state.logs_dir.mkdir(exist_ok=True)
        (state.path / "llm-traces" / "implement").mkdir(parents=True, exist_ok=True)
        (state.path / "llm-traces" / "validate").mkdir(parents=True, exist_ok=True)
        (state.path / "report").mkdir(exist_ok=True)
        for _, directory in selected_phases:
            (state.path / "phases" / directory).mkdir(parents=True, exist_ok=True)

        existing = read_json(state.config_path, {})
        merged = {
            **existing,
            "schema_version": "radeon-run-config.v1",
            "repo": repo,
            "repos": repo_values,
            "mode": mode,
            "phase_order": list(phase_names),
            "phase_dirs": phase_dirs,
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
                    "repos": repo_values,
                    "mode": mode,
                    "phase_order": list(phase_names),
                    "status": "idle",
                    "current_phase": None,
                    "phases_completed": [],
                    "phases": {
                        name: {"status": "pending", "attempts": []}
                        for name in phase_names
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
                    "repos": repo_values,
                    "mode": mode,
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

    @property
    def mode(self) -> str:
        return str(self.config.get("mode") or "issue")

    @property
    def phase_names(self) -> tuple[str, ...]:
        configured = self.config.get("phase_order")
        if isinstance(configured, list) and configured and all(
            isinstance(name, str) and name for name in configured
        ):
            return tuple(configured)
        progress_order = self.progress.get("phase_order")
        if isinstance(progress_order, list) and progress_order:
            return tuple(str(name) for name in progress_order)
        return PHASE_NAMES

    @property
    def phase_dirs(self) -> dict[str, str]:
        configured = self.config.get("phase_dirs")
        if isinstance(configured, dict):
            result = {
                str(name): str(directory)
                for name, directory in configured.items()
                if str(name) and str(directory)
            }
            if set(self.phase_names) <= set(result):
                return result
        if self.mode in MODE_PHASES:
            return dict(MODE_PHASES[self.mode])
        return dict(PHASE_DIRS)

    def phase_dir(self, phase: str) -> Path:
        directories = self.phase_dirs
        if phase not in directories:
            raise ValueError(f"unknown phase {phase!r}")
        return self.path / "phases" / directories[phase]

    def log_path(self, phase: str) -> Path:
        index = self.phase_names.index(phase)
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
            for name in self.phase_names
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
        phase_names = self.phase_names
        if phase not in phase_names:
            raise ValueError(
                f"unknown phase {phase!r}; choose from {', '.join(phase_names)}"
            )
        progress = self.progress
        start = phase_names.index(phase)
        for name in phase_names[start:]:
            progress["phases"][name]["status"] = "pending"
            progress["phases"][name].pop("result", None)
        progress["phases_completed"] = [
            name
            for name in phase_names[:start]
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
        phase_names = self.phase_names
        if from_phase:
            if from_phase not in phase_names:
                raise ValueError(
                    f"unknown phase {from_phase!r}; choose from {', '.join(phase_names)}"
                )
            return from_phase
        progress = self.progress
        current = progress.get("current_phase")
        if progress.get("status") == "failed" and current in phase_names:
            return str(current)
        for name in phase_names:
            if progress["phases"][name]["status"] not in {"done", "skipped"}:
                return name
        return None
