"""Terminal interface for the standalone ``radeon-issue`` engine."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .config import (
    PROFILE_NAMES,
    ConfigError,
    apply_bootstrap_profiles,
    config_dir,
    configure_opencode_profile,
    configure_profile,
    opencode_environment,
    opencode_data_home,
    load_config,
    load_bootstrap,
    load_secrets,
    prompt_api_key,
    require_configuration,
    require_role_configuration,
    required_executables,
    role_backend,
    role_configured,
    role_errors,
    runtime_environment,
    secrets_path,
    validate_separation,
)
from .github_api import GitHubCLI, GitHubError, validate_repo
from .hardware import detect_local_hardware, require_arch, require_gfx1100
from .interactive import InteractiveSession
from .llm import build_clients, build_role_client
from .coordinator import EndToEndCoordinator
from .pipeline import IssuePipeline, Pipeline, PipelineError
from .repositories import load_presets, resolve_repositories
from .review_scope import ReviewTargetScope, resolve_review_target_scope
from .reviewer import Reviewer, ReviewerPipeline
from .screening import validate_review_report
from .state import PHASE_NAMES, RunState, atomic_write_json, read_json
from .validation import ArtifactValidationAdapter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radeon-issue",
        description="Three-mode AMD/ROCm GitHub review and Issue-to-Draft-PR workflow.",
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
    opencode = configure_sub.add_parser(
        "opencode",
        help="configure one isolated OpenCode role with `opencode auth login`",
    )
    opencode.add_argument("--role", choices=("implement", "validate"), required=True)
    opencode.add_argument("--model", help="provider/model; selected interactively when omitted")
    opencode.add_argument("--family", help="model family; selected interactively when omitted")
    opencode.add_argument(
        "--skip-login",
        action="store_true",
        help="reuse an existing role-specific OpenCode auth store",
    )

    bootstrap = subparsers.add_parser(
        "bootstrap",
        help="import both model profiles and GitHub credentials from one secure file",
    )
    bootstrap.add_argument("--file", type=Path, required=True)

    detect_auth = subparsers.add_parser(
        "auth-detect",
        help="detect role API/OpenCode configuration and GitHub permissions",
    )
    detect_auth.add_argument("--repo", action="append", default=[], type=validate_repo)
    detect_auth.add_argument("--json", action="store_true", dest="as_json")

    setup_parser = subparsers.add_parser(
        "setup",
        help="guided first-time configuration (recommended starting point)",
    )
    setup_parser.add_argument(
        "--backend",
        choices=("opencode", "direct"),
        help="skip the backend question and configure both roles this way",
    )
    setup_parser.add_argument(
        "--mode",
        choices=("reviewer", "end-to-end", "interactive"),
        help="configure only the roles and hardware checks needed by this mode",
    )

    doctor_parser = subparsers.add_parser(
        "doctor", help="validate mode-specific config, GitHub, tools, and hardware"
    )
    doctor_parser.add_argument(
        "--mode",
        choices=("setup", "reviewer", "end-to-end", "interactive", "issue"),
        default="issue",
    )

    review = subparsers.add_parser(
        "review",
        help="review AMD/ROCm issues across built-in or explicit repositories",
    )
    review.add_argument(
        "--preset",
        action="append",
        default=[],
        choices=sorted(load_presets()),
        help="built-in repository group; repeatable",
    )
    review.add_argument(
        "--repo",
        action="append",
        default=[],
        type=validate_repo,
        dest="repos",
        help="explicit owner/repo; repeatable and mergeable with presets",
    )
    review.add_argument("--days", type=int, default=7)
    review.add_argument(
        "--target-gpu",
        default="local",
        help="Reviewer GPU scope: local (default), all, a gfx ID, or product such as MI355",
    )
    review.add_argument(
        "--target-rocm",
        default="local",
        help="Reviewer ROCm scope: local (default), all, or MAJOR.MINOR",
    )
    review.add_argument("--run-dir", type=Path)
    review.add_argument("--output-parent", type=Path, default=Path.cwd())
    review.add_argument(
        "--deterministic-only",
        action="store_true",
        help="do not use the Implement model for low-confidence classifications",
    )
    review.add_argument("--llm-threshold", type=float, default=0.70)

    solve = subparsers.add_parser(
        "solve",
        help="add local eligibility to a review report, then prepare selected issues",
    )
    solve.add_argument("review_run", type=Path)
    solve.add_argument(
        "--select",
        action="append",
        default=[],
        dest="record_ids",
        help="review record id owner/repo#number; repeatable",
    )
    solve.add_argument("--run-dir", type=Path)
    solve.add_argument("--output-parent", type=Path, default=Path.cwd())
    solve.add_argument("--repeat", type=int, default=1)
    _execution_arguments(solve, include_phase_controls=False)

    interactive = subparsers.add_parser(
        "interactive",
        help="start a user-driven, phase-by-phase Issue session",
    )
    interactive.add_argument("repo", type=validate_repo)
    interactive.add_argument("--issue", type=int, required=True, dest="issue_number")
    interactive.add_argument("--run-dir", type=Path)
    interactive.add_argument("--output-parent", type=Path, default=Path.cwd())
    interactive.add_argument("--target-arch")
    interactive.add_argument("--repeat", type=int, default=1)
    _execution_arguments(interactive, include_phase_controls=False)

    step = subparsers.add_parser("step", help="run one interactive phase and pause")
    step.add_argument("run_dir", type=Path)
    gate = subparsers.add_parser("gate", help="show the current interactive gate")
    gate.add_argument("run_dir", type=Path)
    supplement = subparsers.add_parser(
        "supplement", help="add typed context to the current interactive phase"
    )
    supplement.add_argument("run_dir", type=Path)
    supplement.add_argument(
        "--set",
        action="append",
        required=True,
        dest="values",
        help="KEY=JSON; repeatable",
    )
    supplement.add_argument("--note")
    edit = subparsers.add_parser(
        "edit", help="record structured search/replace edits for Implement"
    )
    edit.add_argument("run_dir", type=Path)
    edit.add_argument("--edits", type=Path, required=True)
    edit.add_argument("--note")
    approve = subparsers.add_parser("approve", help="approve the current stage gate")
    approve.add_argument("run_dir", type=Path)
    approve.add_argument("--note")
    reject = subparsers.add_parser("reject", help="reject or rewind an interactive gate")
    reject.add_argument("run_dir", type=Path)
    reject.add_argument("--reason")
    reject.add_argument("--to-phase", choices=PHASE_NAMES)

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
    opencode_run = subparsers.add_parser(
        "opencode-run",
        help="launch the complete Skill through the outer OpenCode agent",
    )
    opencode_run.add_argument("repo", type=validate_repo)
    opencode_run.add_argument("--model", required=True, help="outer provider/model")
    opencode_run.add_argument("--days", type=int, default=7)
    opencode_run.add_argument("--issue", type=int)
    opencode_run.add_argument("--execute", action="store_true")
    opencode_run.add_argument("--publish", action="store_true")
    return parser


def _execution_arguments(
    parser: argparse.ArgumentParser,
    *,
    resume_mode: bool = False,
    include_phase_controls: bool = True,
) -> None:
    if include_phase_controls:
        parser.add_argument(
            "--from-phase", choices=None if resume_mode else PHASE_NAMES
        )
        parser.add_argument(
            "--stop-after", choices=None if resume_mode else PHASE_NAMES
        )
    parser.add_argument(
        "--execute",
        action=argparse.BooleanOptionalAction,
        default=None if resume_mode else False,
        help="run untrusted repro/test commands (default is dry-run)",
    )
    parser.add_argument(
        "--validation-evidence",
        type=Path,
        help="JSON evidence exported by inference-skill or another GPU harness",
    )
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
        help=(
            "answer prompts automatically: select the first compatible issue when "
            "--issue is omitted, and skip the execution confirmation"
        ),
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
        print(
            "GitHub device login (headless Notebook):\n"
            "  1. Copy the one-time code printed by `gh` below.\n"
            "  2. Open https://github.com/login/device in a browser on your own host.\n"
            "  3. Enter the code and keep this terminal open until verification "
            "completes.\n"
            "The Notebook will print the URL instead of trying to open a browser."
        )
        login_env = dict(os.environ)
        browser = shutil.which("echo")
        if browser:
            login_env["GH_BROWSER"] = browser
        command = [
            "gh",
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--git-protocol",
            "https",
            "--web",
        ]
        for attempt in range(1, 4):
            if attempt > 1:
                print(f"Requesting a new GitHub one-time code (attempt {attempt}/3).")
            process = subprocess.run(command, env=login_env, check=False)
            if process.returncode == 0:
                break
            if (
                attempt == 3
                or not sys.stdin.isatty()
                or not _ask_yes(
                    "GitHub device login did not complete. Request a new code?"
                )
            ):
                break
    if process.returncode != 0:
        raise ConfigError("gh auth login failed")
    user = GitHubCLI().auth_user()
    print(f"GitHub authentication verified for {user}.")
    return 0


def _opencode_auth_providers(role: str) -> list[str]:
    auth_path = opencode_data_home(role) / "opencode" / "auth.json"
    payload = read_json(auth_path, {})
    if not isinstance(payload, dict):
        return []
    return sorted(
        str(provider)
        for provider, credential in payload.items()
        if str(provider).strip() and isinstance(credential, dict)
    )


def _prompt_numbered_choice(
    *,
    label: str,
    choices: list[str],
    allow_exact_model: bool = False,
) -> str:
    while True:
        suffix = " or exact provider/model" if allow_exact_model else ""
        answer = input(f"{label} number{suffix}: ").strip()
        if answer.isdigit():
            index = int(answer)
            if 1 <= index <= len(choices):
                return choices[index - 1]
        if allow_exact_model and "/" in answer:
            return answer
        print(f"Enter a number from 1 to {len(choices)}{suffix}.")


def configure_opencode(args: argparse.Namespace) -> int:
    if not shutil.which("opencode"):
        raise ConfigError("OpenCode is not installed or not on PATH")
    role = str(args.role)
    env = opencode_environment(role)
    reminder = (
        "Choose an Implement model with strong code understanding, structured "
        "editing, and long-context capability, such as a coding-focused "
        "DeepSeek, MiniMax, GPT, or Claude model."
        if role == "implement"
        else "Choose a Validate model with independent reasoning and code-review "
        "capability. Its provider and family must differ from Implement."
    )
    print(reminder)
    providers_before = set(_opencode_auth_providers(role))
    if not args.skip_login:
        print(
            f"Starting isolated `opencode auth login` for {role}. "
            "Its credentials will not be shared with the other role."
        )
        result = subprocess.run(["opencode", "auth", "login"], env=env, check=False)
        if result.returncode != 0:
            raise ConfigError(f"OpenCode auth login failed for {role}")
    auth = subprocess.run(
        ["opencode", "auth", "list"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if auth.returncode != 0:
        raise ConfigError(f"OpenCode auth store is not usable for {role}")
    models_result = subprocess.run(
        ["opencode", "models"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    models = [
        line.strip()
        for line in models_result.stdout.splitlines()
        if "/" in line and not line.lstrip().startswith(("Error", "\x1b"))
    ]
    providers = _opencode_auth_providers(role)
    new_providers = sorted(set(providers) - providers_before)
    model = str(args.model or "").strip()
    if not model:
        if not sys.stdin.isatty():
            raise ConfigError("--model is required in non-interactive mode")
        if len(new_providers) == 1:
            active_provider = new_providers[0]
        elif len(providers) == 1:
            active_provider = providers[0]
        elif providers:
            print("Authenticated providers in this isolated store:")
            for index, provider in enumerate(providers, 1):
                print(f"  {index:>2}. {provider}")
            active_provider = _prompt_numbered_choice(
                label="Provider",
                choices=providers,
            )
        else:
            active_provider = ""
        provider_models = [
            candidate
            for candidate in models
            if not active_provider
            or candidate.split("/", 1)[0] == active_provider
        ]
        if provider_models:
            heading = (
                f"Available models for authenticated provider {active_provider}:"
                if active_provider
                else "Available models for this isolated auth store:"
            )
            print(heading)
            for index, candidate in enumerate(provider_models[:40], 1):
                print(f"  {index:>2}. {candidate}")
            model = _prompt_numbered_choice(
                label="Model",
                choices=provider_models[:40],
                allow_exact_model=True,
            )
        else:
            if active_provider:
                print(
                    f"OpenCode returned no registered models for {active_provider}. "
                    "Enter an exact provider/model ID supported by the API."
                )
            model = input("Model (provider/model): ").strip()
    if "/" not in model:
        raise ConfigError("OpenCode model must use provider/model format")
    was_unlisted = model not in models
    if was_unlisted:
        print(
            f"Model {model!r} is not in OpenCode's built-in catalog. "
            "Registering the exact ID in this role's isolated config. "
            "The provider API must support this model."
        )
    family = str(args.family or "").strip()
    if not family:
        if not sys.stdin.isatty():
            raise ConfigError("--family is required in non-interactive mode")
        suggested_family = model.split("/", 1)[0]
        family = (
            input(
                "Model family (used for isolation checks) "
                f"[{suggested_family}]: "
            ).strip()
            or suggested_family
        )
    path = configure_opencode_profile(
        role,
        model=model,
        family=family,
        register_model=True,
    )
    refreshed = subprocess.run(
        ["opencode", "models"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if (
        refreshed.returncode != 0
        or model not in {line.strip() for line in refreshed.stdout.splitlines()}
    ):
        raise ConfigError(
            f"registered model {model!r}, but OpenCode still did not expose it"
        )
    if was_unlisted:
        print(f"Registered custom OpenCode model: {model}")
    print(f"Configured {role} through OpenCode.")
    print(f"  model: {model}")
    print(f"  config: {path}")
    print(f"  isolated data: {env['XDG_DATA_HOME']}")
    config = load_config()
    if all(config.get(f"{name}_model") for name in ("implement", "validate")):
        errors = validate_separation(config, load_secrets())
        if errors:
            raise ConfigError("; ".join(errors))
        print("Role isolation: OpenCode provider, model family, and auth stores differ.")
    return 0


def _direct_models(
    endpoint: str,
    api_key: str,
    *,
    timeout: int = 20,
) -> tuple[str, list[str], str | None]:
    base = endpoint.rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    request = urllib.request.Request(
        base + "/models",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return "fail", [], f"HTTP {error.code}"
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        return "fail", [], type(error).__name__
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        return "fail", [], "unsupported /models response"
    models = [
        str(item.get("id"))
        for item in data
        if isinstance(item, dict) and item.get("id")
    ]
    return "ok", models, None


def _detect_role_auth(
    role: str,
    config: dict[str, Any],
    secrets: dict[str, str],
) -> dict[str, Any]:
    backend = role_backend(config, role)
    result: dict[str, Any] = {
        "backend": backend,
        "model": config.get(f"{role}_model"),
        "family": config.get(f"{role}_family"),
        "status": "fail",
        "models": [],
        "error": None,
    }
    errors = role_errors(config, secrets, role)
    if errors:
        result["error"] = "; ".join(errors)
        return result
    if backend == "direct":
        env_name = str(config[f"{role}_api_key_env"])
        status, models, error = _direct_models(
            str(config[f"{role}_endpoint"]),
            secrets[env_name],
        )
        result.update(
            {
                "status": status,
                "endpoint": config.get(f"{role}_endpoint"),
                "models": models[:100],
                "configured_model_available": (
                    config.get(f"{role}_model") in models if models else None
                ),
                "error": error,
            }
        )
        return result
    if not shutil.which("opencode"):
        result["error"] = "opencode is not installed or not on PATH"
        return result
    env = opencode_environment(role)
    auth = subprocess.run(
        ["opencode", "auth", "list"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    models_result = subprocess.run(
        ["opencode", "models"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    models = [
        line.strip()
        for line in models_result.stdout.splitlines()
        if "/" in line and not line.lstrip().startswith(("Error", "\x1b"))
    ]
    result.update(
        {
            "status": (
                "ok"
                if auth.returncode == 0
                and models_result.returncode == 0
                and str(result["model"]) in models
                else "fail"
            ),
            "auth_configured": auth.returncode == 0,
            "models": models[:100],
            "configured_model_available": str(result["model"]) in models,
            "error": (
                None
                if auth.returncode == 0 and models_result.returncode == 0
                else "opencode auth/models command failed"
            ),
        }
    )
    return result


def detect_auth_report(repositories: list[str] | None = None) -> dict[str, Any]:
    config = load_config()
    try:
        secrets = load_secrets()
    except ConfigError as error:
        secrets = {}
        secret_error = str(error)
    else:
        secret_error = None
    roles = {
        role: _detect_role_auth(role, config, secrets)
        for role in PROFILE_NAMES
    }
    github: dict[str, Any] = {
        "status": "fail",
        "login": None,
        "repositories": {},
        "error": None,
    }
    client = GitHubCLI()
    try:
        github["login"] = client.auth_user()
        github["status"] = "ok"
        for repo in repositories or []:
            try:
                github["repositories"][repo] = client.repository_permissions(repo)
            except GitHubError as error:
                github["repositories"][repo] = {"error": str(error)}
                github["status"] = "partial"
    except GitHubError as error:
        github["error"] = str(error)
    separation = validate_separation(config, secrets)
    return {
        "schema_version": "radeon-auth-detection.v1",
        "roles": roles,
        "role_separation": {
            "status": "ok" if not separation else "fail",
            "errors": separation,
        },
        "github": github,
        "secret_file_error": secret_error,
    }


def bootstrap_configuration(args: argparse.Namespace) -> int:
    payload = load_bootstrap(args.file)
    profile_summary = apply_bootstrap_profiles(payload)
    github_config = payload["github"]
    token = str(github_config["token"])
    process = subprocess.run(
        ["gh", "auth", "login", "--hostname", "github.com", "--with-token"],
        input=token + "\n",
        text=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    token = ""
    if process.returncode != 0:
        raise ConfigError("GitHub authentication from bootstrap failed")
    client = GitHubCLI()
    login = client.auth_user()
    expected = str(github_config.get("expected_login") or "").strip()
    if expected and login.casefold() != expected.casefold():
        raise ConfigError(
            f"GitHub authenticated as {login!r}, expected {expected!r}"
        )
    permissions: dict[str, Any] = {}
    for repo in github_config.get("repositories", []):
        permissions[repo] = client.repository_permissions(repo)
    detection = detect_auth_report(list(permissions))
    summary = {
        "schema_version": "radeon-auth-summary.v1",
        "configured_at": datetime.now(timezone.utc).isoformat(),
        "profiles": profile_summary["profiles"],
        "github": {
            "login": login,
            "repositories": permissions,
        },
        "detection": detection,
        "source_file": str(args.file.expanduser().resolve()),
    }
    destination = config_dir() / "auth-summary.json"
    atomic_write_json(destination, summary)
    print("Bootstrap configuration imported.")
    print(f"  config:  {profile_summary['config']}")
    print(f"  secrets: {profile_summary['secrets']} (0600)")
    print(f"  GitHub:  {login}")
    print(f"  summary: {destination}")
    for role, result in detection["roles"].items():
        print(
            f"  {role}: {result['status']} "
            f"({result.get('backend')} · {result.get('model')})"
        )
    if any(
        result["status"] != "ok" for result in detection["roles"].values()
    ):
        print(
            "  warning: one or more model catalog checks failed; "
            "run `radeon-issue auth-detect --json` for details"
        )
    print("The bootstrap source was read in place and was not copied.")
    return 0


def auth_detect(args: argparse.Namespace) -> int:
    report = detect_auth_report(args.repo)
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("radeon-issue auth-detect")
        for role, result in report["roles"].items():
            print(
                f"  [{result['status'].upper():7}] {role}: "
                f"{result.get('backend')} · {result.get('model')}"
            )
            if result.get("error"):
                print(f"             {result['error']}")
        github = report["github"]
        print(
            f"  [{github['status'].upper():7}] GitHub: "
            f"{github.get('login') or github.get('error')}"
        )
        for repo, permissions in github["repositories"].items():
            print(f"             {repo}: {json.dumps(permissions, sort_keys=True)}")
        separation = report["role_separation"]
        print(f"  [{separation['status'].upper():7}] role separation")
    statuses = [
        *(value["status"] for value in report["roles"].values()),
        report["role_separation"]["status"],
        report["github"]["status"],
    ]
    return 0 if all(status == "ok" for status in statuses) else 1


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """One doctor line. ``fix`` is the command that resolves a failure."""

    name: str
    status: str  # ok | fail | skip
    detail: str = ""
    fix: str = ""


INSTALL_HINTS = {
    "git": "Install git with your system package manager.",
    "gh": "Install the GitHub CLI: https://cli.github.com/",
    "opencode": (
        "Install OpenCode (https://opencode.ai/), or configure both roles with "
        "`radeon-issue configure implement-api` / `validate-api` instead."
    ),
}


def role_fix_command(profile: str, backend: str) -> str:
    if backend == "opencode":
        return f"radeon-issue configure opencode --role {profile}"
    return f"radeon-issue configure {profile}-api"


def tool_diagnostics(
    config: dict[str, Any],
    *,
    which: Callable[[str], str | None] = shutil.which,
    profiles: tuple[str, ...] = PROFILE_NAMES,
) -> list[Diagnostic]:
    """Report only the tools this configuration actually needs.

    A direct-API install works without OpenCode, so a missing optional host is
    reported as skipped rather than counted against readiness.
    """
    required = set(required_executables(config, profiles=profiles))
    results: list[Diagnostic] = []
    for executable in ("git", "gh", "opencode"):
        if which(executable) is not None:
            results.append(Diagnostic(executable, "ok"))
        elif executable in required:
            results.append(
                Diagnostic(
                    executable, "fail", "not on PATH", fix=INSTALL_HINTS[executable]
                )
            )
        else:
            results.append(
                Diagnostic(executable, "skip", "not required by this configuration")
            )
    return results


def secret_diagnostic(
    config: dict[str, Any],
    *,
    profiles: tuple[str, ...] = PROFILE_NAMES,
) -> Diagnostic:
    if not any(role_backend(config, role) == "direct" for role in profiles):
        return Diagnostic(
            "secret-permissions", "skip", "managed by isolated OpenCode auth stores"
        )
    path = secrets_path()
    if not path.is_file():
        return Diagnostic(
            "secret-permissions", "fail", "missing", fix="radeon-issue setup"
        )
    permissions = stat.S_IMODE(path.stat().st_mode)
    if permissions == 0o600:
        return Diagnostic("secret-permissions", "ok", f"{permissions:04o}")
    return Diagnostic(
        "secret-permissions", "fail", f"{permissions:04o}", fix=f"chmod 600 {path}"
    )


def role_diagnostics(
    config: dict[str, Any],
    secrets: dict[str, str],
    *,
    profiles: tuple[str, ...] = PROFILE_NAMES,
) -> list[Diagnostic]:
    """One line per role plus the cross-role isolation rule.

    Showing each role separately tells a newcomer which half is unconfigured,
    which a single combined verdict never did.
    """
    results: list[Diagnostic] = []
    for profile in profiles:
        backend = role_backend(config, profile)
        errors = role_errors(config, secrets, profile)
        if errors:
            results.append(
                Diagnostic(
                    f"{profile}-role",
                    "fail",
                    "; ".join(errors),
                    fix=role_fix_command(profile, backend),
                )
            )
        else:
            model = str(config.get(f"{profile}_model") or "unset")
            results.append(Diagnostic(f"{profile}-role", "ok", f"{backend} · {model}"))
    if any(item.status == "fail" for item in results):
        results.append(
            Diagnostic(
                "role-isolation", "skip", "checked once both roles are configured"
            )
        )
        return results
    if len(profiles) < 2:
        return results
    isolation = validate_separation(config, secrets)
    results.append(
        Diagnostic(
            "role-isolation",
            "fail" if isolation else "ok",
            "; ".join(isolation) or "model, family, and credentials differ",
            fix=(
                "Reconfigure one role with a different provider, model, and family."
                if isolation
                else ""
            ),
        )
    )
    return results


def doctor(mode: str = "issue") -> int:
    config = load_config()
    try:
        secrets = load_secrets()
    except ConfigError as error:
        # Unsafe permissions must not abort the whole report; secret_diagnostic
        # is the check that explains and fixes exactly this case.
        print(f"WARN: {error}", file=sys.stderr)
        secrets = {}

    profiles = ("implement",) if mode == "reviewer" else PROFILE_NAMES
    checks: list[Diagnostic] = [
        *role_diagnostics(config, secrets, profiles=profiles),
        secret_diagnostic(config, profiles=profiles),
        *tool_diagnostics(config, profiles=profiles),
    ]
    try:
        checks.append(Diagnostic("github-auth", "ok", GitHubCLI().auth_user()))
    except GitHubError as error:
        checks.append(
            Diagnostic(
                "github-auth", "fail", str(error), fix="radeon-issue configure github"
            )
        )
    if mode == "setup":
        checks.append(
            Diagnostic(
                "local-gpu",
                "skip",
                "not part of first-time credential setup",
            )
        )
    elif mode == "reviewer":
        hardware = detect_local_hardware()
        targets = list(hardware.architectures)
        if hardware.rocm_version:
            targets.append(f"ROCm {hardware.rocm_version}")
        checks.append(
            Diagnostic(
                "review-target",
                "ok" if targets else "skip",
                (
                    ", ".join(targets)
                    if targets
                    else "no local target detected; choose an explicit GPU or all"
                ),
            )
        )
    else:
        hardware = detect_local_hardware()
        if mode == "issue":
            try:
                require_gfx1100(hardware)
                checks.append(Diagnostic("rx7900-gate", "ok", "gfx1100"))
            except RuntimeError as error:
                checks.append(
                    Diagnostic(
                        "rx7900-gate",
                        "fail",
                        str(error),
                        fix=(
                            "Legacy issue mode requires RX 7900; use solve or "
                            "interactive for detected AMD hardware."
                        ),
                    )
                )
        elif hardware.architectures:
            checks.append(
                Diagnostic(
                    "local-gpu",
                    "ok",
                    ", ".join(hardware.architectures),
                )
            )
        else:
            checks.append(
                Diagnostic(
                    "local-gpu",
                    "fail",
                    "no AMD GPU detected",
                    fix="Run this mode on a ROCm-capable AMD GPU host.",
                )
            )

    print("\nradeon-issue doctor")
    print("-" * 68)
    for check in checks:
        detail = f" — {check.detail}" if check.detail else ""
        print(f"[{check.status.upper():4}] {check.name}{detail}")
    failed = [check for check in checks if check.status == "fail"]
    print("-" * 68)
    if not failed:
        command = {
            "setup": "invoke the radeon-issue-fix Skill and choose a workflow",
            "reviewer": "radeon-issue review --preset amd-ai",
            "end-to-end": "radeon-issue solve <review-run>",
            "interactive": "radeon-issue interactive owner/repo --issue N",
            "issue": "radeon-issue run owner/repo",
        }[mode]
        print(f"READY — start with: {command}")
        return 0
    print(f"NOT READY ({len(failed)} failed)")
    print("\nNext steps:")
    for check in failed:
        if check.fix:
            print(f"  {check.name}: {check.fix}")
    print("\nOr run `radeon-issue setup` to be guided through the whole configuration.")
    return 1


def _ask_yes(prompt: str, *, default: bool = True) -> bool:
    answer = input(f"{prompt} [{'Y/n' if default else 'y/N'}] ").strip().casefold()
    return default if not answer else answer in {"y", "yes"}


def _safe_secrets() -> dict[str, str]:
    """Secrets for reporting purposes; bad permissions are a diagnostic, not a crash."""
    try:
        return load_secrets()
    except ConfigError:
        return {}


SETUP_COMMANDS = (
    "radeon-issue configure github",
    "radeon-issue configure opencode --role implement",
    "radeon-issue configure opencode --role validate",
    "radeon-issue doctor",
)


def setup(args: argparse.Namespace) -> int:
    """Walk a first-time user from a fresh install to a verified configuration.

    The individual ``configure`` commands still exist, but each one assumes the
    user already knows about roles, backends, families, and isolation. This is
    the path for someone who has just run install.sh.
    """
    if not sys.stdin.isatty():
        raise ConfigError(
            "setup is interactive; run these instead:\n  " + "\n  ".join(SETUP_COMMANDS)
        )
    print("radeon-issue setup")
    print(
        "This configures GitHub plus two isolated model roles:\n"
        "  1. Implement — writes the proposed fix\n"
        "  2. Validate  — independently reviews it\n"
        "Keys and tokens are entered only in terminal login prompts; they are "
        "never printed or logged.\n"
    )
    mode = args.mode
    profiles = PROFILE_NAMES

    missing = [name for name in ("git", "gh") if shutil.which(name) is None]
    if missing:
        raise ConfigError(
            f"{', '.join(missing)} must be installed first. "
            + " ".join(INSTALL_HINTS[name] for name in missing)
        )

    try:
        print(f"[1/3] GitHub: already authenticated as {GitHubCLI().auth_user()}.")
    except GitHubError:
        print("[1/3] GitHub: not authenticated.")
        if not _ask_yes("Log in with `gh auth login` now?"):
            raise ConfigError(
                "GitHub authentication is required; run "
                "`radeon-issue configure github` when ready"
            )
        configure_github(argparse.Namespace(token_stdin=False))

    has_opencode = shutil.which("opencode") is not None
    backend = args.backend
    if backend is None:
        if has_opencode:
            backend = (
                "opencode"
                if _ask_yes(
                    "\nUse OpenCode login(s) for the required model roles? "
                    "(recommended)"
                )
                else "direct"
            )
        else:
            print("\nOpenCode is not installed, so direct API endpoints will be used.")
            backend = "direct"
    if backend == "opencode" and not has_opencode:
        raise ConfigError("OpenCode is not installed or not on PATH")

    print(
        "\n[2/3] Models: one writes the fix, a second independently reviews it.\n"
        "      They must use different providers so no model approves its own patch."
    )
    config, secrets = load_config(), _safe_secrets()
    for profile in profiles:
        if role_configured(config, secrets, profile) and not _ask_yes(
            f"\n{profile} is already configured. Reconfigure it?", default=False
        ):
            continue
        print(f"\n--- {profile} ---")
        if backend == "opencode":
            configure_opencode(
                argparse.Namespace(
                    role=profile, model=None, family=None, skip_login=False
                )
            )
        else:
            configure_api(
                argparse.Namespace(
                    target=f"{profile}-api",
                    endpoint=None,
                    model=None,
                    family=None,
                    api_key_stdin=False,
                )
            )
        config, secrets = load_config(), _safe_secrets()

    print("\n[3/3] Verifying.")
    code = doctor("setup")
    if code == 0:
        if mode is None:
            answer = input(
                "\nConfiguration is ready. Workflow "
                "[reviewer/end-to-end/interactive] [interactive]: "
            ).strip().casefold()
            mode = answer or "interactive"
            if mode not in {"reviewer", "end-to-end", "interactive"}:
                raise ConfigError(
                    "mode must be reviewer, end-to-end, or interactive"
                )
        command = {
            "reviewer": "radeon-issue review --preset amd-ai",
            "end-to-end": "radeon-issue solve <review-run>",
            "interactive": "radeon-issue interactive owner/repo --issue N",
        }[mode]
        print(
            "\nSetup complete. Start with:\n  " + command
        )
    return code


def execution_warnings(execution: dict[str, Any]) -> list[str]:
    """Plain-language list of the risky actions the current flags allow."""
    warnings: list[str] = []
    if execution.get("execute"):
        warnings.append(
            "Run reproduction and test commands taken from the issue directly "
            "on this host."
        )
    if execution.get("publish"):
        warnings.append(
            "Create a branch and signed-off commit, push it to your GitHub fork, "
            "and open a Draft PR — only if validation confirms the fix."
        )
    return warnings


def confirm_execution(execution: dict[str, Any], *, assume_yes: bool = False) -> bool:
    """Confirm irreversible actions in words instead of relying on flag literacy.

    Silent for dry runs and for non-interactive callers, so scripted and CI use
    keeps behaving exactly as the flags say.
    """
    warnings = execution_warnings(execution)
    if not warnings or assume_yes or not sys.stdin.isatty():
        return True
    print("\nThis run is allowed to:")
    for item in warnings:
        print(f"  - {item}")
    print("Drop --execute (and --publish) to plan without changing anything.")
    return _ask_yes("Continue?", default=False)


def opencode_run(args: argparse.Namespace) -> int:
    if not shutil.which("opencode"):
        raise ConfigError("OpenCode is not installed or not on PATH")
    flags = [f"--days {args.days}"]
    if args.issue is not None:
        flags.append(f"--issue {args.issue}")
    if args.execute:
        flags.append("--execute")
    if args.publish:
        flags.append("--publish")
    command = "radeon-issue run " + args.repo + " " + " ".join(flags)
    prompt = (
        "Use the radeon-issue-fix skill. Follow its guided intake and status "
        "contract, then execute this exact standalone workflow command after "
        f"confirmation: `{command}`. Stream phase progress in real time. "
        "Do not expose credentials and do not bypass the mandatory reproduction "
        "gate or Draft PR confirmation."
    )
    project = Path.cwd().resolve()
    return subprocess.run(
        [
            "opencode",
            "run",
            "--model",
            args.model,
            "--dir",
            str(project),
            prompt,
        ],
        check=False,
    ).returncode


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
) -> IssuePipeline:
    config, secrets = require_configuration()
    implement, validate = build_clients(config, secrets, state.path)
    return IssuePipeline(
        state,
        config,
        secrets,
        implement_client=implement,
        validate_client=validate,
        selector=selector,
        execute=bool(execution["execute"]),
        backend=str(execution["backend"]),
        publish=bool(execution["publish"]),
        timeout=int(execution["timeout"]),
        target_arch=execution.get("target_arch") or state.config.get("target_arch"),
        repeat=int(execution.get("repeat") or state.config.get("repeat") or 1),
        validation_adapter=(
            ArtifactValidationAdapter(
                execution.get("validation_evidence")
                or state.config.get("validation_evidence")
            )
            if execution.get("validation_evidence")
            or state.config.get("validation_evidence")
            else None
        ),
        max_retries=int(state.config.get("max_retries", 3)),
        auto_retry=bool(execution["execute"]),
    )


def review_new(args: argparse.Namespace) -> int:
    if args.days < 1:
        raise ConfigError("--days must be at least 1")
    repos = resolve_repositories(explicit=args.repos, presets=args.preset)
    hardware = detect_local_hardware()
    try:
        target_scope = resolve_review_target_scope(
            gpu=args.target_gpu,
            rocm=args.target_rocm,
            hardware=hardware,
        )
    except ValueError as error:
        raise ConfigError(str(error)) from error
    print(f"Reviewer target scope: {target_scope.describe()}")
    state = RunState.create(
        None,
        mode="reviewer",
        repos=repos,
        days=args.days,
        parent=args.output_parent,
        run_dir=args.run_dir,
        config={
            "llm_threshold": args.llm_threshold,
            "deterministic_only": bool(args.deterministic_only),
            "target_gpu": args.target_gpu,
            "target_rocm": args.target_rocm,
            "target_scope": target_scope.to_dict(),
        },
    )
    llm_client = None
    if not args.deterministic_only:
        config, secrets = require_role_configuration("implement")
        llm_client = build_role_client(
            config, secrets, state.path, "implement"
        )
    pipeline = ReviewerPipeline(
        state,
        GitHubCLI(),
        repos=repos,
        days=args.days,
        target_scope=target_scope,
        llm_client=llm_client,
        llm_confidence_threshold=args.llm_threshold,
    )
    pipeline.run()
    artifacts = state.data.get("artifacts") or {}
    print(f"Review run: {state.path}")
    print(f"JSON:       {artifacts.get('review_report_json')}")
    print(f"Markdown:   {artifacts.get('review_report_markdown')}")
    print(
        "Cursor: open the review JSON with the radeon-issue-fix Skill to "
        "render the Canvas report."
    )
    return 0


def _review_report_from(value: Path) -> tuple[dict[str, Any], str]:
    path = value.expanduser().resolve()
    if path.is_dir():
        state = RunState.open(path)
        artifact = (state.data.get("artifacts") or {}).get("review_report_json")
        if not artifact:
            artifact = (state.data.get("artifacts") or {}).get("review_report")
        if not artifact:
            raise ConfigError(f"review run has no review report: {path}")
        path = Path(str(artifact))
    report = read_json(path)
    validate_review_report(report)
    return report, str(path)


def _select_records(
    eligibility: dict[str, Any],
    requested: list[str],
) -> list[str]:
    if requested:
        return list(dict.fromkeys(requested))
    candidates = [
        row
        for row in eligibility["records"]
        if row["status"] in {"ready_to_reproduce", "plan_only"}
    ]
    if not candidates:
        raise ConfigError("no accepted or advisory Issue is selectable")
    if not sys.stdin.isatty():
        raise ConfigError("non-interactive solve requires one or more --select IDs")
    print("\nSelectable issues:")
    for index, row in enumerate(candidates, 1):
        print(
            f"  {index:>2}. {row['record_id']} "
            f"[{row['difficulty']} · {row['status']}] {row['reason']}"
        )
    answer = input("Select comma-separated numbers (or q to abort): ").strip()
    if answer.casefold() == "q":
        raise ConfigError("selection aborted")
    try:
        indexes = [int(value.strip()) for value in answer.split(",") if value.strip()]
    except ValueError as error:
        raise ConfigError("selection must contain comma-separated numbers") from error
    if not indexes or any(index < 1 or index > len(candidates) for index in indexes):
        raise ConfigError("selection contains an out-of-range number")
    return list(dict.fromkeys(candidates[index - 1]["record_id"] for index in indexes))


def solve_review(args: argparse.Namespace) -> int:
    if args.publish and not args.execute:
        raise ConfigError("--publish requires --execute")
    execution = {
        "execute": bool(args.execute),
        "backend": "local",
        "publish": bool(args.publish),
        "timeout": args.timeout,
        "repeat": args.repeat,
        "validation_evidence": (
            str(args.validation_evidence) if args.validation_evidence else None
        ),
    }
    if not confirm_execution(execution, assume_yes=args.yes):
        print("Aborted. Nothing was written and no command ran.")
        return 1
    report, review_ref = _review_report_from(args.review_run)
    repos = list(dict.fromkeys(row["issue"]["repo"] for row in report["records"]))
    hardware = detect_local_hardware()
    state = RunState.create(
        None,
        mode="end_to_end",
        repos=repos,
        parent=args.output_parent,
        run_dir=args.run_dir,
        config={**execution, "review_report_ref": review_ref},
    )
    coordinator = EndToEndCoordinator(state, report, hardware)
    eligibility = coordinator.compute_eligibility(review_ref=review_ref)
    record_ids = _select_records(eligibility, args.record_ids)
    coordinator.select(record_ids)

    config, secrets = require_role_configuration("implement")
    implement = build_role_client(config, secrets, state.path, "implement")
    batch = coordinator.prepare(implement_client=implement)

    if args.execute and batch["children"]:
        config, secrets = require_configuration()
        for child_ref in batch["children"]:
            child = RunState.open(Path(child_ref["run_dir"]))
            child_execution = dict(execution)
            child.merge_config(child_execution)
            pipeline = _build_pipeline(
                child,
                child_execution,
                selector=_interactive_selector(
                    int(child.config["issue_number"]), True
                ),
            )
            print(f"\nSolving {child_ref['record_id']} in {child.path}")
            pipeline.run()
            child_ref["status"] = "done"
            child_ref["final_report"] = str(
                child.path / "report" / "final-report.md"
            )
        batch_path = Path(
            str((state.data.get("artifacts") or {})["solve_batch"])
        )
        atomic_write_json(batch_path, batch)
    report_path = coordinator.write_report()
    print(f"Solve run: {state.path}")
    print(f"Report:    {report_path}")
    for child in batch["children"]:
        print(f"Child:     {child['record_id']} → {child['run_dir']}")
    for advisory in batch["advisories"]:
        print(f"Advisory:  {advisory['record_id']} → {advisory['advisory_ref']}")
    return 0


def start_interactive(args: argparse.Namespace) -> int:
    if args.publish and not args.execute:
        raise ConfigError("--publish requires --execute")
    execution = {
        "execute": bool(args.execute),
        "backend": "local",
        "publish": bool(args.publish),
        "timeout": args.timeout,
        "repeat": args.repeat,
        "validation_evidence": (
            str(args.validation_evidence) if args.validation_evidence else None
        ),
    }
    if not confirm_execution(execution, assume_yes=args.yes):
        print("Aborted. Nothing was written and no command ran.")
        return 1
    config, secrets = require_configuration()
    github = GitHubCLI()
    issue = github.get_issue(args.repo, args.issue_number)
    hardware = detect_local_hardware()
    target_arch = str(
        args.target_arch
        or (hardware.architectures[0] if hardware.architectures else "")
    ).casefold()
    if not target_arch:
        raise ConfigError(
            "interactive mode needs --target-arch when no local AMD GPU is detected"
        )
    state = RunState.create(
        args.repo,
        mode="interactive",
        days=1,
        parent=args.output_parent,
        run_dir=args.run_dir,
        config={
            **execution,
            "target_arch": target_arch,
            "issue_number": args.issue_number,
            "task_id": (
                f"gh-{args.repo.split('/', 1)[1].casefold()}-{args.issue_number}"
            ),
        },
    )
    state.set_value("selected_issue", issue)
    review_record = Reviewer(
        None,
        llm_client=build_role_client(config, secrets, state.path, "implement"),
    ).review_issue(issue, repo=args.repo)
    state.set_value("review_record", review_record)
    pipeline = _build_pipeline(
        state,
        execution,
        selector=_interactive_selector(args.issue_number, True),
    )
    pipeline.run(stop_after="preflight")
    for phase in ("scan", "screen"):
        state.phase_finish(
            phase, status="skipped", outputs={"source": "user-specified issue"}
        )
    session = InteractiveSession.create(
        state,
        issue=issue,
        phase="locate",
        execution_policy={
            "stages": (
                ["reproduce", "implement", "validate"] if args.execute else []
            ),
            "backend": "local",
            "publish": bool(args.publish),
        },
    )
    print(f"Interactive run: {state.path}")
    print(
        f"Ready to locate {args.repo}#{args.issue_number}. "
        f"Run: radeon-issue step {state.path}"
    )
    print(json.dumps(session.data["cursor"], ensure_ascii=False, indent=2))
    return 0


def _interactive_pipeline(state: RunState) -> IssuePipeline:
    stored = state.config
    execution = {
        "execute": bool(stored.get("execute", False)),
        "backend": "local",
        "publish": bool(stored.get("publish", False)),
        "timeout": int(stored.get("timeout", 900)),
        "repeat": int(stored.get("repeat", 1)),
        "target_arch": stored.get("target_arch"),
        "validation_evidence": stored.get("validation_evidence"),
    }
    return _build_pipeline(
        state,
        execution,
        selector=_interactive_selector(int(stored["issue_number"]), True),
    )


def step_interactive(args: argparse.Namespace) -> int:
    session = InteractiveSession.open(args.run_dir)
    if session.status not in {"awaiting_input", "applying_user_edits"}:
        raise ConfigError(
            f"session is {session.status}; approve, supplement, edit, or rewind first"
        )
    phase = session.phase
    pending = session.data["pending_user_input"]
    session.run_state.set_value("interactive_input", pending)
    session.mark_running(phase)
    try:
        _interactive_pipeline(session.run_state).run(
            from_phase=phase, stop_after=phase
        )
    except Exception as error:
        session.set_gate(
            phase,
            {
                "summary": f"{type(error).__name__}: {error}",
                "result": str(session.run_state.phase_dir(phase) / "result.json"),
                "actions": ["supplement", "edit", "rewind", "abort"],
            },
            status="blocked",
        )
        print(f"Phase {phase} blocked: {error}", file=sys.stderr)
        return 1
    result_path = session.run_state.phase_dir(phase) / "result.json"
    result = read_json(result_path, {})
    if phase == "publish":
        session.mark_done(phase=phase, summary=result)
        print(f"Interactive session complete: {session.run_dir}")
        return 0
    session.set_gate(
        phase,
        {
            "summary": f"Phase {phase} completed",
            "result": str(result_path),
            "outputs": result.get("outputs", {}),
            "irreversible": phase in {"reproduce", "implement", "publish"},
            "actions": ["approve", "supplement", "edit", "rewind", "abort"],
        },
    )
    print(json.dumps(session.data["stage_gate"], ensure_ascii=False, indent=2))
    print(f"Approve with: radeon-issue approve {session.run_dir}")
    return 0


def show_gate(args: argparse.Namespace) -> int:
    session = InteractiveSession.open(args.run_dir)
    print(
        json.dumps(
            {
                "cursor": session.data["cursor"],
                "stage_gate": session.data["stage_gate"],
                "pending_user_input": session.data["pending_user_input"],
                "execution_policy": session.data["execution_policy"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def supplement_interactive(args: argparse.Namespace) -> int:
    values: dict[str, Any] = {}
    for rendered in args.values:
        key, separator, raw = rendered.partition("=")
        if not separator or not key.strip():
            raise ConfigError("--set must use KEY=JSON")
        try:
            values[key.strip()] = json.loads(raw)
        except json.JSONDecodeError:
            values[key.strip()] = raw
    session = InteractiveSession.open(args.run_dir)
    session.record_supplement(values, note=args.note)
    print(json.dumps(session.data["pending_user_input"], ensure_ascii=False, indent=2))
    return 0


def edit_interactive(args: argparse.Namespace) -> int:
    session = InteractiveSession.open(args.run_dir)
    if session.phase != "implement":
        raise ConfigError("structured user edits are accepted only at Implement")
    payload = read_json(args.edits)
    edits = payload.get("edits") if isinstance(payload, dict) else payload
    session.record_edit(edits, note=args.note)
    print(f"Recorded {len(session.data['pending_user_input']['edits'])} edits.")
    return 0


def approve_interactive(args: argparse.Namespace) -> int:
    session = InteractiveSession.open(args.run_dir)
    session.approve(args.note)
    print(
        f"Approved. Next phase: {session.phase}. "
        f"Run: radeon-issue step {session.run_dir}"
    )
    return 0


def reject_interactive(args: argparse.Namespace) -> int:
    session = InteractiveSession.open(args.run_dir)
    if args.to_phase:
        session.rewind(args.to_phase, reason=args.reason)
        print(f"Rewound to {args.to_phase}.")
    else:
        session.reject(args.reason)
        print("Gate rejected; add a supplement or rewind before continuing.")
    return 0


def run_new(args: argparse.Namespace) -> int:
    if args.days < 1:
        raise ConfigError("--days must be at least 1")
    execution = {
        "execute": bool(args.execute),
        "backend": "local",
        "publish": bool(args.publish),
        "timeout": args.timeout,
        "validation_evidence": (
            str(args.validation_evidence) if args.validation_evidence else None
        ),
    }
    if not confirm_execution(execution, assume_yes=args.yes):
        print("Aborted. Nothing was written and no command ran.")
        return 1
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
    if state.mode == "reviewer":
        scope_data = stored.get("target_scope")
        target_scope = (
            ReviewTargetScope.from_dict(scope_data)
            if isinstance(scope_data, dict)
            else None
        )
        llm_client = None
        if not stored.get("deterministic_only", False):
            config, secrets = require_role_configuration("implement")
            llm_client = build_role_client(
                config, secrets, state.path, "implement"
            )
        pipeline = ReviewerPipeline(
            state,
            GitHubCLI(),
            repos=stored.get("repos") or [],
            days=int(stored.get("days", 7)),
            target_scope=target_scope,
            llm_client=llm_client,
            llm_confidence_threshold=float(
                stored.get("llm_threshold", 0.70)
            ),
        )
        pipeline.run(from_phase=args.from_phase, stop_after=args.stop_after)
        return 0
    if state.mode == "interactive":
        raise ConfigError(
            "interactive runs resume one gate at a time with "
            f"`radeon-issue step {state.path}`"
        )
    if state.mode == "end_to_end":
        raise ConfigError(
            "end-to-end parent runs are coordinated by `radeon-issue solve`; "
            "resume an individual child run instead"
        )
    execution = {
        "execute": stored.get("execute", False) if args.execute is None else args.execute,
        "backend": "local",
        "publish": stored.get("publish", False) if args.publish is None else args.publish,
        "timeout": stored.get("timeout", 900) if args.timeout is None else args.timeout,
        "validation_evidence": (
            stored.get("validation_evidence")
            if args.validation_evidence is None
            else str(args.validation_evidence)
        ),
    }
    if not confirm_execution(execution, assume_yes=args.yes):
        print("Aborted. The run directory is unchanged.")
        return 1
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
            if args.target == "opencode":
                return configure_opencode(args)
            return configure_github(args)
        if args.command == "bootstrap":
            return bootstrap_configuration(args)
        if args.command == "auth-detect":
            return auth_detect(args)
        if args.command == "setup":
            return setup(args)
        if args.command == "doctor":
            return doctor(args.mode)
        if args.command == "review":
            return review_new(args)
        if args.command == "solve":
            return solve_review(args)
        if args.command == "interactive":
            return start_interactive(args)
        if args.command == "step":
            return step_interactive(args)
        if args.command == "gate":
            return show_gate(args)
        if args.command == "supplement":
            return supplement_interactive(args)
        if args.command == "edit":
            return edit_interactive(args)
        if args.command == "approve":
            return approve_interactive(args)
        if args.command == "reject":
            return reject_interactive(args)
        if args.command == "run":
            return run_new(args)
        if args.command == "resume":
            return resume(args)
        if args.command == "opencode-run":
            return opencode_run(args)
        raise AssertionError("unhandled command")
    except ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        # Only add generic advice when the message does not already name a command,
        # so a specific remedy is never buried under a vaguer one.
        if "radeon-issue" not in str(error):
            print(
                "Run `radeon-issue doctor --mode setup` to check credentials, or "
                "`radeon-issue setup` to be guided through the fix.",
                file=sys.stderr,
            )
        return 1
    except (GitHubError, PipelineError, RuntimeError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. Resume with `radeon-issue resume <run-dir>`.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
