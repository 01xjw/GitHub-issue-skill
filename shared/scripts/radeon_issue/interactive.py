"""Atomic state for deterministic, user-driven interactive sessions.

This module records interaction only.  It deliberately does not execute the
pipeline or apply edits; callers must route recorded structured edits through
the existing patching validators and deterministic pipeline.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from .state import PHASE_NAMES, RunState, atomic_write_json, read_json, utc_now

INTERACTIVE_SESSION_SCHEMA = "interactive-session.v1"
INTERACTIVE_SESSION_FILENAME = "interactive-session.v1.json"
SESSION_STATUSES = (
    "awaiting_input",
    "running",
    "paused_for_review",
    "applying_user_edits",
    "blocked",
    "done",
    "aborted",
)

_EDIT_REQUIRED_FIELDS = frozenset({"path", "old_string", "new_string"})
_EDIT_OPTIONAL_FIELDS = frozenset({"rationale"})
_UNSET = object()


def _validate_phase(phase: Any) -> str:
    if not isinstance(phase, str) or phase not in PHASE_NAMES:
        raise ValueError(
            f"unknown interactive phase {phase!r}; choose from "
            f"{', '.join(PHASE_NAMES)}"
        )
    return phase


def _validate_status(status: Any) -> str:
    if not isinstance(status, str) or status not in SESSION_STATUSES:
        raise ValueError(
            f"invalid interactive status {status!r}; choose from "
            f"{', '.join(SESSION_STATUSES)}"
        )
    return status


def _empty_pending_user_input() -> dict[str, Any]:
    return {
        "supplements": {},
        "edits": [],
        "artifact_overrides": {},
        "approval": None,
        "note": None,
    }


def _normalise_stages(stages: Any) -> list[str]:
    if stages is None:
        return []
    if isinstance(stages, str):
        values = [stages]
    elif isinstance(stages, Mapping):
        raise ValueError("execution policy stages must be a sequence of phases")
    else:
        try:
            values = list(stages)
        except TypeError as error:
            raise ValueError(
                "execution policy stages must be a sequence of phases"
            ) from error

    normalised: list[str] = []
    for phase in values:
        valid = _validate_phase(phase)
        if valid not in normalised:
            normalised.append(valid)
    return normalised


def _normalise_execution_policy(policy: Mapping[str, Any] | None) -> dict[str, Any]:
    if policy is None:
        result: dict[str, Any] = {}
    elif isinstance(policy, Mapping):
        result = copy.deepcopy(dict(policy))
    else:
        raise ValueError("execution_policy must be an object")

    result["stages"] = _normalise_stages(result.get("stages", []))
    result.setdefault("backend", None)
    result.setdefault("publish", False)
    backend = result["backend"]
    if backend is not None and (not isinstance(backend, str) or not backend):
        raise ValueError("execution policy backend must be a non-empty string or null")
    if not isinstance(result["publish"], bool):
        raise ValueError("execution policy publish must be a boolean")
    return result


def _normalise_edit(edit: Any) -> dict[str, str]:
    if not isinstance(edit, Mapping):
        raise ValueError("each edit must be an object")

    keys = set(edit)
    missing = _EDIT_REQUIRED_FIELDS - keys
    if missing:
        raise ValueError(
            "edit is missing required field(s): " + ", ".join(sorted(missing))
        )
    unsupported = keys - _EDIT_REQUIRED_FIELDS - _EDIT_OPTIONAL_FIELDS
    if unsupported:
        raise ValueError(
            "edit contains unsupported field(s): "
            + ", ".join(sorted(str(key) for key in unsupported))
            + "; shell patches and commands are not accepted"
        )

    path = edit["path"]
    old = edit["old_string"]
    new = edit["new_string"]
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ValueError("edit path must be a non-empty string")
    if "\\" in path:
        raise ValueError("edit path must use repository-relative POSIX separators")
    relative = PurePosixPath(path)
    if relative.is_absolute() or relative == PurePosixPath(".") or ".." in relative.parts:
        raise ValueError("edit path must stay within the repository")
    if ".git" in relative.parts:
        raise ValueError("editing .git is forbidden")
    if not isinstance(old, str) or not old:
        raise ValueError("edit old_string must be a non-empty string")
    if not isinstance(new, str):
        raise ValueError("edit new_string must be a string")

    result = {"path": path, "old_string": old, "new_string": new}
    if "rationale" in edit:
        rationale = edit["rationale"]
        if not isinstance(rationale, str):
            raise ValueError("edit rationale must be a string")
        result["rationale"] = rationale
    return result


def _coerce_run_state(value: RunState | str | Path) -> RunState:
    if isinstance(value, RunState):
        return value
    path = Path(value).expanduser()
    if path.name == INTERACTIVE_SESSION_FILENAME:
        path = path.parent
    return RunState.open(path)


@dataclass(slots=True)
class InteractiveSession:
    """Persistent interaction state layered over an existing :class:`RunState`."""

    run_state: RunState

    @property
    def path(self) -> Path:
        return self.run_state.path / INTERACTIVE_SESSION_FILENAME

    @property
    def run_dir(self) -> Path:
        return self.run_state.path

    @property
    def data(self) -> dict[str, Any]:
        payload = read_json(self.path)
        if payload is None:
            raise FileNotFoundError(f"interactive session does not exist: {self.path}")
        self._validate_payload(payload)
        return payload

    @property
    def cursor(self) -> dict[str, str]:
        return copy.deepcopy(self.data["cursor"])

    @property
    def phase(self) -> str:
        return str(self.data["cursor"]["phase"])

    @property
    def status(self) -> str:
        return str(self.data["cursor"]["status"])

    @classmethod
    def create(
        cls,
        run_state: RunState | str | Path,
        *,
        issue: Any,
        mode: str = "interactive",
        phase: str = "locate",
        session_id: str | None = None,
        execution_policy: Mapping[str, Any] | None = None,
    ) -> "InteractiveSession":
        state = _coerce_run_state(run_state)
        session = cls(state)
        if session.path.exists():
            raise FileExistsError(f"interactive session already exists: {session.path}")

        valid_phase = _validate_phase(phase)
        if issue is None:
            raise ValueError("issue is required for an interactive session")
        if not isinstance(mode, str) or not mode:
            raise ValueError("mode must be a non-empty string")
        identifier = session_id or str(uuid4())
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("session_id must be a non-empty string")

        repo = state.config.get("repo")
        if not isinstance(repo, str) or not repo:
            raise ValueError("RunState config does not contain a valid repo")

        timestamp = utc_now()
        payload = {
            "schema_version": INTERACTIVE_SESSION_SCHEMA,
            "session_id": identifier,
            "run_dir": str(state.path),
            "repo": repo,
            "issue": copy.deepcopy(issue),
            "mode": mode,
            "created_at": timestamp,
            "updated_at": timestamp,
            "cursor": {
                "phase": valid_phase,
                "status": "awaiting_input",
            },
            "stage_gate": None,
            "pending_user_input": _empty_pending_user_input(),
            "execution_policy": _normalise_execution_policy(execution_policy),
            "history": [
                {
                    "at": timestamp,
                    "event": "created",
                    "phase": valid_phase,
                    "status": "awaiting_input",
                }
            ],
        }
        session._validate_payload(payload)
        atomic_write_json(session.path, payload)
        return session

    @classmethod
    def open(
        cls, run_state: RunState | str | Path
    ) -> "InteractiveSession":
        session = cls(_coerce_run_state(run_state))
        if not session.path.is_file():
            raise FileNotFoundError(f"interactive session does not exist: {session.path}")
        session._validate_payload(read_json(session.path))
        return session

    def set_gate(
        self,
        phase: str,
        gate: Mapping[str, Any] | None = None,
        *,
        status: str = "paused_for_review",
        **fields: Any,
    ) -> dict[str, Any]:
        """Publish a review gate without running the corresponding phase."""

        valid_phase = _validate_phase(phase)
        valid_status = _validate_status(status)
        if valid_status not in {"paused_for_review", "blocked"}:
            raise ValueError("a stage gate status must be paused_for_review or blocked")
        if gate is not None and not isinstance(gate, Mapping):
            raise ValueError("stage_gate must be an object")

        payload = self.data
        self._ensure_mutable(payload)
        previous_status = payload["cursor"]["status"]
        gate_payload = copy.deepcopy(dict(gate or {}))
        gate_payload.update(copy.deepcopy(fields))
        supplied_phase = gate_payload.get("phase")
        if supplied_phase is not None and supplied_phase != valid_phase:
            raise ValueError("stage_gate phase does not match the requested phase")
        gate_payload["phase"] = valid_phase

        payload["cursor"] = {"phase": valid_phase, "status": valid_status}
        payload["stage_gate"] = gate_payload
        payload["pending_user_input"] = _empty_pending_user_input()
        return self._commit(
            payload,
            "shown",
            previous_status=previous_status,
            event_phase=valid_phase,
            gate=gate_payload,
        )

    def record_supplement(
        self,
        supplement: Mapping[str, Any],
        *,
        phase: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Record typed user context to be consumed by a later deterministic step."""

        if not isinstance(supplement, Mapping) or not supplement:
            raise ValueError("supplement must be a non-empty object")
        if any(not isinstance(key, str) or not key for key in supplement):
            raise ValueError("supplement keys must be non-empty strings")
        if note is not None and not isinstance(note, str):
            raise ValueError("supplement note must be a string or null")

        payload = self.data
        self._require_status(
            payload,
            {
                "awaiting_input",
                "paused_for_review",
                "applying_user_edits",
                "blocked",
            },
            "record a supplement",
        )
        current_phase = payload["cursor"]["phase"]
        if phase is not None and _validate_phase(phase) != current_phase:
            raise ValueError("supplement phase must match the session cursor")

        previous_status = payload["cursor"]["status"]
        values = copy.deepcopy(dict(supplement))
        pending = payload["pending_user_input"]
        pending["supplements"].update(values)
        pending["approval"] = None
        pending["note"] = note
        payload["cursor"]["status"] = "awaiting_input"
        return self._commit(
            payload,
            "supplemented",
            previous_status=previous_status,
            event_phase=current_phase,
            supplement=values,
            note=note,
        )

    def record_edit(
        self,
        edit: Mapping[str, Any] | Iterable[Mapping[str, Any]],
        *,
        phase: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Record structured search/replace edits; shell patches are rejected."""

        if isinstance(edit, Mapping):
            candidates = [edit]
        elif isinstance(edit, (str, bytes)):
            raise ValueError("edits must be structured objects, not shell patch text")
        else:
            try:
                candidates = list(edit)
            except TypeError as error:
                raise ValueError("edits must be an object or sequence of objects") from error
        if not candidates:
            raise ValueError("at least one edit is required")
        edits = [_normalise_edit(candidate) for candidate in candidates]
        if note is not None and not isinstance(note, str):
            raise ValueError("edit note must be a string or null")

        payload = self.data
        self._require_status(
            payload,
            {
                "awaiting_input",
                "paused_for_review",
                "applying_user_edits",
                "blocked",
            },
            "record an edit",
        )
        current_phase = payload["cursor"]["phase"]
        if phase is not None and _validate_phase(phase) != current_phase:
            raise ValueError("edit phase must match the session cursor")

        pending = payload["pending_user_input"]
        existing_paths = {item["path"] for item in pending["edits"]}
        new_paths = [item["path"] for item in edits]
        if len(set(new_paths)) != len(new_paths) or existing_paths.intersection(new_paths):
            raise ValueError("multiple pending edits to one path must be combined")

        previous_status = payload["cursor"]["status"]
        pending["edits"].extend(copy.deepcopy(edits))
        pending["approval"] = None
        pending["note"] = note
        payload["cursor"]["status"] = "applying_user_edits"
        return self._commit(
            payload,
            "edited",
            previous_status=previous_status,
            event_phase=current_phase,
            edits=edits,
            note=note,
        )

    def approve(self, note: str | None = None) -> dict[str, Any]:
        """Approve the current gate and move the cursor to the next phase."""

        if note is not None and not isinstance(note, str):
            raise ValueError("approval note must be a string or null")
        payload = self.data
        self._require_status(payload, {"paused_for_review"}, "approve a gate")
        gate = payload.get("stage_gate")
        if not isinstance(gate, dict):
            raise ValueError("there is no stage gate to approve")

        reviewed_phase = _validate_phase(gate.get("phase"))
        previous_status = payload["cursor"]["status"]
        pending = payload["pending_user_input"]
        pending["approval"] = "approved"
        pending["note"] = note
        gate["decision"] = {"approval": "approved", "note": note, "at": utc_now()}

        index = PHASE_NAMES.index(reviewed_phase)
        next_phase = PHASE_NAMES[index + 1] if index + 1 < len(PHASE_NAMES) else None
        payload["cursor"] = {
            "phase": next_phase or reviewed_phase,
            "status": "awaiting_input",
        }
        return self._commit(
            payload,
            "approved",
            previous_status=previous_status,
            event_phase=reviewed_phase,
            next_phase=next_phase,
            note=note,
        )

    def reject(self, reason: str | None = None) -> dict[str, Any]:
        """Reject the current gate and block until supplement or rewind."""

        if reason is not None and not isinstance(reason, str):
            raise ValueError("rejection reason must be a string or null")
        payload = self.data
        self._require_status(
            payload, {"paused_for_review", "blocked"}, "reject a gate"
        )
        gate = payload.get("stage_gate")
        if not isinstance(gate, dict):
            raise ValueError("there is no stage gate to reject")

        reviewed_phase = _validate_phase(gate.get("phase"))
        previous_status = payload["cursor"]["status"]
        pending = payload["pending_user_input"]
        pending["approval"] = "rejected"
        pending["note"] = reason
        gate["decision"] = {
            "approval": "rejected",
            "note": reason,
            "at": utc_now(),
        }
        payload["cursor"] = {"phase": reviewed_phase, "status": "blocked"}
        return self._commit(
            payload,
            "rejected",
            previous_status=previous_status,
            event_phase=reviewed_phase,
            reason=reason,
        )

    def rewind(self, phase: str, *, reason: str | None = None) -> dict[str, Any]:
        """Rewind both the underlying run and the interactive cursor."""

        target = _validate_phase(phase)
        if reason is not None and not isinstance(reason, str):
            raise ValueError("rewind reason must be a string or null")
        payload = self.data
        if payload["cursor"]["status"] == "running":
            raise ValueError("cannot rewind while the session is running")
        if payload["cursor"]["status"] == "aborted":
            raise ValueError("cannot rewind an aborted session")

        current_phase = _validate_phase(payload["cursor"]["phase"])
        if PHASE_NAMES.index(target) > PHASE_NAMES.index(current_phase):
            raise ValueError("rewind target must not be later than the cursor phase")
        previous_status = payload["cursor"]["status"]

        self.run_state.rewind(target)
        payload["cursor"] = {"phase": target, "status": "awaiting_input"}
        payload["stage_gate"] = None
        payload["pending_user_input"] = _empty_pending_user_input()
        return self._commit(
            payload,
            "rewound",
            previous_status=previous_status,
            event_phase=target,
            from_phase=current_phase,
            reason=reason,
        )

    def arm(
        self,
        policy: Mapping[str, Any] | Iterable[str] | None = None,
        *,
        stages: Iterable[str] | None = None,
        publish: bool | None = None,
        backend: Any = _UNSET,
        **options: Any,
    ) -> dict[str, Any]:
        """Persist explicit execution/publish opt-ins without executing anything."""

        payload = self.data
        self._ensure_mutable(payload)
        previous_status = payload["cursor"]["status"]
        updated = copy.deepcopy(payload["execution_policy"])

        if policy is not None:
            if isinstance(policy, Mapping):
                updated.update(copy.deepcopy(dict(policy)))
            else:
                if stages is not None:
                    raise ValueError("stages were supplied twice")
                stages = policy
        if stages is not None:
            updated["stages"] = _normalise_stages(stages)
        if publish is not None:
            if not isinstance(publish, bool):
                raise ValueError("publish must be a boolean")
            updated["publish"] = publish
        if backend is not _UNSET:
            updated["backend"] = backend
        updated.update(copy.deepcopy(options))
        updated = _normalise_execution_policy(updated)
        payload["execution_policy"] = updated
        return self._commit(
            payload,
            "armed",
            previous_status=previous_status,
            execution_policy=updated,
        )

    def mark_running(self, phase: str | None = None) -> dict[str, Any]:
        """Mark a deterministic pipeline step as running; does not start it."""

        payload = self.data
        self._require_status(
            payload,
            {"awaiting_input", "applying_user_edits"},
            "mark the session running",
        )
        current_phase = (
            _validate_phase(phase)
            if phase is not None
            else _validate_phase(payload["cursor"]["phase"])
        )
        previous_status = payload["cursor"]["status"]
        payload["cursor"] = {"phase": current_phase, "status": "running"}
        payload["stage_gate"] = None
        return self._commit(
            payload,
            "running",
            previous_status=previous_status,
            event_phase=current_phase,
        )

    def mark_done(
        self, *, phase: str | None = None, summary: Any = None
    ) -> dict[str, Any]:
        """Mark the session complete after the caller has finished the pipeline."""

        payload = self.data
        self._require_status(
            payload,
            {"awaiting_input", "running", "paused_for_review"},
            "mark the session done",
        )
        current_phase = (
            _validate_phase(phase)
            if phase is not None
            else _validate_phase(payload["cursor"]["phase"])
        )
        previous_status = payload["cursor"]["status"]
        payload["cursor"] = {"phase": current_phase, "status": "done"}
        return self._commit(
            payload,
            "done",
            previous_status=previous_status,
            event_phase=current_phase,
            summary=copy.deepcopy(summary),
        )

    def abort(self, reason: str | None = None) -> dict[str, Any]:
        """Abort a non-terminal session while retaining all prior history."""

        if reason is not None and not isinstance(reason, str):
            raise ValueError("abort reason must be a string or null")
        payload = self.data
        self._ensure_mutable(payload)
        previous_status = payload["cursor"]["status"]
        current_phase = _validate_phase(payload["cursor"]["phase"])
        payload["cursor"]["status"] = "aborted"
        return self._commit(
            payload,
            "aborted",
            previous_status=previous_status,
            event_phase=current_phase,
            reason=reason,
        )

    def _commit(
        self,
        payload: dict[str, Any],
        event: str,
        *,
        previous_status: str,
        event_phase: str | None = None,
        **details: Any,
    ) -> dict[str, Any]:
        original_history = copy.deepcopy(payload["history"])
        timestamp = utc_now()
        entry = {
            "at": timestamp,
            "event": event,
            "phase": event_phase or payload["cursor"]["phase"],
            "from_status": previous_status,
            "status": payload["cursor"]["status"],
            **copy.deepcopy(details),
        }
        payload["history"].append(entry)
        payload["updated_at"] = timestamp
        if payload["history"][:-1] != original_history:
            raise ValueError("interactive session history must be append-only")
        self._validate_payload(payload)
        atomic_write_json(self.path, payload)
        return copy.deepcopy(payload)

    def _ensure_mutable(self, payload: Mapping[str, Any]) -> None:
        status = _validate_status(payload["cursor"]["status"])
        if status in {"done", "aborted"}:
            article = "an" if status == "aborted" else "a"
            raise ValueError(f"cannot modify {article} {status} interactive session")

    def _require_status(
        self,
        payload: Mapping[str, Any],
        allowed: set[str],
        action: str,
    ) -> None:
        status = _validate_status(payload["cursor"]["status"])
        if status not in allowed:
            raise ValueError(f"cannot {action} while session status is {status}")

    def _validate_payload(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            raise ValueError("interactive session must be a JSON object")
        required = {
            "schema_version",
            "session_id",
            "run_dir",
            "repo",
            "issue",
            "mode",
            "created_at",
            "updated_at",
            "cursor",
            "stage_gate",
            "pending_user_input",
            "execution_policy",
            "history",
        }
        missing = required - set(payload)
        if missing:
            raise ValueError(
                "interactive session is missing field(s): "
                + ", ".join(sorted(missing))
            )
        if payload["schema_version"] != INTERACTIVE_SESSION_SCHEMA:
            raise ValueError(
                f"unsupported interactive session schema: "
                f"{payload['schema_version']!r}"
            )
        for name in ("session_id", "repo", "mode", "created_at", "updated_at"):
            if not isinstance(payload[name], str) or not payload[name]:
                raise ValueError(f"interactive session {name} must be a non-empty string")
        if payload["issue"] is None:
            raise ValueError("interactive session issue is required")

        run_dir = payload["run_dir"]
        if not isinstance(run_dir, str) or not run_dir:
            raise ValueError("interactive session run_dir must be a non-empty string")
        if Path(run_dir).expanduser().resolve() != self.run_state.path:
            raise ValueError("interactive session run_dir does not match RunState")
        configured_repo = self.run_state.config.get("repo")
        if configured_repo and payload["repo"] != configured_repo:
            raise ValueError("interactive session repo does not match RunState")

        cursor = payload["cursor"]
        if not isinstance(cursor, dict):
            raise ValueError("interactive session cursor must be an object")
        _validate_phase(cursor.get("phase"))
        _validate_status(cursor.get("status"))

        gate = payload["stage_gate"]
        if gate is not None:
            if not isinstance(gate, dict):
                raise ValueError("interactive session stage_gate must be an object or null")
            _validate_phase(gate.get("phase"))

        pending = payload["pending_user_input"]
        if not isinstance(pending, dict):
            raise ValueError("pending_user_input must be an object")
        pending_required = {
            "supplements",
            "edits",
            "artifact_overrides",
            "approval",
            "note",
        }
        if pending_required - set(pending):
            raise ValueError("pending_user_input has an incomplete shape")
        if not isinstance(pending["supplements"], dict):
            raise ValueError("pending supplements must be an object")
        if not isinstance(pending["artifact_overrides"], dict):
            raise ValueError("pending artifact_overrides must be an object")
        if not isinstance(pending["edits"], list):
            raise ValueError("pending edits must be an array")
        for edit in pending["edits"]:
            _normalise_edit(edit)
        if pending["approval"] not in {None, "approved", "rejected"}:
            raise ValueError("pending approval must be approved, rejected, or null")
        if pending["note"] is not None and not isinstance(pending["note"], str):
            raise ValueError("pending note must be a string or null")

        normalised_policy = _normalise_execution_policy(payload["execution_policy"])
        if normalised_policy != payload["execution_policy"]:
            raise ValueError("execution_policy does not have its canonical shape")

        history = payload["history"]
        if not isinstance(history, list) or not history:
            raise ValueError("interactive session history must be a non-empty array")
        for entry in history:
            if not isinstance(entry, dict):
                raise ValueError("interactive session history entries must be objects")
            if not isinstance(entry.get("at"), str) or not entry["at"]:
                raise ValueError("interactive session history entry has no timestamp")
            if not isinstance(entry.get("event"), str) or not entry["event"]:
                raise ValueError("interactive session history entry has no event")
            if "phase" in entry:
                _validate_phase(entry["phase"])
            if "next_phase" in entry and entry["next_phase"] is not None:
                _validate_phase(entry["next_phase"])
            if "from_phase" in entry:
                _validate_phase(entry["from_phase"])
            if "status" in entry:
                _validate_status(entry["status"])
            if "from_status" in entry:
                _validate_status(entry["from_status"])

        try:
            json.dumps(payload, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            raise ValueError("interactive session contains non-JSON data") from error


SessionState = InteractiveSession

__all__ = [
    "INTERACTIVE_SESSION_FILENAME",
    "INTERACTIVE_SESSION_SCHEMA",
    "SESSION_STATUSES",
    "InteractiveSession",
    "SessionState",
]
