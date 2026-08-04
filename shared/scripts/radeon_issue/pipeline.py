"""The standalone nine-phase RX 7900 issue-to-Draft-PR pipeline."""

from __future__ import annotations

import json
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterator

from .config import (
    redact_text,
    render_runtime_registry,
)
from .github_api import GitHubCLI, GitHubError, Runner, run_command
from .hardware import (
    TARGET_GFX,
    LocalHardware,
    classify_issue,
    detect_local_hardware,
    gate_issues,
    require_arch,
    write_gate_outputs,
)
from .gpu_requirements import classify_gpu_requirements
from .llm import RoleClient
from .patching import (
    PatchError,
    SAFE_REPRO_BINARIES,
    SHELL_OPERATOR_RE,
    affected_test_commands,
    apply_edits,
    git_diff,
    incremental_build_commands,
    normalize_reproduction_commands,
    normalize_test_commands,
    rollback,
    run_tests,
    static_check_commands,
    test_integrity_findings,
    write_test_report,
)
from .state import PHASE_NAMES, RunState, atomic_write_json, read_json, utc_now
from .validation import (
    ValidationAdapter,
    requires_specialized_validation,
    tolerance_for,
    validate_specialized_evidence,
)

SOURCE_SUFFIXES = {
    ".py", ".pyi", ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp",
    ".cu", ".cuh", ".hip", ".rs", ".go", ".java", ".toml", ".yaml", ".yml",
    ".cmake", ".sh", ".md", ".rst", ".txt", ".json", ".jsonc", ".ini", ".cfg",
    ".ipynb",
}
SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "build", "dist", "__pycache__",
    ".mypy_cache", ".pytest_cache",
}
STOP_WORDS = {
    "about", "after", "before", "could", "error", "fails", "from", "have",
    "issue", "radeon", "rocm", "should", "that", "their", "there", "this",
    "using", "when", "where", "which", "with", "would",
}
FALLBACK_PHASE = {
    "reproduce": "locate",
    "implement": "plan",
    "validate": "plan",
}


class PipelineError(RuntimeError):
    """A phase failed with an actionable, user-facing reason."""


def _validate_plan_target_files(
    checkout: Path,
    value: Any,
) -> list[dict[str, Any]]:
    if not checkout.is_dir():
        raise PipelineError("plan target validation requires an existing checkout")
    if not isinstance(value, list) or not value:
        raise PipelineError("plan target_files must be a non-empty array")

    root = checkout.resolve()
    seen: set[str] = set()
    statuses: list[dict[str, Any]] = []
    errors: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item or item != item.strip():
            errors.append(f"{item!r}: target must be one trimmed path string")
            continue
        if "\\" in item or any(character in item for character in "()[]{}<>"):
            errors.append(f"{item!r}: target contains annotation characters")
            continue
        relative = PurePosixPath(item)
        if (
            relative.is_absolute()
            or relative == PurePosixPath(".")
            or ".." in relative.parts
            or ".git" in relative.parts
        ):
            errors.append(f"{item!r}: target must stay inside the checkout")
            continue
        rendered = relative.as_posix()
        if rendered in seen:
            errors.append(f"{item!r}: duplicate target")
            continue
        seen.add(rendered)
        candidate = (checkout / rendered).resolve()
        if not candidate.is_relative_to(root):
            errors.append(f"{item!r}: resolved target escapes the checkout")
            continue
        if candidate.exists() and not candidate.is_file():
            errors.append(f"{item!r}: target exists but is not a file")
            continue
        if not candidate.exists() and not candidate.parent.is_dir():
            errors.append(f"{item!r}: parent directory does not exist")
            continue
        statuses.append(
            {
                "path": rendered,
                "exists": candidate.is_file(),
                "new_file": not candidate.exists(),
            }
        )
    if errors:
        raise PipelineError("plan target_files are invalid: " + "; ".join(errors))
    return statuses


def _validation_gpu_requirements(
    state: RunState,
    issue: dict[str, Any],
) -> dict[str, Any]:
    """Read canonical child requirements, with legacy issue-score fallback."""
    canonical = state.data.get("gpu_requirements")
    if isinstance(canonical, dict):
        return dict(canonical)
    score = issue.get("score")
    if isinstance(score, dict) and isinstance(score.get("gpu_requirements"), dict):
        return dict(score["gpu_requirements"])
    return {}


def _planned_pr_draft(
    issue: dict[str, Any],
    plan: dict[str, Any],
    reproduction: dict[str, Any],
    compliance: dict[str, Any],
) -> str:
    targets = "\n".join(
        f"- `{path}`" for path in plan.get("target_files", [])
    )
    validation = "\n".join(
        f"- {_render_plan_value(value)}" for value in plan.get("validation", [])
    )
    risks = "\n".join(
        f"- {_render_plan_value(value)}" for value in plan.get("risks", [])
    ) or "- No additional risks recorded"
    execution = reproduction.get("execution") or {}
    title = str(issue.get("title") or f"Fix issue #{issue.get('number')}")
    body = (
        "# Draft pull request plan\n\n"
        "## Proposed title\n\n"
        f"`{title}`\n\n"
        "## Issue\n\n"
        f"Closes #{issue.get('number')}.\n\n"
        "## Problem\n\n"
        f"{plan.get('root_cause')}\n\n"
        "## Planned approach\n\n"
        f"{plan.get('selected_approach')}\n\n"
        "## Planned files\n\n"
        f"{targets}\n\n"
        "## Baseline evidence\n\n"
        f"- Status: `{execution.get('status')}`\n"
        f"- Reproduction rate: `{execution.get('repro_rate')}`\n\n"
        "## Planned validation\n\n"
        f"{validation}\n\n"
        "## Risks\n\n"
        f"{risks}\n\n"
        "## Implementation status\n\n"
        "- [ ] Apply the approved structured changes\n"
        "- [ ] Run the planned validation commands\n"
        "- [ ] Obtain independent `fix_confirmed=true`\n"
        "- [ ] Update this plan with actual changed files and results\n\n"
        "## Disclosure\n\n"
        "This change is planned with assistance from the radeon-issue automation. "
        "No code has been modified at this gate; maintainer review remains "
        "required.\n"
    )
    template = compliance.get("pr_template")
    if template:
        body += (
            "\n---\n\n## Repository PR template\n\n"
            + str(template).strip()
            + "\n"
        )
    return body


def _render_plan_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


Selector = Callable[[list[dict[str, Any]]], dict[str, Any]]
HardwareDetector = Callable[[], LocalHardware]


def _write_json(path: Path, payload: Any) -> None:
    atomic_write_json(path, payload)


def _write_jsonl(path: Path, values: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(value, ensure_ascii=False) + "\n" for value in values),
        encoding="utf-8",
    )


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise PipelineError(f"required artifact is missing: {path}")
    values = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            values.append(json.loads(line))
    return values


def _artifact(state: RunState, relative: str) -> Path:
    path = state.path / relative
    if not path.is_file():
        raise PipelineError(
            f"required artifact is missing: {path}; resume from an earlier phase"
        )
    return path


def _sanitized_execution_env(config: dict[str, Any]) -> dict[str, str]:
    blocked = {
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GITHUB_FINE_GRAINED_TOKEN",
        str(config.get("implement_api_key_env", "")),
        str(config.get("validate_api_key_env", "")),
        "RADEON_ISSUE_IMPLEMENT_API_KEY",
        "RADEON_ISSUE_VALIDATE_API_KEY",
    }
    return {key: value for key, value in os.environ.items() if key not in blocked}


class PhaseLog:
    def __init__(self, path: Path, secrets: dict[str, str]) -> None:
        self.path = path
        self.secrets = secrets
        self.handle = None

    def __enter__(self) -> "PhaseLog":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a", encoding="utf-8")
        return self

    def __exit__(self, *_args: Any) -> None:
        if self.handle:
            self.handle.close()

    def write(self, message: str) -> None:
        safe = redact_text(message, self.secrets)
        rendered = f"[{datetime.now().strftime('%H:%M:%S')}] {safe}"
        print(rendered, flush=True)
        assert self.handle is not None
        self.handle.write(rendered + "\n")
        self.handle.flush()


@contextmanager
def heartbeat(log: PhaseLog, phase: str, interval: int = 30) -> Iterator[None]:
    stop = threading.Event()
    started = time.monotonic()

    def emit() -> None:
        while not stop.wait(interval):
            log.write(
                f"[heartbeat] phase={phase} elapsed={int(time.monotonic() - started)}s"
            )

    thread = threading.Thread(target=emit, name=f"heartbeat-{phase}", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=1)


class IssuePipeline:
    def __init__(
        self,
        state: RunState,
        config: dict[str, Any],
        secrets: dict[str, str],
        *,
        github: GitHubCLI | None = None,
        implement_client: RoleClient | None = None,
        validate_client: RoleClient | None = None,
        hardware_detector: HardwareDetector = detect_local_hardware,
        selector: Selector | None = None,
        command_runner: Runner = subprocess.run,
        execute: bool = False,
        backend: str = "local",
        publish: bool = False,
        timeout: int = 900,
        target_arch: str | None = None,
        repeat: int = 1,
        validation_adapter: ValidationAdapter | None = None,
        max_retries: int = 3,
        auto_retry: bool | None = None,
    ) -> None:
        self.state = state
        self.config = config
        self.secrets = secrets
        self.github = github or GitHubCLI()
        self.implement_client = implement_client
        self.validate_client = validate_client
        self.hardware_detector = hardware_detector
        self.selector = selector or self._first_selector
        self.command_runner = command_runner
        self.execute = execute
        self.backend = backend
        self.publish = publish
        self.timeout = timeout
        self.target_arch = str(
            target_arch or state.config.get("target_arch") or TARGET_GFX
        ).casefold()
        self.repeat = max(1, int(repeat))
        self.validation_adapter = validation_adapter
        self.max_retries = max(0, int(max_retries))
        self.auto_retry = self.execute if auto_retry is None else bool(auto_retry)
        self._hardware: LocalHardware | None = None

    @staticmethod
    def _first_selector(candidates: list[dict[str, Any]]) -> dict[str, Any]:
        if len(candidates) != 1:
            raise PipelineError(
                "multiple compatible issues require interactive selection or --issue"
            )
        return candidates[0]

    @property
    def hardware(self) -> LocalHardware:
        if self._hardware is None:
            self._hardware = self.hardware_detector()
        return self._hardware

    def run(
        self,
        *,
        from_phase: str | None = None,
        stop_after: str | None = None,
    ) -> RunState:
        if from_phase:
            self.state.rewind(from_phase)
        start = self.state.next_phase(from_phase)
        if start is None:
            return self.state
        phase_names = self.state.phase_names
        if stop_after and stop_after not in phase_names:
            raise ValueError(f"unknown --stop-after phase: {stop_after}")
        index = phase_names.index(start)
        retries = dict(self.state.data.get("retry_counts") or {})
        while index < len(phase_names):
            phase = phase_names[index]
            try:
                self._run_phase(phase)
            except Exception as error:
                target = FALLBACK_PHASE.get(phase)
                if not self.auto_retry or target is None:
                    raise
                index = self._retry_or_escalate(
                    phase, target, str(error), retries, phase_names
                )
                continue
            post_failure = self._post_phase_retry(phase)
            if post_failure is not None and self.auto_retry:
                target, reason = post_failure
                index = self._retry_or_escalate(
                    phase, target, reason, retries, phase_names
                )
                continue
            if phase == stop_after:
                break
            index += 1
        return self.state

    def _post_phase_retry(self, phase: str) -> tuple[str, str] | None:
        result = read_json(self.state.phase_dir(phase) / "result.json", {})
        metrics = result.get("metrics") or {}
        if phase == "reproduce" and metrics.get("status") in {
            "not_reproduced_env",
            "error",
        }:
            return "locate", f"reproduction status={metrics.get('status')}"
        if phase == "validate" and metrics.get("fix_confirmed") is False:
            return "plan", "validation did not confirm the fix"
        return None

    def _retry_or_escalate(
        self,
        phase: str,
        target: str,
        reason: str,
        retries: dict[str, Any],
        phase_names: tuple[str, ...],
    ) -> int:
        count = int(retries.get(phase, 0)) + 1
        retries[phase] = count
        self.state.set_value("retry_counts", retries)
        if count > self.max_retries:
            payload = {
                "schema_version": "radeon-escalation.v1",
                "created_at": utc_now(),
                "phase": phase,
                "attempts": count,
                "max_retries": self.max_retries,
                "reason": reason,
                "human_action_required": True,
                "next_actions": [
                    f"inspect {self.state.phase_dir(phase) / 'result.json'}",
                    f"review {self.state.path / 'attempt-history.json'}",
                    f"resume from {target} after correcting evidence or constraints",
                ],
            }
            path = self.state.path / "escalation.v1.json"
            _write_json(path, payload)
            self.state.record_artifact("escalation", path)
            raise PipelineError(
                f"{phase} exceeded max_retries={self.max_retries}; "
                "structured escalation was written"
            )
        self.state.rewind(target)
        return phase_names.index(target)

    def _run_phase(self, phase: str) -> None:
        phase_names = self.state.phase_names
        index = phase_names.index(phase)
        method = getattr(self, f"phase_{phase}")
        self.state.phase_start(phase)
        started = time.monotonic()
        with PhaseLog(self.state.log_path(phase), self.secrets) as log:
            log.write(
                f"=== Phase {index}/{len(phase_names) - 1}: {phase} — STARTING ==="
            )
            try:
                with heartbeat(log, phase):
                    outputs, metrics = method(log)
            except Exception as error:
                safe_error = redact_text(str(error), self.secrets)
                log.write(
                    f"=== Phase {index}/{len(phase_names) - 1}: "
                    f"{phase} — FAILED: {safe_error} ==="
                )
                self.state.phase_finish(
                    phase,
                    status="failed",
                    metrics={"elapsed_s": round(time.monotonic() - started, 3)},
                    error=safe_error,
                )
                raise
            metrics = {
                **metrics,
                "elapsed_s": round(time.monotonic() - started, 3),
            }
            log.write(
                f"=== Phase {index}/{len(phase_names) - 1}: {phase} — DONE "
                f"{json.dumps(metrics, ensure_ascii=False)} ==="
            )
            self.state.phase_finish(
                phase, status="done", outputs=outputs, metrics=metrics
            )

    # -- phase 0 ---------------------------------------------------------

    def phase_preflight(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        for executable in ("git", "gh"):
            if not shutil.which(executable):
                raise PipelineError(f"required executable not found: {executable}")
        if self.backend != "local":
            raise PipelineError(
                "container execution is deferred in the current product; "
                "use the local backend"
            )
        require_arch(self.hardware, self.target_arch)
        github_user = self.github.auth_user()
        runtime_registry = render_runtime_registry(
            self.config, self.state.path / "agents.runtime.yaml"
        )
        env_info = {
            "schema_version": "radeon-env.v1",
            "captured_at": utc_now(),
            "hardware": self.hardware.to_dict(),
            "target_architecture": self.target_arch,
            "github_user": github_user,
            "backend": self.backend,
            "execute": self.execute,
            "external_tools": {
                name: shutil.which(name)
                for name in ("git", "gh", "rocminfo", "rocm-smi")
            },
        }
        env_path = self.state.path / "env_info.json"
        _write_json(env_path, env_info)
        self.state.set_value("github_user", github_user)
        self.state.record_artifact("env_info", env_path)
        self.state.record_artifact("agent_registry", runtime_registry)
        log.write(
            f"Hardware gate passed: {self.target_arch}, GPUs={self.hardware.gpu_count}, "
            f"VRAM={self.hardware.vram_gb or 'unknown'} GiB"
        )
        return (
            {"env_info": str(env_path), "agents": str(runtime_registry)},
            {"github_user": github_user, "gpu_arch": self.target_arch},
        )

    # -- phase 1 ---------------------------------------------------------

    def phase_scan(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        repo = str(self.state.config["repo"])
        days = int(self.state.config.get("days", 7))
        issues, manifest = self.github.collect_open_issues(repo, days=days)
        phase_dir = self.state.phase_dir("scan")
        issues_path = phase_dir / "issues.jsonl"
        manifest_path = phase_dir / "scan-manifest.json"
        _write_jsonl(issues_path, issues)
        _write_json(manifest_path, manifest)
        self.state.record_artifact("issues", issues_path)
        self.state.record_artifact("scan_manifest", manifest_path)
        log.write(
            f"Collected {len(issues)} open issues created in the last {days} days"
        )
        return (
            {"issues": str(issues_path), "manifest": str(manifest_path)},
            {"issues": len(issues), "days": days},
        )

    # -- phase 2 ---------------------------------------------------------

    def phase_screen(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        issues = _read_jsonl(_artifact(self.state, "phases/01-scan/issues.jsonl"))
        enriched_issues: list[dict[str, Any]] = []
        requirement_rows: list[dict[str, Any]] = []
        for issue in issues:
            value = dict(issue)
            requirements = classify_gpu_requirements(value, self.hardware)
            score = dict(value.get("score") or {})
            score["gpu_requirements"] = requirements
            value["score"] = score
            enriched_issues.append(value)
            requirement_rows.append(
                {
                    "repo": value.get("repo"),
                    "number": value.get("number"),
                    "gpu_requirements": requirements,
                }
            )
        issues = enriched_issues
        records = gate_issues(
            issues, self.hardware, target_arch=self.target_arch
        )
        phase_dir = self.state.phase_dir("screen")
        requirements_path = phase_dir / "gpu-requirements.v1.json"
        _write_json(
            requirements_path,
            {
                "schema_version": "gpu-requirements.v1",
                "target_architecture": self.target_arch,
                "local_hardware": self.hardware.to_dict(),
                "records": requirement_rows,
            },
        )
        gate_path = phase_dir / "hardware-gate.json"
        report_path = phase_dir / "report.md"
        write_gate_outputs(
            records,
            self.hardware,
            gate_path,
            report_path,
            stage="screen",
            target_arch=self.target_arch,
        )
        candidates = [
            record for record in records if record["decision"]["accepted"]
        ]
        candidates_path = phase_dir / "candidates.json"
        _write_json(
            candidates_path,
            {
                "schema_version": "radeon-candidates.v1",
                "repo": self.state.config["repo"],
                "candidates": candidates,
            },
        )
        if not candidates:
            raise PipelineError(
                f"{self.target_arch} gate rejected every issue in the scan window"
            )

        requested = self.state.config.get("issue_number")
        if requested is not None:
            matching = [
                candidate
                for candidate in candidates
                if int(candidate.get("number") or -1) == int(requested)
            ]
            if not matching:
                raise PipelineError(
                    f"issue #{requested} is absent or rejected by the "
                    f"{self.target_arch} gate"
                )
            selected = matching[0]
        else:
            selected = self.selector(candidates)
        self.state.set_value("selected_issue", selected["issue"])
        self.state.set_value("hardware_classification", selected["decision"])
        task_id = (
            f"gh-{str(self.state.config['repo']).split('/', 1)[1].casefold()}-"
            f"{selected['number']}"
        )
        self.state.merge_config({"task_id": task_id, "issue_number": selected["number"]})
        self.state.record_artifact("hardware_gate", gate_path)
        self.state.record_artifact("gpu_requirements", requirements_path)
        self.state.record_artifact("candidates", candidates_path)
        log.write(
            f"Selected #{selected['number']} "
            f"({selected['decision']['classification']}): {selected['title']}"
        )
        summary = read_json(gate_path)["summary"]
        return (
            {
                "candidates": str(candidates_path),
                "hardware_gate": str(gate_path),
                "gpu_requirements": str(requirements_path),
                "report": str(report_path),
            },
            {**summary, "selected": selected["number"]},
        )

    # -- phase 3 ---------------------------------------------------------

    def phase_locate(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        issue = self.state.data.get("selected_issue")
        if not isinstance(issue, dict):
            raise PipelineError("selected issue is missing; resume from screen")
        decision = classify_issue(
            issue, self.hardware, target_arch=self.target_arch
        )
        phase_dir = self.state.phase_dir("locate")
        locate_gate = [
            {
                "number": issue.get("number"),
                "title": issue.get("title"),
                "decision": decision.to_dict(),
                "issue": issue,
            }
        ]
        gate_path = phase_dir / "hardware-gate.json"
        write_gate_outputs(
            locate_gate,
            self.hardware,
            gate_path,
            phase_dir / "hardware-gate-report.md",
            stage="locate",
            target_arch=self.target_arch,
        )
        if not decision.accepted:
            raise PipelineError(
                "Locate hardware recheck rejected the issue: "
                + "; ".join(decision.reasons)
            )

        repo = str(self.state.config["repo"])
        checkout = self.state.path / "checkout"
        self.github.clone(repo, checkout)
        candidates = self._locate_candidates(checkout, issue)
        if not candidates:
            raise PipelineError("Locate found no source files to investigate")
        plan = {
            "schema_version": "radeon-location-plan.v1",
            "task_id": self.state.config.get("task_id"),
            "repo": repo,
            "issue": {
                "number": issue.get("number"),
                "title": issue.get("title"),
                "url": issue.get("html_url"),
            },
            "hardware_gate": decision.to_dict(),
            "checkout": str(checkout),
            "candidates": candidates,
            "project_profile": self._project_profile(checkout),
            "created_at": utc_now(),
        }
        path = phase_dir / "location-plan.v1.json"
        _write_json(path, plan)
        self.state.set_value("checkout", str(checkout))
        self.state.record_artifact("location_plan", path)
        log.write(f"Located {len(candidates)} candidate files in {checkout}")
        return (
            {"location_plan": str(path), "hardware_gate": str(gate_path)},
            {"candidate_files": len(candidates)},
        )

    def _locate_candidates(
        self, checkout: Path, issue: dict[str, Any], limit: int = 30
    ) -> list[dict[str, Any]]:
        text = f"{issue.get('title', '')}\n{issue.get('body', '')}"
        interactive = self.state.data.get("interactive_input") or {}
        supplements = (
            interactive.get("supplements")
            if isinstance(interactive, dict)
            and isinstance(interactive.get("supplements"), dict)
            else {}
        )
        path_hints = set(
            match.replace("\\", "/")
            for match in re.findall(
                r"(?:[\w.-]+/)*[\w.-]+\.(?:"
                r"py|pyi|cpp|cc|c|h|hh|hpp|cu|cuh|hip|rs|go|java|"
                r"toml|ya?ml|cmake|sh|md|rst|txt|jsonc?|ini|cfg|ipynb"
                r")",
                text,
                re.I,
            )
        )
        path_hints.update(
            str(value)
            for value in supplements.get("priority_paths", [])
            if str(value)
        )
        symbols = set(re.findall(r"`([A-Za-z_][A-Za-z0-9_.:]{2,80})`", text))
        symbols.update(
            str(value) for value in supplements.get("symbols", []) if str(value)
        )
        symbols.update(
            re.findall(
                r"(?:File\s+[\"'][^\"']+[\"'],\s+line\s+\d+,\s+in\s+|"
                r"(?:at|in)\s+)([A-Za-z_][A-Za-z0-9_.:]{2,100})",
                text,
            )
        )
        words = {
            word.casefold()
            for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,40}", text)
            if word.casefold() not in STOP_WORDS
        }
        words.update(
            str(value).casefold()
            for value in supplements.get("keywords", [])
            if str(value)
        )
        scored: list[dict[str, Any]] = []
        visited = 0
        for path in checkout.rglob("*"):
            if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
                continue
            if path.suffix.casefold() not in SOURCE_SUFFIXES and path.name not in {
                "CMakeLists.txt", "Makefile",
            }:
                continue
            visited += 1
            if visited > 10000:
                break
            try:
                if path.stat().st_size > 768_000:
                    continue
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            relative = str(path.relative_to(checkout))
            lowered_path = relative.casefold()
            lowered_content = content.casefold()
            score = 0
            evidence: list[str] = []
            if relative.startswith(("csrc/", "src/amd/", "rocm/", "hip/")):
                score += 4
                evidence.append("ROCm/backend source path")
            if path.suffix.casefold() in {".cu", ".cuh", ".hip"}:
                score += 3
                evidence.append("GPU kernel source")
            macros = [
                marker
                for marker in (
                    "__HIP_PLATFORM_AMD__",
                    "USE_ROCM",
                    "ROCM_VERSION",
                    "torch.ops",
                    "PYBIND11_MODULE",
                )
                if marker.casefold() in lowered_content
            ]
            if macros:
                score += 4 * len(macros)
                evidence.append("ROCm/binding markers: " + ", ".join(macros))
            for hint in path_hints:
                if hint.casefold() in lowered_path:
                    score += 20
                    evidence.append(f"path hint: {hint}")
            for symbol in symbols:
                if symbol.casefold() in lowered_content:
                    score += 8
                    evidence.append(f"symbol: {symbol}")
            matches = [word for word in words if word in lowered_path]
            score += len(matches) * 3
            content_matches = [word for word in words if word in lowered_content][:8]
            score += len(content_matches)
            if score:
                scored.append(
                    {
                        "path": relative,
                        "score": score,
                        "evidence": evidence
                        + ([f"keywords: {', '.join(content_matches)}"] if content_matches else []),
                    }
                )
        scored.sort(key=lambda value: (-int(value["score"]), str(value["path"])))
        return scored[:limit]

    @staticmethod
    def _project_profile(checkout: Path) -> dict[str, Any]:
        build_tools: list[str] = []
        if (checkout / "pyproject.toml").is_file():
            build_tools.append("pyproject")
        if (checkout / "setup.py").is_file():
            build_tools.append("setuptools")
        if (checkout / "CMakeLists.txt").is_file():
            build_tools.append("cmake")
        if (checkout / "meson.build").is_file():
            build_tools.append("meson")
        native = any(
            path.suffix.casefold()
            in {".c", ".cc", ".cpp", ".cxx", ".cu", ".cuh", ".hip"}
            for path in checkout.rglob("*")
            if path.is_file() and not any(part in SKIP_DIRS for part in path.parts)
        )
        has_python = (checkout / "pyproject.toml").is_file() or any(
            checkout.glob("*.py")
        )
        if native and has_python:
            project_type = "python_native_extension"
        elif native:
            project_type = "native"
        elif has_python:
            project_type = "python"
        else:
            project_type = "unknown"
        return {
            "project_type": project_type,
            "build_tools": build_tools,
            "has_native_sources": native,
            "has_gpu_sources": any(
                path.suffix.casefold() in {".cu", ".cuh", ".hip"}
                for path in checkout.rglob("*")
                if path.is_file()
                and not any(part in SKIP_DIRS for part in path.parts)
            ),
        }

    # -- phase 4 ---------------------------------------------------------

    def phase_reproduce(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        issue = self.state.data.get("selected_issue") or {}
        checkout = Path(str(self.state.data.get("checkout", "")))
        if not checkout.is_dir():
            raise PipelineError("checkout is missing; resume from locate")
        interactive = self.state.data.get("interactive_input") or {}
        supplements = (
            interactive.get("supplements")
            if isinstance(interactive, dict)
            and isinstance(interactive.get("supplements"), dict)
            else {}
        )
        supplied_commands = supplements.get("commands")
        commands = (
            normalize_reproduction_commands(supplied_commands)
            if supplied_commands is not None
            else self._extract_repro_commands(str(issue.get("body", "")))
        )
        command_source = "user_supplement" if supplied_commands is not None else "issue"
        if not commands:
            commands = self._generate_repro_commands(issue)
            command_source = "implement_api"
        phase_dir = self.state.phase_dir("reproduce")
        repro_script = phase_dir / "repro.sh"
        repro_script.write_text(
            "#!/usr/bin/env bash\nset -euo pipefail\n"
            + (
                "\n".join(shlex.join(command) for command in commands) + "\n"
                if commands
                else "echo 'No safe reproduction command was found.' >&2\nexit 90\n"
            ),
            encoding="utf-8",
        )
        repro_script.chmod(0o700)
        baseline = self._execute_reproduction(commands, checkout, phase_dir / "baseline-logs")
        baseline_path = phase_dir / "baseline.json"
        _write_json(baseline_path, baseline)
        report = {
            "schema_version": "radeon-reproduction-report.v1",
            "task_id": self.state.config.get("task_id"),
            "hardware": self.hardware.to_dict(),
            "commands": commands,
            "command_source": command_source,
            "mandatory_for_plan": True,
            "execution": baseline,
            "repro_script": str(repro_script),
            "created_at": utc_now(),
        }
        report_path = phase_dir / "reproduction-report.v1.json"
        _write_json(report_path, report)
        self.state.record_artifact("reproduction_report", report_path)
        self.state.record_artifact("repro_script", repro_script)
        log.write(
            f"Reproduction status={baseline['status']} commands={len(commands)} "
            f"source={command_source}; a confirmed baseline failure is mandatory for Plan"
        )
        return (
            {
                "reproduction_report": str(report_path),
                "repro_script": str(repro_script),
                "baseline": str(baseline_path),
            },
            {
                "status": baseline["status"],
                "commands": len(commands),
                "command_source": command_source,
                "plan_unblocked": baseline["status"] == "reproduced",
            },
        )

    def _generate_repro_commands(self, issue: dict[str, Any]) -> list[list[str]]:
        """Build a failing baseline test when the issue did not provide one.

        Bug reports reproduce their failure; feature gaps/new features reproduce
        the currently missing expected behavior. Both produce a failing baseline
        that the later fixed run must turn green.
        """
        if self.implement_client is None:
            return []
        location = read_json(
            _artifact(self.state, "phases/03-locate/location-plan.v1.json")
        )
        response = self.implement_client.call_json(
            system=(
                f"Create a minimal baseline reproduction for this {self.target_arch} "
                "issue. For a bug, reproduce the reported failure. For a feature "
                "gap/new feature, assert the expected behavior so the baseline "
                "fails because the capability is absent. Return JSON only: "
                "{\"commands\":[[\"python3\", \"...\"]], \"expected\":\"...\", "
                "\"kind\":\"bug_failure|expected_behavior_failure\"}. Commands "
                "must be argv arrays, use only python/python3/pytest/cmake/ninja/"
                "make/cargo/ctest, contain no shell operators, and must not install "
                "system packages. Every argv string must be single-line and contain "
                "no newline, carriage return, or NUL characters; for python -c, "
                "encode the program as one line."
            ),
            user=json.dumps(
                {
                    "issue": issue,
                    "location": location,
                    "hardware": self.hardware.to_dict(),
                },
                ensure_ascii=False,
            ),
            temperature=0.0,
            max_tokens=4096,
        )
        if not isinstance(response, dict):
            raise PipelineError("reproduction generator must return a JSON object")
        try:
            commands = normalize_reproduction_commands(response.get("commands", []))
        except PatchError as error:
            raise PipelineError(str(error)) from error
        return commands[:3]

    def _extract_repro_commands(self, body: str) -> list[list[str]]:
        candidates: list[str] = []
        for block in re.findall(
            r"```(?:bash|sh|shell|console)?\s*\n(.*?)```", body, re.I | re.S
        ):
            for line in block.splitlines():
                stripped = line.strip()
                if stripped.startswith("$ "):
                    stripped = stripped[2:].strip()
                if stripped:
                    candidates.append(stripped)
        commands: list[list[str]] = []
        for candidate in candidates:
            if SHELL_OPERATOR_RE.search(candidate):
                continue
            try:
                argv = shlex.split(candidate)
            except ValueError:
                continue
            if argv and Path(argv[0]).name in SAFE_REPRO_BINARIES:
                commands.append(argv)
            if len(commands) >= 3:
                break
        return normalize_reproduction_commands(commands)

    def _execute_reproduction(
        self, commands: list[list[str]], checkout: Path, logs_dir: Path
    ) -> dict[str, Any]:
        if not self.execute:
            return {
                "status": "not_run",
                "reason": "run without --execute",
                "results": [],
            }
        if not commands:
            return {
                "status": "no_command",
                "reason": "no safe command extracted from issue",
                "results": [],
            }
        prepared = [self._backend_command(command, checkout) for command in commands]
        execution_env = _sanitized_execution_env(self.config)
        execution_env["PYTHONPYCACHEPREFIX"] = str(logs_dir / "pycache")
        runs: list[dict[str, Any]] = []
        flattened: list[dict[str, Any]] = []
        reproduced_runs = 0
        environment_failures = 0
        infrastructure_failures = 0
        for index in range(self.repeat):
            run_dir = logs_dir / f"run-{index + 1:02d}"
            results = run_tests(
                checkout,
                prepared,
                run_dir,
                timeout=self.timeout,
                env=execution_env,
                runner=self.command_runner,
            )
            rendered = [result.to_dict() for result in results]
            flattened.extend(rendered)
            returncodes = [result.returncode for result in results]
            environment_failed = any(code == 90 for code in returncodes)
            infrastructure_failed = any(code == 124 for code in returncodes)
            reproduced = any(
                code not in {0, 90, 124} for code in returncodes
            )
            reproduced_runs += int(reproduced)
            environment_failures += int(environment_failed)
            infrastructure_failures += int(infrastructure_failed)
            runs.append(
                {
                    "run": index + 1,
                    "reproduced": reproduced,
                    "environment_failed": environment_failed,
                    "infrastructure_failed": infrastructure_failed,
                    "results": rendered,
                }
            )
        if environment_failures:
            status = "not_reproduced_env"
            reason = "reproduction precondition was not satisfied"
        elif infrastructure_failures:
            status = "error"
            reason = "reproduction command timed out or infrastructure failed"
        elif reproduced_runs:
            status = "reproduced"
            reason = f"failure reproduced in {reproduced_runs}/{self.repeat} runs"
        else:
            status = "not_reproduced"
            reason = "all commands passed in every run"
        return {
            "status": status,
            "reason": reason,
            "repeat": self.repeat,
            "repro_rate": round(reproduced_runs / self.repeat, 3),
            "results": flattened,
            "runs": runs,
        }

    def _backend_command(self, command: list[str], checkout: Path) -> list[str]:
        if self.backend == "local":
            if command and Path(command[0]).name in {"python", "python3"}:
                return [sys.executable, *command[1:]]
            return command
        raise PipelineError(
            f"backend {self.backend!r} is not active; container execution is deferred"
        )

    # -- phase 5 ---------------------------------------------------------

    def phase_plan(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        if self.implement_client is None:
            raise PipelineError("implement API client is unavailable")
        issue = self.state.data.get("selected_issue")
        location = read_json(
            _artifact(self.state, "phases/03-locate/location-plan.v1.json")
        )
        reproduction = read_json(
            _artifact(self.state, "phases/04-reproduce/reproduction-report.v1.json")
        )
        reproduction_status = str(
            (reproduction.get("execution") or {}).get("status", "")
        )
        if reproduction_status != "reproduced":
            raise PipelineError(
                f"Plan is blocked until the issue is reproduced on the "
                f"{self.target_arch} "
                f"baseline (current status={reproduction_status or 'missing'}). "
                "This gate applies to every difficulty level; re-run reproduce "
                "with --execute and a working baseline command."
            )
        prompt = json.dumps(
            {
                "issue": issue,
                "location": location,
                "reproduction": reproduction,
                "review_record": self.state.data.get("review_record"),
                "interactive_constraints": (
                    (self.state.data.get("interactive_input") or {}).get(
                        "supplements", {}
                    )
                ),
                "previous_attempts": (
                    read_json(self.state.path / "attempt-history.json", {})
                    .get("attempts", [])
                )[-5:],
            },
            ensure_ascii=False,
        )
        porting = self._knowledge("rocm-porting.md")
        plan = self.implement_client.call_json(
            system=(
                f"You are the planning half of a ROCm/{self.target_arch} Linux "
                "bug-fix agent. "
                "Return one JSON object with root_cause, approaches (array), "
                "selected_approach, target_files (array), risks (array), and "
                "validation (array). Plan only; do not emit edits. Ground every "
                "target file in the supplied location evidence. target_files "
                "must contain exact repository-relative POSIX paths only: one "
                "path per entry, no descriptions, alternatives, annotations, or "
                "parentheses. A new file is allowed only when its exact parent "
                "directory already exists. Every approach "
                "must distinguish root_cause_fix from mitigation and state risk "
                "and estimated change size. For backend parity, use nv_reference "
                "only as a behavioral reference and preserve ROCm semantics.\n\n"
                f"ROCm porting checklist:\n{porting[:8000]}"
            ),
            user=prompt,
            temperature=0.2,
        )
        if not isinstance(plan, dict):
            raise PipelineError("plan API must return a JSON object")
        required = {"root_cause", "approaches", "selected_approach", "target_files", "validation"}
        missing = required - set(plan)
        if missing:
            raise PipelineError(f"plan response missing fields: {sorted(missing)}")
        checkout = Path(str(self.state.data.get("checkout", "")))
        target_status = _validate_plan_target_files(
            checkout,
            plan.get("target_files"),
        )
        payload = {
            "schema_version": "radeon-implementation-plan.v1",
            "task_id": self.state.config.get("task_id"),
            "evidence_status": "verified_baseline",
            "target_files_verified": True,
            "target_file_status": target_status,
            "created_at": utc_now(),
            **plan,
        }
        path = self.state.phase_dir("plan") / "implementation-plan.v1.json"
        _write_json(path, payload)
        compliance = self._contribution_policy(checkout)
        pr_draft_path = self.state.phase_dir("plan") / "pr-draft.md"
        pr_draft_path.write_text(
            _planned_pr_draft(
                dict(issue or {}),
                payload,
                reproduction,
                compliance,
            ),
            encoding="utf-8",
        )
        self.state.record_artifact("implementation_plan", path)
        self.state.record_artifact("pr_draft_plan", pr_draft_path)
        log.write(
            f"Plan selected approach with {len(payload.get('target_files') or [])} target files"
        )
        return (
            {
                "implementation_plan": str(path),
                "pr_draft": str(pr_draft_path),
            },
            {"target_files": len(payload.get("target_files") or [])},
        )

    # -- phase 6 ---------------------------------------------------------

    def phase_implement(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        if self.implement_client is None:
            raise PipelineError("implement API client is unavailable")
        checkout = Path(str(self.state.data.get("checkout", "")))
        plan = read_json(
            _artifact(self.state, "phases/05-plan/implementation-plan.v1.json")
        )
        location = read_json(
            _artifact(self.state, "phases/03-locate/location-plan.v1.json")
        )
        attempt_history_path = self.state.path / "attempt-history.json"
        attempt_history = read_json(
            attempt_history_path,
            {"schema_version": "radeon-attempt-history.v1", "attempts": []},
        )
        snippets = []
        for item in location.get("candidates", [])[:8]:
            path = checkout / str(item.get("path", ""))
            if path.is_file() and path.stat().st_size <= 256_000:
                snippets.append(
                    {
                        "path": item["path"],
                        "content": path.read_text(
                            encoding="utf-8", errors="replace"
                        )[:16000],
                    }
                )
        interactive = self.state.data.get("interactive_input") or {}
        pending_edits = (
            interactive.get("edits")
            if isinstance(interactive, dict)
            and isinstance(interactive.get("edits"), list)
            else []
        )
        if pending_edits:
            response = {
                "edits": pending_edits,
                "test_commands": (
                    interactive.get("supplements", {}).get("test_commands", [])
                    if isinstance(interactive.get("supplements"), dict)
                    else []
                ),
                "summary": "User-supplied structured edits",
            }
        else:
            response = self.implement_client.call_json(
                system=(
                    "Implement the approved plan with minimal structured edits. "
                    "Return JSON: {edits:[{path,old_string,new_string,reason}], "
                    "test_commands:[[argv,...]], summary:string}. Each old_string "
                    "must be a unique exact substring. Test commands must be argv "
                    "arrays, never shell strings. Do not edit files outside the plan."
                ),
                user=json.dumps(
                    {
                        "plan": plan,
                        "location": location,
                        "files": snippets,
                        "failed_attempts": attempt_history.get("attempts", [])[-5:],
                    },
                    ensure_ascii=False,
                ),
                temperature=0.0,
                max_tokens=16384,
            )
        if not isinstance(response, dict):
            raise PipelineError("implement API must return a JSON object")
        edits = response.get("edits")
        if not isinstance(edits, list):
            raise PipelineError("implement response requires an edits array")
        commands = normalize_test_commands(response.get("test_commands", []))
        phase_dir = self.state.phase_dir("implement")
        allowed_paths = {str(value) for value in (plan.get("target_files") or [])}
        outside = [
            str(edit.get("path", ""))
            for edit in edits
            if str(edit.get("path", "")) not in allowed_paths
        ]
        if outside:
            raise PipelineError(
                "implementation attempted files outside the approved plan: "
                + ", ".join(outside)
            )
        if not self.execute:
            diff_path = phase_dir / "patch.diff"
            diff_path.write_text("", encoding="utf-8")
            test_report = {
                "schema_version": "radeon-test-report.v1",
                "passed": None,
                "reason": "run without --execute",
                "commands": [],
            }
            _write_json(phase_dir / "test-report.json", test_report)
            change_set = {
                "schema_version": "radeon-change-set.v1",
                "task_id": self.state.config.get("task_id"),
                "summary": response.get("summary", ""),
                "status": "planned",
                "changed_files": [],
                "edits": edits,
                "test_commands": commands,
                "test_report": test_report,
                "patch_ref": str(diff_path),
                "created_at": utc_now(),
            }
            path = phase_dir / "change-set.v1.json"
            _write_json(path, change_set)
            self.state.record_artifact("change_set", path)
            self.state.record_artifact("patch", diff_path)
            log.write(
                f"Planned {len(edits)} structured edits; no files changed "
                "because --execute was not provided"
            )
            return (
                {
                    "change_set": str(path),
                    "patch": str(diff_path),
                    "test_report": str(phase_dir / "test-report.json"),
                },
                {"planned_edits": len(edits), "changed_files": 0, "tests_passed": None},
            )
        changed = apply_edits(checkout, edits, phase_dir / "snapshot")
        diff = git_diff(checkout, runner=self.command_runner)
        if not diff.strip():
            raise PipelineError("structured edits produced an empty git diff")
        diff_sha = hashlib.sha256(diff.encode("utf-8")).hexdigest()[:16]
        if any(
            str(attempt.get("diff_sha")) == diff_sha
            for attempt in attempt_history.get("attempts", [])
        ):
            rollback(checkout, phase_dir / "snapshot")
            raise PipelineError(
                "implementation generated a patch that already failed; "
                "return to Plan with the recorded feedback"
            )
        diff_path = phase_dir / "patch.diff"
        diff_path.write_text(diff, encoding="utf-8")
        integrity = test_integrity_findings(diff)
        integrity_path = phase_dir / "test-integrity.json"
        _write_json(
            integrity_path,
            {
                "schema_version": "radeon-test-integrity.v1",
                "passed": not integrity,
                "findings": integrity,
            },
        )

        execution_env = _sanitized_execution_env(self.config)
        execution_env["PYTHONPYCACHEPREFIX"] = str(
            phase_dir / "test-logs" / "pycache"
        )
        static_commands = static_check_commands(checkout, changed)
        build_commands = incremental_build_commands(checkout, changed)
        inferred_tests = affected_test_commands(checkout, changed)
        all_test_commands = list(commands)
        for command in inferred_tests:
            if command not in all_test_commands:
                all_test_commands.append(command)

        static_results = run_tests(
            checkout,
            [self._backend_command(command, checkout) for command in static_commands],
            phase_dir / "static-check-logs",
            timeout=min(self.timeout, 300),
            env=execution_env,
            runner=self.command_runner,
        )
        build_results = run_tests(
            checkout,
            [self._backend_command(command, checkout) for command in build_commands],
            phase_dir / "build-logs",
            timeout=self.timeout,
            env=execution_env,
            runner=self.command_runner,
        )
        static_report = write_test_report(
            phase_dir / "static-check-report.json", static_results
        ) if static_commands else {
            "schema_version": "radeon-test-report.v1",
            "passed": True,
            "reason": "no applicable configured static checks",
            "commands": [],
        }
        build_report = write_test_report(
            phase_dir / "build-report.json", build_results
        ) if build_commands else {
            "schema_version": "radeon-test-report.v1",
            "passed": True,
            "reason": "no existing native build tree required",
            "commands": [],
        }
        if not static_commands:
            _write_json(phase_dir / "static-check-report.json", static_report)
        if not build_commands:
            _write_json(phase_dir / "build-report.json", build_report)

        if all_test_commands:
            test_results = run_tests(
                checkout,
                [
                    self._backend_command(command, checkout)
                    for command in all_test_commands
                ],
                phase_dir / "test-logs",
                timeout=self.timeout,
                env=execution_env,
                runner=self.command_runner,
            )
            test_report = write_test_report(
                phase_dir / "test-report.json", test_results
            )
        else:
            test_report = {
                "schema_version": "radeon-test-report.v1",
                "passed": None,
                "reason": (
                    "implementation proposed no test commands"
                ),
                "commands": [],
            }
            _write_json(phase_dir / "test-report.json", test_report)
        quality_passed = (
            static_report.get("passed") is True
            and build_report.get("passed") is True
            and test_report.get("passed") is True
            and not integrity
        )
        rolled_back = False
        feedback = None
        if not quality_passed:
            rollback(checkout, phase_dir / "snapshot")
            rolled_back = True
            feedback = {
                "to_phase": "plan",
                "reason": (
                    "test integrity findings"
                    if integrity
                    else "static checks failed"
                    if static_report.get("passed") is not True
                    else "incremental build failed"
                    if build_report.get("passed") is not True
                    else test_report.get("reason") or "tests failed or were not run"
                ),
            }
        attempt = {
            "at": utc_now(),
            "diff_sha": diff_sha,
            "patch_ref": str(diff_path),
            "changed_files": changed,
            "quality_passed": quality_passed,
            "feedback": feedback,
        }
        attempt_history.setdefault("attempts", []).append(attempt)
        _write_json(attempt_history_path, attempt_history)
        self.state.record_artifact("attempt_history", attempt_history_path)
        change_set = {
            "schema_version": "radeon-change-set.v1",
            "task_id": self.state.config.get("task_id"),
            "summary": response.get("summary", ""),
            "changed_files": changed,
            "edits": edits,
            "test_commands": commands,
            "effective_test_commands": all_test_commands,
            "test_report": test_report,
            "static_checks": static_report,
            "build": build_report,
            "test_integrity": {
                "passed": not integrity,
                "findings": integrity,
                "ref": str(integrity_path),
            },
            "quality_gate": {"passed": quality_passed},
            "rolled_back": rolled_back,
            "feedback": feedback,
            "patch_ref": str(diff_path),
            "diff_sha": diff_sha,
            "created_at": utc_now(),
        }
        path = phase_dir / "change-set.v1.json"
        _write_json(path, change_set)
        self.state.set_value("changed_files", changed)
        self.state.record_artifact("change_set", path)
        self.state.record_artifact("patch", diff_path)
        self.state.record_artifact("test_integrity", integrity_path)
        self.state.record_artifact(
            "static_check_report", phase_dir / "static-check-report.json"
        )
        self.state.record_artifact("build_report", phase_dir / "build-report.json")
        log.write(
            f"Applied {len(edits)} structured edits across {len(changed)} files; "
            f"tests_passed={test_report.get('passed')} "
            f"integrity_passed={not integrity} rolled_back={rolled_back}"
        )
        if not quality_passed:
            raise PipelineError(
                "implementation quality gate failed; changes were rolled back and "
                "structured feedback was written for --from-phase plan"
            )
        return (
            {
                "change_set": str(path),
                "patch": str(diff_path),
                "test_report": str(phase_dir / "test-report.json"),
                "test_integrity": str(integrity_path),
                "static_checks": str(phase_dir / "static-check-report.json"),
                "build": str(phase_dir / "build-report.json"),
            },
            {
                "changed_files": len(changed),
                "tests_passed": test_report.get("passed"),
                "static_checks_passed": static_report.get("passed"),
                "build_passed": build_report.get("passed"),
                "integrity_passed": not integrity,
            },
        )

    # -- phase 7 ---------------------------------------------------------

    def phase_validate(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        if self.validate_client is None:
            raise PipelineError("validate API client is unavailable")
        checkout = Path(str(self.state.data.get("checkout", "")))
        reproduction = read_json(
            _artifact(self.state, "phases/04-reproduce/reproduction-report.v1.json")
        )
        change_set = read_json(
            _artifact(self.state, "phases/06-implement/change-set.v1.json")
        )
        issue = self.state.data.get("selected_issue") or {}
        baseline = dict(reproduction.get("execution") or {})
        commands = [
            [str(part) for part in command]
            for command in (reproduction.get("commands") or [])
        ]
        fixed = self._execute_reproduction(
            commands, checkout, self.state.phase_dir("validate") / "fixed-logs"
        )
        phase_dir = self.state.phase_dir("validate")
        baseline_path = phase_dir / "baseline.json"
        fixed_path = phase_dir / "fixed.json"
        _write_json(baseline_path, baseline)
        _write_json(fixed_path, fixed)

        baseline_results = baseline.get("results") or []
        fixed_results = fixed.get("results") or []
        baseline_failed = baseline.get("status") == "reproduced" and any(
            int(result.get("returncode", 0)) != 0 for result in baseline_results
        )
        fixed_succeeded = fixed.get("status") == "not_reproduced" and bool(
            fixed_results
        ) and all(int(result.get("returncode", 1)) == 0 for result in fixed_results)
        test_passed = change_set.get("test_report", {}).get("passed") is True
        integrity_passed = (
            change_set.get("test_integrity", {}).get("passed") is True
        )
        requirements = _validation_gpu_requirements(self.state, issue)
        test_types = [str(value) for value in requirements.get("test_types", [])]
        specialized_required = requires_specialized_validation(test_types)
        specialized_raw = None
        if specialized_required and self.execute and self.validation_adapter is not None:
            try:
                specialized_raw = self.validation_adapter.validate(
                    issue=issue,
                    checkout=str(checkout),
                    baseline=baseline,
                    fixed=fixed,
                    hardware=self.hardware.to_dict(),
                    requested_tests=test_types,
                )
            except Exception as error:
                specialized_raw = {
                    "status": "error",
                    "passed": False,
                    "reason": f"{type(error).__name__}: {error}",
                    "evidence_refs": [],
                }
        specialized = validate_specialized_evidence(
            specialized_raw, required=specialized_required
        )
        specialized_passed = specialized.get("passed") is True
        has_evidence = (
            self.execute and bool(commands) and bool(baseline_results) and bool(fixed_results)
        )
        if not has_evidence:
            fix_confirmed: bool | None = None
        else:
            fix_confirmed = bool(
                self.hardware.matches_target(self.target_arch)
                and baseline_failed
                and fixed_succeeded
                and test_passed
                and integrity_passed
                and (not specialized_required or specialized_passed)
            )
        deterministic = {
            "target_architecture": self.target_arch,
            "target_architecture_match": self.hardware.matches_target(
                self.target_arch
            ),
            "target_gfx1100": (
                self.hardware.exact_gfx1100
                if self.target_arch == TARGET_GFX
                else None
            ),
            "baseline_failed": baseline_failed,
            "fixed_succeeded": fixed_succeeded,
            "tests_passed": test_passed,
            "test_integrity_passed": integrity_passed,
            "specialized_validation_required": specialized_required,
            "specialized_validation_passed": (
                specialized_passed if specialized_required else True
            ),
            "has_complete_evidence": has_evidence,
            "fix_confirmed": fix_confirmed,
        }
        explanation = self.validate_client.call_json(
            system=(
                "You are an independent validator using a different provider, "
                "model family, and credential from the implementer. Explain the "
                "structured evidence only. Return JSON with assessment, risks "
                "(array), and recommendation. You cannot change fix_confirmed."
            ),
            user=json.dumps(
                {
                    "hardware": self.hardware.to_dict(),
                    "baseline": baseline,
                    "fixed": fixed,
                    "tests": change_set.get("test_report"),
                    "specialized_validation": specialized,
                    "diff": Path(str(change_set["patch_ref"])).read_text(
                        encoding="utf-8"
                    )[:30000],
                    "deterministic_verdict": deterministic,
                },
                ensure_ascii=False,
            ),
            temperature=0.0,
        )
        report = {
            "schema_version": "radeon-validation-report.v1",
            "task_id": self.state.config.get("task_id"),
            "hardware": self.hardware.to_dict(),
            "baseline_ref": str(baseline_path),
            "fixed_ref": str(fixed_path),
            "test_report_ref": str(
                self.state.phase_dir("implement") / "test-report.json"
            ),
            "deterministic_gates": deterministic,
            "specialized_validation": specialized,
            "tolerance": tolerance_for(self._dtype_hint(issue)),
            "fix_confirmed": fix_confirmed,
            "independent_assessment": explanation,
            "created_at": utc_now(),
        }
        path = phase_dir / "validation-report.v1.json"
        _write_json(path, report)
        self.state.record_artifact("validation_report", path)
        log.write(f"Independent validation fix_confirmed={fix_confirmed}")
        return (
            {
                "validation_report": str(path),
                "baseline": str(baseline_path),
                "fixed": str(fixed_path),
            },
            {"fix_confirmed": fix_confirmed},
        )

    # -- phase 8 ---------------------------------------------------------

    def phase_publish(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        issue = self.state.data.get("selected_issue") or {}
        checkout = Path(str(self.state.data.get("checkout", "")))
        validation = read_json(
            _artifact(self.state, "phases/07-validate/validation-report.v1.json")
        )
        change_set = read_json(
            _artifact(self.state, "phases/06-implement/change-set.v1.json")
        )
        phase_dir = self.state.phase_dir("publish")
        compliance = self._contribution_policy(checkout)
        body_path = phase_dir / "pr-body.md"
        body = self._pr_body(issue, change_set, validation, compliance)
        body, polish = self._polish_pr_body(body, issue, change_set, validation)
        compliance["style_polish"] = polish
        if not self._disclosure_intact(body):
            raise PipelineError("PR body is missing the mandatory agent disclosure")
        body_path.write_text(body, encoding="utf-8")
        publish_data: dict[str, Any] = {
            "requested": self.publish,
            "status": "not_requested",
            "pr_url": None,
        }
        if self.publish:
            if validation.get("fix_confirmed") is not True:
                raise PipelineError(
                    "Draft PR publication requires fix_confirmed=true evidence"
                )
            publish_data = self._publish_draft(issue, body_path)
        publish_path = phase_dir / "publish.json"
        _write_json(publish_path, publish_data)
        solution = {
            "schema_version": "radeon-solution-report.v1",
            "task_id": self.state.config.get("task_id"),
            "repo": self.state.config["repo"],
            "issue_number": issue.get("number"),
            "fix_confirmed": validation.get("fix_confirmed"),
            "changed_files": change_set.get("changed_files", []),
            "validation_ref": str(
                self.state.phase_dir("validate") / "validation-report.v1.json"
            ),
            "planned_pr_draft_ref": str(
                self.state.phase_dir("plan") / "pr-draft.md"
            ),
            "pr_body_ref": str(body_path),
            "publication": publish_data,
            "contribution_compliance": compliance,
            "created_at": utc_now(),
        }
        solution_path = phase_dir / "solution-report.v1.json"
        _write_json(solution_path, solution)
        final_path = self.state.path / "report" / "final-report.md"
        final_path.write_text(
            self._final_report(issue, change_set, validation, publish_data),
            encoding="utf-8",
        )
        self.state.record_artifact("solution_report", solution_path)
        self.state.record_artifact("final_report", final_path)
        log.write(f"Publication status={publish_data['status']}")
        return (
            {
                "solution_report": str(solution_path),
                "pr_body": str(body_path),
                "publish": str(publish_path),
                "final_report": str(final_path),
            },
            {
                "published": publish_data["status"] == "draft_pr_opened",
                "fix_confirmed": validation.get("fix_confirmed"),
            },
        )

    def _pr_body(
        self,
        issue: dict[str, Any],
        change_set: dict[str, Any],
        validation: dict[str, Any],
        compliance: dict[str, Any] | None = None,
    ) -> str:
        gates = validation.get("deterministic_gates") or {}
        changed = "\n".join(
            f"- `{path}`" for path in change_set.get("changed_files", [])
        ) or "- No files recorded"
        body = (
            "## Summary\n\n"
            f"{change_set.get('summary') or 'Addresses the reported ROCm issue.'}\n\n"
            f"Closes #{issue.get('number')}.\n\n"
            "## Changed files\n\n"
            f"{changed}\n\n"
            "## Validation\n\n"
            f"- Target architecture `{self.target_arch}`: "
            f"`{gates.get('target_architecture_match')}`\n"
            f"- Baseline failed: `{gates.get('baseline_failed')}`\n"
            f"- Fixed run passed: `{gates.get('fixed_succeeded')}`\n"
            f"- Tests passed: `{gates.get('tests_passed')}`\n"
            f"- Fix confirmed: `{validation.get('fix_confirmed')}`\n\n"
            "## Disclosure\n\n"
            "This change was prepared with assistance from the radeon-issue "
            "automation and independently checked by a separately configured "
            "validation model. Maintainer review is still required.\n"
        )
        template = (compliance or {}).get("pr_template")
        if template:
            body += (
                "\n---\n\n## Repository PR template\n\n"
                + str(template).strip()
                + "\n"
            )
        return body

    def _publish_draft(
        self, issue: dict[str, Any], body_path: Path
    ) -> dict[str, Any]:
        checkout = Path(str(self.state.data.get("checkout", "")))
        repo = str(self.state.config["repo"])
        owner = str(self.state.data.get("github_user") or self.github.auth_user())
        base = self.github.default_branch(repo)
        changed = [str(path) for path in (self.state.data.get("changed_files") or [])]
        diff_probe = run_command(
            ["git", "diff", "--quiet"],
            cwd=checkout,
            runner=self.command_runner,
            timeout=60,
        )
        if diff_probe.returncode == 1:
            branch = (
                f"radeon-issue/{issue.get('number')}-"
                f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
            )
            commands = (
                ["git", "switch", "-c", branch],
                ["git", "add", "--", *changed],
                [
                    "git",
                    "commit",
                    "-s",
                    "-m",
                    f"fix: address ROCm issue #{issue.get('number')}",
                ],
            )
            for command in commands:
                result = run_command(
                    command,
                    cwd=checkout,
                    runner=self.command_runner,
                    timeout=180,
                )
                if result.returncode != 0:
                    raise PipelineError(f"{' '.join(command[:2])} failed")
        elif diff_probe.returncode == 0:
            current = run_command(
                ["git", "branch", "--show-current"],
                cwd=checkout,
                runner=self.command_runner,
                timeout=60,
            )
            branch = current.stdout.strip()
            if current.returncode != 0 or not branch.startswith("radeon-issue/"):
                raise PipelineError(
                    "no uncommitted patch and current branch is not a prior "
                    "radeon-issue publication branch"
                )
        else:
            raise PipelineError("could not inspect checkout diff before publication")
        fork = self.github.ensure_fork(repo, owner)
        remote_url = f"https://github.com/{fork}.git"
        probe = run_command(
            ["git", "remote", "get-url", "fork"],
            cwd=checkout,
            runner=self.command_runner,
            timeout=60,
        )
        command = (
            ["git", "remote", "set-url", "fork", remote_url]
            if probe.returncode == 0
            else ["git", "remote", "add", "fork", remote_url]
        )
        if run_command(
            command, cwd=checkout, runner=self.command_runner, timeout=60
        ).returncode != 0:
            raise PipelineError("could not configure the token-free fork remote")
        pushed = run_command(
            ["git", "push", "-u", "fork", branch],
            cwd=checkout,
            runner=self.command_runner,
            timeout=600,
        )
        if pushed.returncode != 0:
            raise PipelineError("push to fork failed")
        url = self.github.open_draft_pr(
            repo=repo,
            checkout=checkout,
            branch=branch,
            base=base,
            owner=owner,
            title=str(issue.get("title") or f"Fix issue #{issue.get('number')}"),
            body_file=body_path,
        )
        return {
            "requested": True,
            "status": "draft_pr_opened",
            "repo": repo,
            "fork": fork,
            "base": base,
            "branch": branch,
            "pr_url": url,
        }

    @staticmethod
    def _contribution_policy(checkout: Path) -> dict[str, Any]:
        contributing = None
        contributing_text = ""
        for relative in (
            "CONTRIBUTING.md",
            ".github/CONTRIBUTING.md",
            "docs/CONTRIBUTING.md",
        ):
            path = checkout / relative
            if path.is_file():
                contributing = relative
                contributing_text = path.read_text(
                    encoding="utf-8", errors="replace"
                )[:20000]
                break
        template = None
        template_source = None
        for relative in (
            ".github/pull_request_template.md",
            ".github/PULL_REQUEST_TEMPLATE.md",
            "docs/pull_request_template.md",
        ):
            path = checkout / relative
            if path.is_file():
                template_source = relative
                template = path.read_text(
                    encoding="utf-8", errors="replace"
                )[:8000]
                break
        lowered = contributing_text.casefold()
        return {
            "contributing_read": contributing is not None,
            "contributing_source": contributing,
            "dco_required": (
                "developer certificate of origin" in lowered
                or "signed-off-by" in lowered
                or " dco" in lowered
            ),
            "conventional_commits": (
                "conventional commit" in lowered
                or "fix(" in contributing_text
                or "feat(" in contributing_text
            ),
            "pr_template_source": template_source,
            "pr_template_filled": template is not None,
            "pr_template": template,
        }

    @staticmethod
    def _disclosure_intact(body: str) -> bool:
        required = (
            "This change was prepared with assistance from the radeon-issue "
            "automation"
        )
        return required in body

    def _polish_pr_body(
        self,
        body: str,
        issue: dict[str, Any],
        change_set: dict[str, Any],
        validation: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        if self.implement_client is None:
            return body, {"applied": False, "reason": "implement model unavailable"}
        try:
            response = self.implement_client.call_json(
                system=(
                    "Rewrite the supplied Draft PR body in concise, natural "
                    "maintainer prose. Preserve every technical fact, changed-file "
                    "name, Issue number, validation result, repository template, "
                    "and the disclosure sentence byte-for-byte. Return JSON with "
                    "body_markdown only."
                ),
                user=json.dumps(
                    {
                        "body_markdown": body,
                        "issue_number": issue.get("number"),
                        "changed_files": change_set.get("changed_files", []),
                        "fix_confirmed": validation.get("fix_confirmed"),
                    },
                    ensure_ascii=False,
                ),
                temperature=0.5,
                max_tokens=8192,
            )
        except Exception as error:
            return body, {
                "applied": False,
                "reason": f"{type(error).__name__}: {error}",
            }
        polished = (
            response.get("body_markdown")
            if isinstance(response, dict)
            else None
        )
        if not isinstance(polished, str) or len(polished) < len(body) * 0.5:
            return body, {"applied": False, "reason": "invalid or truncated response"}
        anchors = [
            f"#{issue.get('number')}",
            *[str(value) for value in change_set.get("changed_files", [])],
            f"`{validation.get('fix_confirmed')}`",
        ]
        if not self._disclosure_intact(polished) or any(
            anchor and anchor not in polished for anchor in anchors
        ):
            return body, {
                "applied": False,
                "reason": "polish changed required facts or disclosure",
            }
        return polished, {"applied": True, "reason": None}

    def _final_report(
        self,
        issue: dict[str, Any],
        change_set: dict[str, Any],
        validation: dict[str, Any],
        publication: dict[str, Any],
    ) -> str:
        return (
            "# Radeon Issue-to-PR Run Report\n\n"
            f"- Repository: `{self.state.config['repo']}`\n"
            f"- Issue: #{issue.get('number')} {issue.get('title', '')}\n"
            f"- Local target: `{self.target_arch}`, VRAM "
            f"`{self.hardware.vram_gb or 'unknown'} GiB`\n"
            f"- Changed files: `{len(change_set.get('changed_files', []))}`\n"
            f"- Fix confirmed: `{validation.get('fix_confirmed')}`\n"
            f"- Publication status: `{publication.get('status')}`\n"
            f"- Draft PR: {publication.get('pr_url') or 'not created'}\n\n"
            "See `logs/` for complete command output and `phases/` for "
            "structured phase evidence.\n"
        )

    @staticmethod
    def _dtype_hint(issue: dict[str, Any]) -> str | None:
        text = f"{issue.get('title', '')}\n{issue.get('body', '')}".casefold()
        for name in ("bfloat16", "bf16", "float16", "fp16", "float32", "fp32", "fp8"):
            if name in text:
                return name
        return None

    @staticmethod
    def _knowledge(name: str) -> str:
        candidates = (
            Path(__file__).parent / "data" / name,
            Path.home()
            / ".claude"
            / "skills"
            / "radeon-issue-fix"
            / "references"
            / name,
        )
        for path in candidates:
            try:
                return path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
        return "No additional curated reference was installed."


Pipeline = IssuePipeline
