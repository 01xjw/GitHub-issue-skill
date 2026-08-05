"""Transactional structured edits and non-shell test execution."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from .github_api import CommandResult, Runner, run_command


SAFE_REPRO_BINARIES = frozenset(
    {"python", "python3", "pytest", "cmake", "ninja", "make", "cargo", "ctest"}
)
SHELL_OPERATOR_RE = re.compile(r"(?:&&|\|\||[|;<>&`])")


class PatchError(RuntimeError):
    """A proposed edit or test command was unsafe or invalid."""


@dataclass(slots=True)
class TestResult:
    command: list[str]
    returncode: int
    stdout_ref: str
    stderr_ref: str

    @property
    def passed(self) -> bool:
        return self.returncode == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "returncode": self.returncode,
            "passed": self.passed,
            "stdout_ref": self.stdout_ref,
            "stderr_ref": self.stderr_ref,
        }


def safe_path(checkout: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute():
        raise PatchError("edit path must be relative")
    root = checkout.resolve()
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise PatchError(f"edit escapes checkout: {relative}") from error
    if ".git" in Path(relative).parts:
        raise PatchError("editing .git is forbidden")
    return candidate


def validate_edits(checkout: Path, edits: list[dict[str, Any]]) -> list[tuple[Path, str, str]]:
    if not edits:
        raise PatchError("implementation returned no edits")
    validated: list[tuple[Path, str, str]] = []
    seen: set[Path] = set()
    for index, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise PatchError(f"edit {index} must be an object")
        path = safe_path(checkout, str(edit.get("path", "")))
        old = str(edit.get("old_string", ""))
        new = str(edit.get("new_string", ""))
        if not path.is_file():
            raise PatchError(f"edit target does not exist: {edit.get('path')}")
        if not old:
            raise PatchError(f"edit {index} has an empty old_string")
        content = path.read_text(encoding="utf-8")
        if content.count(old) != 1:
            raise PatchError(
                f"old_string for {edit.get('path')} must match exactly once"
            )
        if path in seen:
            raise PatchError(
                f"multiple edits to {edit.get('path')} must be combined into one edit"
            )
        seen.add(path)
        validated.append((path, old, new))
    return validated


def apply_edits(
    checkout: Path,
    edits: list[dict[str, Any]],
    snapshot_dir: Path,
) -> list[str]:
    validated = validate_edits(checkout, edits)
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    originals: dict[Path, str] = {}
    changed: list[str] = []
    try:
        for path, old, new in validated:
            relative = path.relative_to(checkout.resolve())
            content = path.read_text(encoding="utf-8")
            originals[path] = content
            backup = snapshot_dir / relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_text(content, encoding="utf-8")
            temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            temp.write_text(content.replace(old, new, 1), encoding="utf-8")
            temp.replace(path)
            changed.append(str(relative))
    except Exception:
        for path, content in originals.items():
            path.write_text(content, encoding="utf-8")
        raise
    return changed


def rollback(checkout: Path, snapshot_dir: Path) -> None:
    if not snapshot_dir.is_dir():
        return
    for source in snapshot_dir.rglob("*"):
        if source.is_file():
            relative = source.relative_to(snapshot_dir)
            destination = safe_path(checkout, str(relative))
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def normalize_test_commands(value: Any) -> list[list[str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise PatchError("test_commands must be a list of argv lists")
    commands: list[list[str]] = []
    for command in value:
        if not isinstance(command, list) or not command:
            raise PatchError("every test command must be a non-empty argv list")
        argv = [str(item) for item in command]
        if any("\x00" in item or "\n" in item for item in argv):
            raise PatchError("test command contains an invalid character")
        commands.append(argv)
    return commands


def normalize_reproduction_commands(value: Any) -> list[list[str]]:
    """Normalize reproduction argv and enforce the shared execution allowlist."""
    commands = normalize_test_commands(value)
    for command in commands:
        if Path(command[0]).name not in SAFE_REPRO_BINARIES:
            raise PatchError(
                "reproduction command uses a forbidden executable"
            )
        if any(SHELL_OPERATOR_RE.search(part) for part in command):
            raise PatchError(
                "reproduction command contains a shell operator"
            )
    return commands


def run_tests(
    checkout: Path,
    commands: list[list[str]],
    logs_dir: Path,
    *,
    timeout: int = 900,
    env: dict[str, str] | None = None,
    runner: Runner = subprocess.run,
) -> list[TestResult]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    results: list[TestResult] = []
    for index, command in enumerate(commands):
        try:
            outcome = run_command(
                command,
                cwd=checkout,
                env=env,
                timeout=timeout,
                runner=runner,
            )
        except subprocess.TimeoutExpired:
            outcome = CommandResult(124, "", f"timed out after {timeout}s\n")
        stdout_path = logs_dir / f"test_{index:02d}.stdout.log"
        stderr_path = logs_dir / f"test_{index:02d}.stderr.log"
        stdout_path.write_text(outcome.stdout, encoding="utf-8")
        stderr_path.write_text(outcome.stderr, encoding="utf-8")
        results.append(
            TestResult(
                command=command,
                returncode=outcome.returncode,
                stdout_ref=str(stdout_path),
                stderr_ref=str(stderr_path),
            )
        )
    return results


def affected_test_commands(
    checkout: Path,
    changed_files: Sequence[str],
) -> list[list[str]]:
    """Infer a conservative Python test subset from changed source paths."""
    selected: list[str] = []
    for relative in changed_files:
        path = Path(relative)
        if path.suffix != ".py":
            continue
        if path.name.startswith("test_") or "tests" in path.parts:
            selected.append(str(path))
            continue
        names = {f"test_{path.name}", f"{path.stem}_test.py"}
        candidates = [
            checkout / path.parent / name for name in names
        ]
        tests_root = checkout / "tests"
        if tests_root.is_dir():
            for name in names:
                candidates.extend(tests_root.rglob(name))
        for candidate in candidates:
            if candidate.is_file():
                selected.append(str(candidate.relative_to(checkout)))
    selected = list(dict.fromkeys(selected))
    if not selected:
        return []
    if _uses_pytest(checkout, selected):
        return [["python", "-m", "pytest", "-q", *selected]]
    return [["python", "-m", "unittest", *selected]]


def _uses_pytest(checkout: Path, test_files: Sequence[str]) -> bool:
    """Detect repository or test-file signals before requiring pytest."""
    if any(
        path.is_file()
        for path in (
            checkout / "pytest.ini",
            checkout / "conftest.py",
            checkout / "tests" / "conftest.py",
        )
    ):
        return True

    for relative in ("pyproject.toml", "setup.cfg", "tox.ini"):
        path = checkout / relative
        if path.is_file() and re.search(
            r"(?im)(?:^|\W)pytest(?:\W|$)",
            path.read_text(encoding="utf-8", errors="replace"),
        ):
            return True

    for relative in test_files:
        path = checkout / relative
        content = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"(?m)^(?:from\s+pytest\b|import\s+pytest\b)", content):
            return True
        if re.search(r"(?m)^def\s+test_[A-Za-z0-9_]*\s*\(", content):
            return True
    return False


def static_check_commands(
    checkout: Path,
    changed_files: Sequence[str],
) -> list[list[str]]:
    """Return checks that are available and appropriate for changed files."""
    commands: list[list[str]] = []
    python_files = [path for path in changed_files if Path(path).suffix == ".py"]
    native_files = [
        path
        for path in changed_files
        if Path(path).suffix.casefold()
        in {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cu", ".cuh", ".hip"}
    ]
    if python_files:
        commands.append(["python", "-m", "py_compile", *python_files])
        if shutil.which("ruff") and (
            (checkout / "pyproject.toml").is_file()
            or (checkout / "ruff.toml").is_file()
            or (checkout / ".ruff.toml").is_file()
        ):
            commands.append(["ruff", "check", *python_files])
    if native_files and shutil.which("clang-format"):
        commands.append(["clang-format", "--dry-run", "--Werror", *native_files])
    return commands


def incremental_build_commands(
    checkout: Path,
    changed_files: Sequence[str],
) -> list[list[str]]:
    """Use an existing native build tree; never invent a fresh heavy build."""
    native = any(
        Path(path).suffix.casefold()
        in {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cu", ".cuh", ".hip"}
        or Path(path).name in {"CMakeLists.txt", "Makefile"}
        for path in changed_files
    )
    if not native:
        return []
    for directory in ("build", "cmake-build-debug", "cmake-build-release"):
        build = checkout / directory
        if build.is_dir() and (build / "CMakeCache.txt").is_file():
            return [["cmake", "--build", directory, "-j2"]]
    if (checkout / "Makefile").is_file():
        return [["make", "-j2"]]
    return []


def git_diff(checkout: Path, *, runner: Runner = subprocess.run) -> str:
    result = run_command(
        ["git", "diff", "--no-ext-diff", "--binary"],
        cwd=checkout,
        runner=runner,
        timeout=120,
    )
    if result.returncode != 0:
        raise PatchError("git diff failed")
    return result.stdout


def write_test_report(path: Path, results: list[TestResult]) -> dict[str, Any]:
    payload = {
        "schema_version": "radeon-test-report.v1",
        "passed": bool(results) and all(result.passed for result in results),
        "commands": [result.to_dict() for result in results],
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def test_integrity_findings(patch: str) -> list[dict[str, str]]:
    """Flag test edits that can turn red into green without fixing code."""
    findings: list[dict[str, str]] = []
    current = ""
    removed_tolerance: dict[tuple[str, str], float] = {}
    tolerance = re.compile(
        r"\b(rtol|atol|tol|tolerance|delta|places)\s*[=:]\s*"
        r"([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)",
        re.I,
    )
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:].strip()
            continue
        if not re.search(r"(?:^|/)(?:tests?|testing)/|(?:^|/)test_", current, re.I):
            continue
        if line.startswith("-") and re.search(
            r"\b(?:assert|assertEqual|assertTrue|EXPECT_|ASSERT_)", line[1:]
        ):
            findings.append(
                {"path": current, "kind": "assertion_removed", "line": line[1:160]}
            )
        if line.startswith("+") and re.search(
            r"(?:pytest\.mark\.(?:skip|skipif|xfail)|pytest\.skip|GTEST_SKIP|DISABLED_)",
            line[1:],
        ):
            findings.append(
                {"path": current, "kind": "skip_added", "line": line[1:160]}
            )
        if not line.startswith(("+", "-")):
            continue
        for name, rendered in tolerance.findall(line[1:]):
            try:
                value = float(rendered)
            except ValueError:
                continue
            key = (current, name.casefold())
            if line.startswith("-"):
                removed_tolerance[key] = value
            elif key in removed_tolerance:
                old = removed_tolerance[key]
                looser = value < old if name.casefold() == "places" else value > old
                if looser:
                    findings.append(
                        {
                            "path": current,
                            "kind": "tolerance_widened",
                            "line": f"{name}: {old} -> {value}",
                        }
                    )
    return findings
