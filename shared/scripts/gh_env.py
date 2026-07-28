#!/usr/bin/env python3
"""Locate the github-agent engine and report whether the suite can drive it.

The skills carry no pipeline logic; they shell out to the `github-agent` CLI
shipped by github-agent-project. Everything downstream depends on finding that
engine, so this module is the single place that resolves it and the single
place that decides whether a run may start.

Usage:
    gh_env.py --check                 # full preflight report, exit 1 on FAIL
    gh_env.py --check --json          # same, machine readable
    gh_env.py --print root|bin|schemas|argv
    gh_env.py --require github,llm    # gate on specific capabilities
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_DIR_NAMES = ("github-agent-project",)
PROJECT_MARKERS = ("schemas", "src/github_agent")
TOKEN_VARS = ("GITHUB_FINE_GRAINED_TOKEN", "GITHUB_TOKEN", "GH_TOKEN")

OK, WARN, FAIL = "OK", "WARN", "FAIL"


class Preflight:
    """One preflight line: a capability, its state, and how to fix it."""

    def __init__(self, name: str, state: str, detail: str, remedy: str = "") -> None:
        self.name = name
        self.state = state
        self.detail = detail
        self.remedy = remedy

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "state": self.state,
            "detail": self.detail,
            "remedy": self.remedy,
        }


# --- engine discovery ------------------------------------------------------


def _looks_like_project(path: Path) -> bool:
    return all((path / marker).exists() for marker in PROJECT_MARKERS)


def resolve_project_root(explicit: str | None = None) -> Path | None:
    """Find github-agent-project.

    Order: explicit argument, GH_PROJECT_ROOT, then a walk up from this script
    and from the working directory looking for a sibling by name. Installed
    skills live under ~/.claude/skills/, so the upward walk from __file__ will
    usually miss and the CWD walk is what succeeds.
    """
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    if os.environ.get("GH_PROJECT_ROOT"):
        candidates.append(Path(os.environ["GH_PROJECT_ROOT"]).expanduser())

    for start in (Path(__file__).resolve().parent, Path.cwd().resolve()):
        for base in (start, *start.parents):
            if _looks_like_project(base):
                candidates.append(base)
            for name in PROJECT_DIR_NAMES:
                candidates.append(base / name)

    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.is_dir() and _looks_like_project(resolved):
            return resolved
    return None


def resolve_engine_argv(root: Path | None) -> list[str] | None:
    """Return the argv prefix that runs the github-agent CLI, or None.

    Prefers the project venv so the skills use the same dependency set the
    engine was installed with. Falls back to a PATH binary, then to running the
    package as a module with src/ injected onto PYTHONPATH.
    """
    if root is not None:
        venv_bin = root / ".venv" / "bin" / "github-agent"
        if venv_bin.is_file() and os.access(venv_bin, os.X_OK):
            return [str(venv_bin)]
        venv_python = root / ".venv" / "bin" / "python"
        if venv_python.is_file() and os.access(venv_python, os.X_OK):
            return [str(venv_python), "-m", "github_agent"]

    on_path = shutil.which("github-agent")
    if on_path:
        return [on_path]

    if root is not None:
        probe = subprocess.run(
            [sys.executable, "-c", "import github_agent"],
            capture_output=True,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
        )
        if probe.returncode == 0:
            return [sys.executable, "-m", "github_agent"]
    return None


def resolve_engine_python(root: Path | None) -> str:
    """Interpreter that can `import github_agent`.

    Skill scripts that read the store directly (candidate listing, selection)
    need the library, not just the CLI. Prefer the project venv; fall back to
    the current interpreter with src/ on PYTHONPATH.
    """
    if root is not None:
        venv_python = root / ".venv" / "bin" / "python"
        if venv_python.is_file() and os.access(venv_python, os.X_OK):
            return str(venv_python)
    return sys.executable


def engine_env(root: Path | None) -> dict:
    """Environment for engine subprocesses (adds src/ when running as module)."""
    env = dict(os.environ)
    if root is not None:
        src = str(root / "src")
        existing = env.get("PYTHONPATH", "")
        if src not in existing.split(os.pathsep):
            env["PYTHONPATH"] = f"{src}{os.pathsep}{existing}" if existing else src
    return env


# --- individual checks -----------------------------------------------------


def check_project(root: Path | None) -> Preflight:
    if root is None:
        return Preflight(
            "project-root",
            FAIL,
            "github-agent-project not found",
            "Set GH_PROJECT_ROOT=/path/to/github-agent-project, or run from a "
            "directory next to it.",
        )
    return Preflight("project-root", OK, str(root))


def check_engine(root: Path | None, argv: list[str] | None) -> Preflight:
    if argv is None:
        return Preflight(
            "github-agent",
            FAIL,
            "CLI not runnable",
            "cd github-agent-project && python3 -m venv .venv && "
            ".venv/bin/pip install -e '.[dev]'",
        )
    try:
        proc = subprocess.run(
            [*argv, "--help"],
            capture_output=True,
            text=True,
            timeout=60,
            env=engine_env(root),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Preflight(
            "github-agent", FAIL, f"smoke test failed: {error}",
            "Verify the install with: .venv/bin/github-agent --help",
        )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return Preflight(
            "github-agent", FAIL,
            f"--help exited {proc.returncode}: {tail[-1] if tail else 'no output'}",
            "Reinstall the engine: .venv/bin/pip install -e '.[dev]'",
        )
    stages = [s for s in ("locate", "reproduce", "fix-plan", "implement",
                          "validate", "report") if s in proc.stdout]
    if len(stages) < 6:
        missing = set(("locate", "reproduce", "fix-plan", "implement",
                       "validate", "report")) - set(stages)
        return Preflight(
            "github-agent", WARN,
            f"CLI runs but is missing stages: {', '.join(sorted(missing))}",
            "The engine may be an older revision than this skill suite.",
        )
    return Preflight("github-agent", OK, " ".join(argv))


def check_schemas(root: Path | None) -> Preflight:
    if root is None:
        return Preflight("schemas", FAIL, "no project root", "See project-root.")
    schema_dir = root / "schemas"
    found = sorted(schema_dir.glob("*.schema.json")) if schema_dir.is_dir() else []
    if not found:
        return Preflight(
            "schemas", FAIL, f"no schemas under {schema_dir}",
            "The project root resolved to the wrong directory.",
        )
    return Preflight("schemas", OK, f"{len(found)} contracts in {schema_dir}")


def check_jsonschema() -> Preflight:
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        return Preflight(
            "jsonschema", WARN, "not importable; handoff validation will be skipped",
            "pip install jsonschema  (or run the skills with the project venv)",
        )
    return Preflight("jsonschema", OK, "available")


def check_token() -> Preflight:
    for var in TOKEN_VARS:
        if os.environ.get(var):
            return Preflight("github-token", OK, f"{var} set")
    try:
        proc = subprocess.run(
            ["gh", "auth", "token", "--hostname", "github.com"],
            capture_output=True, text=True, timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return Preflight("github-token", OK, "gh auth token")
    except (OSError, subprocess.SubprocessError):
        pass
    return Preflight(
        "github-token", WARN, "no token found",
        "Needed by gh-screen (fresh scan) and gh-publish. Export GITHUB_TOKEN "
        "or run: gh auth login -h github.com -p https -w",
    )


def check_llm(root: Path | None, argv: list[str] | None) -> Preflight:
    if argv is None:
        return Preflight("llm-config", WARN, "engine unavailable", "See github-agent.")
    try:
        proc = subprocess.run(
            [*argv, "llm-check", "--output", str(root)],
            capture_output=True, text=True, timeout=120, env=engine_env(root),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Preflight("llm-config", WARN, f"llm-check failed: {error}",
                         "Needed by gh-fix-plan and gh-implement.")
    if proc.returncode != 0:
        tail = (proc.stdout or proc.stderr or "").strip().splitlines()
        return Preflight(
            "llm-config", WARN,
            tail[-1] if tail else f"llm-check exited {proc.returncode}",
            "Configure the LLM gateway, then: github-agent llm-check --ping",
        )
    return Preflight("llm-config", OK, "llm-check passed")


def check_docker() -> Preflight:
    if not shutil.which("docker"):
        return Preflight(
            "docker", WARN, "not installed",
            "Needed only for armed runs (--execute). Dry runs work without it.",
        )
    try:
        proc = subprocess.run(["docker", "info"], capture_output=True,
                              text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Preflight("docker", WARN, f"daemon probe failed: {error}",
                         "Start the Docker daemon before an armed run.")
    if proc.returncode != 0:
        return Preflight("docker", WARN, "daemon not reachable",
                         "Start the Docker daemon before an armed run.")
    return Preflight("docker", OK, "daemon reachable")


def check_gpu() -> Preflight:
    if Path("/dev/kfd").exists():
        arch = ""
        if shutil.which("rocminfo"):
            try:
                proc = subprocess.run(["rocminfo"], capture_output=True,
                                      text=True, timeout=30)
                for line in proc.stdout.splitlines():
                    if "gfx" in line and "Name:" in line:
                        arch = line.split()[-1]
                        break
            except (OSError, subprocess.TimeoutExpired):
                pass
        return Preflight("gpu", OK, f"ROCm /dev/kfd present{f' ({arch})' if arch else ''}")
    if shutil.which("nvidia-smi"):
        return Preflight("gpu", OK, "NVIDIA driver present")
    return Preflight(
        "gpu", WARN, "no ROCm or NVIDIA device detected",
        "gh-validate will report GPU evaluation as skipped.",
    )


def check_secret_exposure() -> Preflight:
    """Armed runs execute third-party code; tokens in that env are reachable."""
    present = [var for var in TOKEN_VARS if os.environ.get(var)]
    if not present:
        return Preflight("secret-hygiene", OK, "no tokens in this environment")
    return Preflight(
        "secret-hygiene", WARN,
        f"{', '.join(present)} exported in a shell that may run cloned repo code",
        "The engine passes os.environ into reproduction subprocesses. Unset "
        "tokens before an armed run, or run armed stages in a separate shell.",
    )


# --- driver ----------------------------------------------------------------

CAPABILITY_CHECKS = {
    "project": lambda ctx: check_project(ctx["root"]),
    "github": lambda ctx: check_engine(ctx["root"], ctx["argv"]),
    "schemas": lambda ctx: check_schemas(ctx["root"]),
    "jsonschema": lambda ctx: check_jsonschema(),
    "token": lambda ctx: check_token(),
    "llm": lambda ctx: check_llm(ctx["root"], ctx["argv"]),
    "docker": lambda ctx: check_docker(),
    "gpu": lambda ctx: check_gpu(),
    "secrets": lambda ctx: check_secret_exposure(),
}

DEFAULT_ORDER = ["project", "github", "schemas", "jsonschema", "token",
                 "docker", "gpu", "secrets"]


def run_checks(names: list[str], root: Path | None, argv: list[str] | None) -> list[Preflight]:
    ctx = {"root": root, "argv": argv}
    return [CAPABILITY_CHECKS[name](ctx) for name in names if name in CAPABILITY_CHECKS]


def render(results: list[Preflight]) -> str:
    width = max((len(r.name) for r in results), default=12)
    lines = ["", "  github-agent-skill preflight", "  " + "-" * 58]
    for r in results:
        lines.append(f"  [{r.state:4}] {r.name:<{width}}  {r.detail}")
        if r.remedy and r.state != OK:
            lines.append(f"         {' ' * width}  -> {r.remedy}")
    failed = sum(1 for r in results if r.state == FAIL)
    warned = sum(1 for r in results if r.state == WARN)
    lines.append("  " + "-" * 58)
    verdict = "NOT DRIVABLE" if failed else ("DRIVABLE (with warnings)" if warned else "DRIVABLE")
    lines.append(f"  {verdict}: {len(results) - failed - warned} ok, {warned} warn, {failed} fail")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve and verify the github-agent engine")
    parser.add_argument("--root", help="explicit github-agent-project path")
    parser.add_argument("--check", action="store_true", help="run the preflight report")
    parser.add_argument("--llm", action="store_true", help="include the LLM config check")
    parser.add_argument("--json", dest="as_json", action="store_true", help="machine readable")
    parser.add_argument("--print", dest="print_key",
                        choices=("root", "bin", "schemas", "argv", "python"),
                        help="print one resolved value and exit")
    parser.add_argument("--require", help="comma-separated capabilities that must not FAIL")
    args = parser.parse_args()

    root = resolve_project_root(args.root)
    argv = resolve_engine_argv(root)

    if args.print_key:
        values = {
            "root": str(root) if root else "",
            "bin": argv[0] if argv else "",
            "argv": " ".join(argv) if argv else "",
            "schemas": str(root / "schemas") if root else "",
            "python": resolve_engine_python(root),
        }
        value = values[args.print_key]
        if not value:
            print(f"ERROR: could not resolve {args.print_key}", file=sys.stderr)
            return 1
        print(value)
        return 0

    names = list(DEFAULT_ORDER)
    if args.llm:
        names.insert(names.index("token") + 1, "llm")
    if args.require:
        for name in args.require.split(","):
            name = name.strip()
            if name and name not in names:
                names.append(name)

    results = run_checks(names, root, argv)

    if args.as_json:
        print(json.dumps({
            "root": str(root) if root else None,
            "argv": argv,
            "checks": [r.as_dict() for r in results],
        }, indent=2))
    else:
        print(render(results))

    hard_fail = any(r.state == FAIL for r in results)
    if args.require:
        required = {n.strip() for n in args.require.split(",") if n.strip()}
        hard_fail = hard_fail or any(
            r.state == FAIL for r in results if r.name in required
        )
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
