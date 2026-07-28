"""The standalone nine-phase RX 7900 issue-to-Draft-PR pipeline."""

from __future__ import annotations

import json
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
from pathlib import Path
from typing import Any, Callable, Iterator

from .config import (
    redact_text,
    render_runtime_registry,
)
from .github_api import GitHubCLI, GitHubError, Runner, run_command
from .hardware import (
    LocalHardware,
    classify_issue,
    detect_local_hardware,
    gate_issues,
    require_gfx1100,
    write_gate_outputs,
)
from .llm import RoleClient
from .patching import (
    PatchError,
    apply_edits,
    git_diff,
    normalize_test_commands,
    rollback,
    run_tests,
    test_integrity_findings,
    write_test_report,
)
from .state import PHASE_NAMES, RunState, atomic_write_json, read_json, utc_now

SOURCE_SUFFIXES = {
    ".py", ".pyi", ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp",
    ".cu", ".cuh", ".hip", ".rs", ".go", ".java", ".toml", ".yaml", ".yml",
    ".cmake", ".sh",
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
SAFE_REPRO_BINARIES = {
    "python", "python3", "pytest", "cmake", "ninja", "make", "cargo", "ctest",
}
SHELL_OPERATOR_RE = re.compile(r"(?:&&|\|\||[|;<>&`])")


class PipelineError(RuntimeError):
    """A phase failed with an actionable, user-facing reason."""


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


class Pipeline:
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
        docker_image: str | None = None,
        publish: bool = False,
        timeout: int = 900,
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
        self.docker_image = docker_image
        self.publish = publish
        self.timeout = timeout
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
        if stop_after and stop_after not in PHASE_NAMES:
            raise ValueError(f"unknown --stop-after phase: {stop_after}")
        for phase in PHASE_NAMES[PHASE_NAMES.index(start) :]:
            self._run_phase(phase)
            if phase == stop_after:
                break
        return self.state

    def _run_phase(self, phase: str) -> None:
        index = PHASE_NAMES.index(phase)
        method = getattr(self, f"phase_{phase}")
        self.state.phase_start(phase)
        started = time.monotonic()
        with PhaseLog(self.state.log_path(phase), self.secrets) as log:
            log.write(f"=== Phase {index}/8: {phase} — STARTING ===")
            try:
                with heartbeat(log, phase):
                    outputs, metrics = method(log)
            except Exception as error:
                safe_error = redact_text(str(error), self.secrets)
                log.write(f"=== Phase {index}/8: {phase} — FAILED: {safe_error} ===")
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
                f"=== Phase {index}/8: {phase} — DONE "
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
        if self.backend == "docker" and self.execute:
            if not shutil.which("docker"):
                raise PipelineError("docker backend selected but docker is not installed")
            if not self.docker_image:
                raise PipelineError("docker backend requires --docker-image")
        require_gfx1100(self.hardware)
        github_user = self.github.auth_user()
        runtime_registry = render_runtime_registry(
            self.config, self.state.path / "agents.runtime.yaml"
        )
        env_info = {
            "schema_version": "radeon-env.v1",
            "captured_at": utc_now(),
            "hardware": self.hardware.to_dict(),
            "github_user": github_user,
            "backend": self.backend,
            "execute": self.execute,
            "external_tools": {
                name: shutil.which(name)
                for name in ("git", "gh", "docker", "rocminfo", "rocm-smi")
            },
        }
        env_path = self.state.path / "env_info.json"
        _write_json(env_path, env_info)
        self.state.set_value("github_user", github_user)
        self.state.record_artifact("env_info", env_path)
        self.state.record_artifact("agent_registry", runtime_registry)
        log.write(
            f"RX 7900 gate passed: gfx1100, GPUs={self.hardware.gpu_count}, "
            f"VRAM={self.hardware.vram_gb or 'unknown'} GiB"
        )
        return (
            {"env_info": str(env_path), "agents": str(runtime_registry)},
            {"github_user": github_user, "gpu_arch": "gfx1100"},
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
        records = gate_issues(issues, self.hardware)
        phase_dir = self.state.phase_dir("screen")
        gate_path = phase_dir / "hardware-gate.json"
        report_path = phase_dir / "report.md"
        write_gate_outputs(
            records, self.hardware, gate_path, report_path, stage="screen"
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
            raise PipelineError("RX 7900 gate rejected every issue in the scan window")

        requested = self.state.config.get("issue_number")
        if requested is not None:
            matching = [
                candidate
                for candidate in candidates
                if int(candidate.get("number") or -1) == int(requested)
            ]
            if not matching:
                raise PipelineError(
                    f"issue #{requested} is absent or rejected by the RX 7900 gate"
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
                "report": str(report_path),
            },
            {**summary, "selected": selected["number"]},
        )

    # -- phase 3 ---------------------------------------------------------

    def phase_locate(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        issue = self.state.data.get("selected_issue")
        if not isinstance(issue, dict):
            raise PipelineError("selected issue is missing; resume from screen")
        decision = classify_issue(issue, self.hardware)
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
        path_hints = set(
            match.replace("\\", "/")
            for match in re.findall(
                r"(?:[\w.-]+/)+(?:[\w.-]+\.(?:py|cpp|cc|c|h|hpp|cu|hip|rs|go))",
                text,
                re.I,
            )
        )
        symbols = set(re.findall(r"`([A-Za-z_][A-Za-z0-9_.:]{2,80})`", text))
        words = {
            word.casefold()
            for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,40}", text)
            if word.casefold() not in STOP_WORDS
        }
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

    # -- phase 4 ---------------------------------------------------------

    def phase_reproduce(self, log: PhaseLog) -> tuple[dict[str, Any], dict[str, Any]]:
        issue = self.state.data.get("selected_issue") or {}
        checkout = Path(str(self.state.data.get("checkout", "")))
        if not checkout.is_dir():
            raise PipelineError("checkout is missing; resume from locate")
        commands = self._extract_repro_commands(str(issue.get("body", "")))
        command_source = "issue"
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
                "Create a minimal baseline reproduction for this RX 7900/gfx1100 "
                "issue. For a bug, reproduce the reported failure. For a feature "
                "gap/new feature, assert the expected behavior so the baseline "
                "fails because the capability is absent. Return JSON only: "
                "{\"commands\":[[\"python3\", \"...\"]], \"expected\":\"...\", "
                "\"kind\":\"bug_failure|expected_behavior_failure\"}. Commands "
                "must be argv arrays, use only python/python3/pytest/cmake/ninja/"
                "make/cargo/ctest, contain no shell operators, and must not install "
                "system packages."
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
        commands = normalize_test_commands(response.get("commands", []))
        safe: list[list[str]] = []
        for command in commands:
            if not command or Path(command[0]).name not in SAFE_REPRO_BINARIES:
                raise PipelineError(
                    "generated reproduction command uses a forbidden executable"
                )
            if any(SHELL_OPERATOR_RE.search(part) for part in command):
                raise PipelineError(
                    "generated reproduction command contains a shell operator"
                )
            safe.append(command)
        return safe[:3]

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
        return commands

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
        prepared = [
            self._backend_command(command, checkout)
            for command in commands
        ]
        execution_env = _sanitized_execution_env(self.config)
        execution_env["PYTHONPYCACHEPREFIX"] = str(logs_dir / "pycache")
        results = run_tests(
            checkout,
            prepared,
            logs_dir,
            timeout=self.timeout,
            env=execution_env,
            runner=self.command_runner,
        )
        reproduced = any(not result.passed for result in results)
        return {
            "status": "reproduced" if reproduced else "not_reproduced",
            "reason": "at least one command failed" if reproduced else "all commands passed",
            "results": [result.to_dict() for result in results],
        }

    def _backend_command(self, command: list[str], checkout: Path) -> list[str]:
        if self.backend == "local":
            if command and Path(command[0]).name in {"python", "python3"}:
                return [sys.executable, *command[1:]]
            return command
        if self.backend != "docker":
            raise PipelineError(f"unsupported backend: {self.backend}")
        assert self.docker_image
        return [
            "docker",
            "run",
            "--rm",
            "--device=/dev/kfd",
            "--device=/dev/dri",
            "-v",
            f"{checkout.resolve()}:/workspace",
            "-w",
            "/workspace",
            self.docker_image,
            *command,
        ]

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
                "Plan is blocked until the issue is reproduced on the RX 7900 "
                f"baseline (current status={reproduction_status or 'missing'}). "
                "This gate applies to every difficulty level; re-run reproduce "
                "with --execute and a working baseline command."
            )
        prompt = json.dumps(
            {
                "issue": issue,
                "location": location,
                "reproduction": reproduction,
            },
            ensure_ascii=False,
        )
        plan = self.implement_client.call_json(
            system=(
                "You are the planning half of an RX 7900 Linux bug-fix agent. "
                "Return one JSON object with root_cause, approaches (array), "
                "selected_approach, target_files (array), risks (array), and "
                "validation (array). Plan only; do not emit edits. Ground every "
                "target file in the supplied location evidence."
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
        payload = {
            "schema_version": "radeon-implementation-plan.v1",
            "task_id": self.state.config.get("task_id"),
            "created_at": utc_now(),
            **plan,
        }
        path = self.state.phase_dir("plan") / "implementation-plan.v1.json"
        _write_json(path, payload)
        self.state.record_artifact("implementation_plan", path)
        log.write(
            f"Plan selected approach with {len(payload.get('target_files') or [])} target files"
        )
        return (
            {"implementation_plan": str(path)},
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
        response = self.implement_client.call_json(
            system=(
                "Implement the approved plan with minimal structured edits. "
                "Return JSON: {edits:[{path,old_string,new_string,reason}], "
                "test_commands:[[argv,...]], summary:string}. Each old_string "
                "must be a unique exact substring. Test commands must be argv "
                "arrays, never shell strings. Do not edit files outside the plan."
            ),
            user=json.dumps(
                {"plan": plan, "location": location, "files": snippets},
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

        if commands:
            execution_env = _sanitized_execution_env(self.config)
            execution_env["PYTHONPYCACHEPREFIX"] = str(
                phase_dir / "test-logs" / "pycache"
            )
            test_results = run_tests(
                checkout,
                [self._backend_command(command, checkout) for command in commands],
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
        quality_passed = test_report.get("passed") is True and not integrity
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
                    else test_report.get("reason") or "tests failed or were not run"
                ),
            }
        change_set = {
            "schema_version": "radeon-change-set.v1",
            "task_id": self.state.config.get("task_id"),
            "summary": response.get("summary", ""),
            "changed_files": changed,
            "edits": edits,
            "test_commands": commands,
            "test_report": test_report,
            "test_integrity": {
                "passed": not integrity,
                "findings": integrity,
                "ref": str(integrity_path),
            },
            "quality_gate": {"passed": quality_passed},
            "rolled_back": rolled_back,
            "feedback": feedback,
            "patch_ref": str(diff_path),
            "created_at": utc_now(),
        }
        path = phase_dir / "change-set.v1.json"
        _write_json(path, change_set)
        self.state.set_value("changed_files", changed)
        self.state.record_artifact("change_set", path)
        self.state.record_artifact("patch", diff_path)
        self.state.record_artifact("test_integrity", integrity_path)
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
            },
            {
                "changed_files": len(changed),
                "tests_passed": test_report.get("passed"),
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
        has_evidence = (
            self.execute and bool(commands) and bool(baseline_results) and bool(fixed_results)
        )
        if not has_evidence:
            fix_confirmed: bool | None = None
        else:
            fix_confirmed = bool(
                self.hardware.exact_gfx1100
                and baseline_failed
                and fixed_succeeded
                and test_passed
                and integrity_passed
            )
        deterministic = {
            "target_gfx1100": self.hardware.exact_gfx1100,
            "baseline_failed": baseline_failed,
            "fixed_succeeded": fixed_succeeded,
            "tests_passed": test_passed,
            "test_integrity_passed": integrity_passed,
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
        validation = read_json(
            _artifact(self.state, "phases/07-validate/validation-report.v1.json")
        )
        change_set = read_json(
            _artifact(self.state, "phases/06-implement/change-set.v1.json")
        )
        phase_dir = self.state.phase_dir("publish")
        body_path = phase_dir / "pr-body.md"
        body_path.write_text(
            self._pr_body(issue, change_set, validation), encoding="utf-8"
        )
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
            "pr_body_ref": str(body_path),
            "publication": publish_data,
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
    ) -> str:
        gates = validation.get("deterministic_gates") or {}
        changed = "\n".join(
            f"- `{path}`" for path in change_set.get("changed_files", [])
        ) or "- No files recorded"
        return (
            "## Summary\n\n"
            f"{change_set.get('summary') or 'Addresses the reported RX 7900 issue.'}\n\n"
            f"Closes #{issue.get('number')}.\n\n"
            "## Changed files\n\n"
            f"{changed}\n\n"
            "## Validation\n\n"
            f"- RX 7900 / gfx1100: `{gates.get('target_gfx1100')}`\n"
            f"- Baseline failed: `{gates.get('baseline_failed')}`\n"
            f"- Fixed run passed: `{gates.get('fixed_succeeded')}`\n"
            f"- Tests passed: `{gates.get('tests_passed')}`\n"
            f"- Fix confirmed: `{validation.get('fix_confirmed')}`\n\n"
            "## Disclosure\n\n"
            "This change was prepared with assistance from the radeon-issue "
            "automation and independently checked by a separately configured "
            "validation model. Maintainer review is still required.\n"
        )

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
                    f"fix: address RX 7900 issue #{issue.get('number')}",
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

    def _final_report(
        self,
        issue: dict[str, Any],
        change_set: dict[str, Any],
        validation: dict[str, Any],
        publication: dict[str, Any],
    ) -> str:
        return (
            "# Radeon Issue-to-PR 运行报告\n\n"
            f"- 仓库：`{self.state.config['repo']}`\n"
            f"- Issue：#{issue.get('number')} {issue.get('title', '')}\n"
            f"- 本机：`gfx1100`，显存 `{self.hardware.vram_gb or '未知'} GiB`\n"
            f"- 修改文件：`{len(change_set.get('changed_files', []))}`\n"
            f"- 修复确认：`{validation.get('fix_confirmed')}`\n"
            f"- 发布状态：`{publication.get('status')}`\n"
            f"- Draft PR：{publication.get('pr_url') or '未创建'}\n\n"
            "完整命令输出见 `logs/`，逐阶段结构化证据见 `phases/`。\n"
        )
