"""Terminal interface for the standalone ``radeon-issue`` engine."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .config import (
    ConfigError,
    configure_profile,
    load_config,
    load_secrets,
    prompt_api_key,
    require_configuration,
    runtime_environment,
    secrets_path,
    validate_separation,
)
from .github_api import GitHubCLI, GitHubError, validate_repo
from .hardware import detect_local_hardware, require_gfx1100
from .llm import build_clients
from .pipeline import Pipeline, PipelineError
from .state import PHASE_NAMES, RunState


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radeon-issue",
        description="Standalone RX 7900/gfx1100 GitHub issue-to-Draft-PR workflow.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    configure = subparsers.add_parser("configure", help="configure APIs or GitHub")
    configure_sub = configure.add_subparsers(dest="target", required=True)
    for target in ("implement-api", "validate-api"):
        profile = configure_sub.add_parser(target, help=f"configure {target}")
        profile.add_argument("--endpoint")
        profile.add_argument("--model")
        profile.add_argument("--family")
        profile.add_argument(
            "--api-key-stdin",
            action="store_true",
            help="read one API key line from stdin; never accept it as an argument",
        )
    github = configure_sub.add_parser("github", help="authenticate GitHub CLI")
    github.add_argument(
        "--token-stdin",
        action="store_true",
        help="read a token from stdin and pass it directly to gh auth login",
    )

    subparsers.add_parser("doctor", help="validate config, GitHub, tools, and gfx1100")

    run = subparsers.add_parser("run", help="start one repository workflow")
    run.add_argument("repo", type=validate_repo, help="one owner/repo (required)")
    run.add_argument("--days", type=int, default=7)
    run.add_argument("--run-dir", type=Path)
    run.add_argument("--output-parent", type=Path, default=Path.cwd())
    run.add_argument("--issue", type=int, dest="issue_number")
    _execution_arguments(run)

    resume = subparsers.add_parser("resume", help="continue an existing run")
    resume.add_argument("run_dir", type=Path)
    _execution_arguments(resume, resume_mode=True)
    return parser


def _execution_arguments(
    parser: argparse.ArgumentParser, *, resume_mode: bool = False
) -> None:
    parser.add_argument("--from-phase", choices=PHASE_NAMES)
    parser.add_argument("--stop-after", choices=PHASE_NAMES)
    parser.add_argument(
        "--execute",
        action=argparse.BooleanOptionalAction,
        default=None if resume_mode else False,
        help="run untrusted repro/test commands (default is dry-run)",
    )
    parser.add_argument(
        "--backend",
        choices=("local", "docker"),
        default=None if resume_mode else "local",
    )
    parser.add_argument("--docker-image")
    parser.add_argument(
        "--publish",
        action=argparse.BooleanOptionalAction,
        default=None if resume_mode else False,
        help="commit, push to your fork, and open a Draft PR after evidence passes",
    )
    parser.add_argument("--timeout", type=int, default=None if resume_mode else 900)
    parser.add_argument(
        "--yes",
        action="store_true",
        help="select the first compatible issue when --issue is omitted",
    )


def _required(value: str | None, prompt: str) -> str:
    if value is not None and value.strip():
        return value.strip()
    if not sys.stdin.isatty():
        raise ConfigError(f"{prompt} is required in non-interactive mode")
    return input(f"{prompt}: ").strip()


def configure_api(args: argparse.Namespace) -> int:
    profile = args.target.removesuffix("-api")
    endpoint = _required(args.endpoint, "OpenAI-compatible endpoint")
    model = _required(args.model, "Model ID")
    family = _required(args.family, "Model family")
    key = prompt_api_key(from_stdin=args.api_key_stdin)
    if not key:
        raise ConfigError("API key cannot be empty")
    config_file, secret_file = configure_profile(
        profile,
        endpoint=endpoint,
        model=model,
        family=family,
        api_key=key,
    )
    print(f"Configured {profile} API.")
    print(f"  config:  {config_file}")
    print(f"  secrets: {secret_file} (0600)")
    config = load_config()
    secrets = load_secrets()
    if all(config.get(f"{name}_endpoint") for name in ("implement", "validate")):
        errors = validate_separation(config, secrets)
        if errors:
            raise ConfigError("; ".join(errors))
        print("Role isolation: endpoint, model, family, and key values differ.")
    return 0


def configure_github(args: argparse.Namespace) -> int:
    if not shutil.which("gh"):
        raise ConfigError("GitHub CLI `gh` is not installed")
    if args.token_stdin:
        token = sys.stdin.readline().rstrip("\r\n")
        if not token:
            raise ConfigError("GitHub token stdin was empty")
        process = subprocess.run(
            ["gh", "auth", "login", "--hostname", "github.com", "--with-token"],
            input=token,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        token = ""
    else:
        process = subprocess.run(
            ["gh", "auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"],
            check=False,
        )
    if process.returncode != 0:
        raise ConfigError("gh auth login failed")
    user = GitHubCLI().auth_user()
    print(f"GitHub authentication verified for {user}.")
    return 0


def doctor() -> int:
    checks: list[dict[str, Any]] = []
    try:
        config, secrets = require_configuration()
        checks.append({"name": "role-isolation", "status": "ok"})
    except ConfigError as error:
        config, secrets = {}, {}
        checks.append(
            {"name": "role-isolation", "status": "fail", "detail": str(error)}
        )

    path = secrets_path()
    if path.is_file():
        permissions = stat.S_IMODE(path.stat().st_mode)
        checks.append(
            {
                "name": "secret-permissions",
                "status": "ok" if permissions == 0o600 else "fail",
                "detail": f"{permissions:04o}",
            }
        )
    else:
        checks.append(
            {"name": "secret-permissions", "status": "fail", "detail": "missing"}
        )
    for executable in ("git", "gh"):
        checks.append(
            {
                "name": executable,
                "status": "ok" if shutil.which(executable) else "fail",
            }
        )
    try:
        user = GitHubCLI().auth_user()
        checks.append({"name": "github-auth", "status": "ok", "detail": user})
    except GitHubError as error:
        checks.append(
            {"name": "github-auth", "status": "fail", "detail": str(error)}
        )
    hardware = detect_local_hardware()
    try:
        require_gfx1100(hardware)
        checks.append(
            {"name": "rx7900-gate", "status": "ok", "detail": "gfx1100"}
        )
    except RuntimeError as error:
        checks.append(
            {"name": "rx7900-gate", "status": "fail", "detail": str(error)}
        )
    print("\nradeon-issue doctor")
    print("-" * 60)
    for check in checks:
        detail = f" — {check.get('detail')}" if check.get("detail") else ""
        print(f"[{check['status'].upper():4}] {check['name']}{detail}")
    failed = [check for check in checks if check["status"] == "fail"]
    print("-" * 60)
    print("READY" if not failed else f"NOT READY ({len(failed)} failed)")
    return 1 if failed else 0


def _interactive_selector(
    issue_number: int | None, auto_yes: bool
):
    def choose(candidates: list[dict[str, Any]]) -> dict[str, Any]:
        if issue_number is not None:
            matching = [
                item
                for item in candidates
                if int(item.get("number") or -1) == issue_number
            ]
            if not matching:
                raise PipelineError(f"issue #{issue_number} is not compatible")
            return matching[0]
        if auto_yes:
            return candidates[0]
        if not sys.stdin.isatty():
            raise PipelineError(
                "multiple candidates require --issue NUMBER or --yes"
            )
        print("\nCompatible RX 7900 candidates:")
        for index, candidate in enumerate(candidates, 1):
            decision = candidate["decision"]["classification"]
            print(
                f"  {index:>2}. #{candidate['number']} [{decision}] "
                f"{candidate['title']}"
            )
        while True:
            answer = input("Select candidate number (or q to abort): ").strip()
            if answer.casefold() == "q":
                raise PipelineError("selection aborted")
            if answer.isdigit() and 1 <= int(answer) <= len(candidates):
                return candidates[int(answer) - 1]
            print("Invalid selection.")

    return choose


def _build_pipeline(
    state: RunState,
    execution: dict[str, Any],
    *,
    selector,
) -> Pipeline:
    config, secrets = require_configuration()
    implement, validate = build_clients(config, secrets, state.path)
    return Pipeline(
        state,
        config,
        secrets,
        implement_client=implement,
        validate_client=validate,
        selector=selector,
        execute=bool(execution["execute"]),
        backend=str(execution["backend"]),
        docker_image=execution.get("docker_image"),
        publish=bool(execution["publish"]),
        timeout=int(execution["timeout"]),
    )


def run_new(args: argparse.Namespace) -> int:
    if args.days < 1:
        raise ConfigError("--days must be at least 1")
    execution = {
        "execute": bool(args.execute),
        "backend": args.backend,
        "docker_image": args.docker_image,
        "publish": bool(args.publish),
        "timeout": args.timeout,
    }
    state = RunState.create(
        args.repo,
        days=args.days,
        parent=args.output_parent,
        run_dir=args.run_dir,
        config={
            **execution,
            "issue_number": args.issue_number,
        },
    )
    print(f"Run directory: {state.path}")
    pipeline = _build_pipeline(
        state,
        execution,
        selector=_interactive_selector(args.issue_number, args.yes),
    )
    pipeline.run(from_phase=args.from_phase, stop_after=args.stop_after)
    print(f"Progress: {state.progress_path}")
    print(f"Report:   {state.path / 'report' / 'final-report.md'}")
    return 0


def resume(args: argparse.Namespace) -> int:
    state = RunState.open(args.run_dir)
    stored = state.config
    execution = {
        "execute": stored.get("execute", False) if args.execute is None else args.execute,
        "backend": stored.get("backend", "local") if args.backend is None else args.backend,
        "docker_image": (
            stored.get("docker_image")
            if args.docker_image is None
            else args.docker_image
        ),
        "publish": stored.get("publish", False) if args.publish is None else args.publish,
        "timeout": stored.get("timeout", 900) if args.timeout is None else args.timeout,
    }
    state.merge_config(execution)
    issue_number = stored.get("issue_number")
    pipeline = _build_pipeline(
        state,
        execution,
        selector=_interactive_selector(
            int(issue_number) if issue_number is not None else None, args.yes
        ),
    )
    next_phase = args.from_phase or state.next_phase()
    print(f"Resuming {state.path} from {next_phase or 'complete'}")
    pipeline.run(from_phase=args.from_phase, stop_after=args.stop_after)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "configure":
            if args.target in {"implement-api", "validate-api"}:
                return configure_api(args)
            return configure_github(args)
        if args.command == "doctor":
            return doctor()
        if args.command == "run":
            return run_new(args)
        if args.command == "resume":
            return resume(args)
        raise AssertionError("unhandled command")
    except (ConfigError, GitHubError, PipelineError, RuntimeError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
