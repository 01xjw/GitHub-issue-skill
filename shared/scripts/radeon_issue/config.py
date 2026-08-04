"""Secure, dependency-free configuration for ``radeon-issue``."""

from __future__ import annotations

import getpass
import hmac
import json
import os
import stat
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import urlsplit, urlunsplit

CONFIG_ENV = "RADEON_ISSUE_CONFIG_HOME"
PROFILE_NAMES = ("implement", "validate")
BACKENDS = ("direct", "opencode")
BOOTSTRAP_SCHEMA = "radeon-bootstrap.v2"
LEGACY_BOOTSTRAP_SCHEMA = "radeon-bootstrap.v1"
DIRECT_PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "deepseek": {
        "aliases": ("deepseek",),
        "model_prefixes": ("deepseek",),
        "endpoint": "https://api.deepseek.com/v1",
    },
    "minimax": {
        "aliases": ("minimax",),
        "model_prefixes": ("minimax",),
        "endpoint": "https://api.minimax.io/v1",
    },
    "moonshot": {
        "aliases": ("kimi", "moonshot"),
        "model_prefixes": ("kimi", "moonshot"),
        "endpoint": "https://api.moonshot.ai/v1",
    },
    "openai": {
        "aliases": ("openai",),
        "model_prefixes": (
            "gpt-",
            "chatgpt-",
            "o1-",
            "o3-",
            "o4-",
            "codex-",
        ),
        "exact_models": ("o1", "o3", "o4"),
        "endpoint": "https://api.openai.com/v1",
    },
    "gemini": {
        "aliases": ("gemini", "google"),
        "model_prefixes": ("gemini",),
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/openai",
    },
}
ENV_NAMES = {
    "implement": {
        "endpoint": "RADEON_ISSUE_IMPLEMENT_BASE_URL",
        "key": "RADEON_ISSUE_IMPLEMENT_API_KEY",
    },
    "validate": {
        "endpoint": "RADEON_ISSUE_VALIDATE_BASE_URL",
        "key": "RADEON_ISSUE_VALIDATE_API_KEY",
    },
}


class ConfigError(ValueError):
    """Configuration is missing, malformed, or violates role isolation."""


def config_dir() -> Path:
    override = os.environ.get(CONFIG_ENV)
    return Path(override).expanduser() if override else Path.home() / ".config" / "radeon-issue"


def config_path() -> Path:
    return config_dir() / "config.yaml"


def secrets_path() -> Path:
    return config_dir() / "secrets.env"


def opencode_data_home(profile: str) -> Path:
    return config_dir() / f"opencode-{profile}" / "data"


def opencode_config_home(profile: str) -> Path:
    return config_dir() / f"opencode-{profile}" / "config"


def _atomic_write(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _decode_scalar(raw: str) -> Any:
    raw = raw.strip()
    if not raw:
        return ""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Read the flat YAML subset emitted by this package."""
    path = path or config_path()
    if not path.is_file():
        return {}
    result: dict[str, Any] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = line.partition(":")
        if not separator or not key.strip():
            raise ConfigError(f"invalid config line {number}")
        result[key.strip()] = _decode_scalar(value)
    return result


def save_config(config: dict[str, Any], path: Path | None = None) -> Path:
    path = path or config_path()
    ordered = ["version"]
    for profile in PROFILE_NAMES:
        ordered.extend(
            (
                f"{profile}_backend",
                f"{profile}_endpoint",
                f"{profile}_model",
                f"{profile}_family",
                f"{profile}_api_key_env",
            )
        )
    lines = [
        "# Non-secret radeon-issue configuration.",
        "# API key values live only in secrets.env.",
    ]
    for key in ordered:
        if key in config:
            lines.append(f"{key}: {json.dumps(config[key], ensure_ascii=False)}")
    for key in sorted(set(config) - set(ordered)):
        lines.append(f"{key}: {json.dumps(config[key], ensure_ascii=False)}")
    _atomic_write(path, "\n".join(lines) + "\n", 0o600)
    return path


def load_secrets(path: Path | None = None, *, require_secure: bool = True) -> dict[str, str]:
    path = path or secrets_path()
    if not path.is_file():
        return {}
    if require_secure:
        permissions = stat.S_IMODE(path.stat().st_mode)
        if permissions != 0o600:
            raise ConfigError(
                f"{path} must have mode 0600 (currently {permissions:04o})"
            )
    values: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name, separator, raw = line.partition("=")
        if not separator or not name.strip():
            raise ConfigError(f"invalid secrets line {number}")
        decoded = _decode_scalar(raw)
        values[name.strip()] = str(decoded)
    return values


def save_secrets(values: dict[str, str], path: Path | None = None) -> Path:
    path = path or secrets_path()
    lines = [
        "# Managed by radeon-issue. Do not commit or print this file.",
        *(
            f"{name}={json.dumps(value, ensure_ascii=False)}"
            for name, value in sorted(values.items())
        ),
    ]
    _atomic_write(path, "\n".join(lines) + "\n", 0o600)
    return path


def resolve_direct_model(model_id: str) -> dict[str, str]:
    """Infer an official OpenAI-compatible provider from one model ID.

    A provider-qualified ID such as ``deepseek/deepseek-chat`` is accepted and
    the qualifier is removed before the model is sent to the provider. Bare
    IDs such as ``deepseek-chat`` or ``MiniMax-M3`` are matched by prefix.
    """
    raw = model_id.strip()
    if not raw:
        raise ConfigError("model_id is required")

    provider_name = ""
    resolved_model = raw
    qualifier, separator, remainder = raw.partition("/")
    if separator:
        normalized_qualifier = qualifier.strip().casefold()
        for name, provider in DIRECT_PROVIDER_CATALOG.items():
            aliases = tuple(str(value) for value in provider["aliases"])
            if normalized_qualifier in aliases:
                provider_name = name
                resolved_model = remainder.strip()
                if not resolved_model:
                    raise ConfigError(f"model_id {raw!r} has no provider model name")
                break

    if not provider_name:
        normalized_model = raw.casefold()
        for name, provider in DIRECT_PROVIDER_CATALOG.items():
            prefixes = tuple(str(value) for value in provider["model_prefixes"])
            exact_models = tuple(str(value) for value in provider.get("exact_models", ()))
            aliases = tuple(str(value) for value in provider["aliases"])
            if (
                normalized_model in aliases
                or normalized_model in exact_models
                or normalized_model.startswith(prefixes)
            ):
                provider_name = name
                break

    if not provider_name:
        supported = ", ".join(
            alias
            for provider in DIRECT_PROVIDER_CATALOG.values()
            for alias in provider["aliases"]
        )
        raise ConfigError(
            f"cannot infer an API endpoint from model_id {raw!r}; "
            f"use an exact provider model ID or provider/model syntax "
            f"(supported providers: {supported})"
        )

    provider = DIRECT_PROVIDER_CATALOG[provider_name]
    return {
        "endpoint": str(provider["endpoint"]),
        "model": resolved_model,
        "family": provider_name,
    }


def _normalize_bootstrap_payload(payload: dict[str, Any]) -> dict[str, Any]:
    schema = payload.get("schema_version")
    if schema == LEGACY_BOOTSTRAP_SCHEMA:
        normalized = dict(payload)
    elif schema == BOOTSTRAP_SCHEMA:
        apis = payload.get("apis")
        if not isinstance(apis, dict):
            raise ConfigError("bootstrap apis must be an object")
        profiles: dict[str, dict[str, str]] = {}
        for profile in PROFILE_NAMES:
            raw = apis.get(profile)
            if not isinstance(raw, dict):
                raise ConfigError(f"bootstrap is missing API profile: {profile}")
            api_key = str(raw.get("key") or "").strip()
            if not api_key:
                raise ConfigError(f"{profile} API key is required")
            resolved = resolve_direct_model(str(raw.get("model_id") or ""))
            profiles[profile] = {
                "backend": "direct",
                **resolved,
                "api_key": api_key,
            }
        normalized = {
            **payload,
            "profiles": profiles,
        }
    else:
        raise ConfigError(
            f"bootstrap file must use {BOOTSTRAP_SCHEMA} "
            f"(legacy {LEGACY_BOOTSTRAP_SCHEMA} is also accepted)"
        )

    profiles = normalized.get("profiles")
    if not isinstance(profiles, dict):
        raise ConfigError("bootstrap profiles must be an object")
    missing = set(PROFILE_NAMES) - set(profiles)
    if missing:
        raise ConfigError(
            "bootstrap is missing profile(s): " + ", ".join(sorted(missing))
        )
    github = normalized.get("github")
    if not isinstance(github, dict):
        raise ConfigError("bootstrap github must be an object")
    if not str(github.get("token") or "").strip():
        raise ConfigError("bootstrap github.token is required")
    repositories = github.get("repositories", [])
    if not isinstance(repositories, list) or any(
        not isinstance(repo, str) or "/" not in repo for repo in repositories
    ):
        raise ConfigError("bootstrap github.repositories must contain owner/name strings")
    return normalized


def load_bootstrap(path: Path, *, require_secure: bool = True) -> dict[str, Any]:
    """Read one local bootstrap file containing role and GitHub credentials.

    The source is never copied into the installed Skill. Group/other access is
    rejected because the file may contain three live credentials.
    """
    source = path.expanduser().resolve()
    if not source.is_file():
        raise ConfigError(f"bootstrap file does not exist: {source}")
    permissions = stat.S_IMODE(source.stat().st_mode)
    if require_secure and permissions & 0o077:
        raise ConfigError(
            f"{source} must not be accessible by group/other "
            f"(currently {permissions:04o}; use chmod 600)"
        )
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ConfigError("bootstrap file must be valid JSON") from error
    if not isinstance(payload, dict):
        raise ConfigError("bootstrap file must contain a JSON object")
    return _normalize_bootstrap_payload(payload)


def apply_bootstrap_profiles(
    payload: dict[str, Any],
    *,
    config_file: Path | None = None,
    secret_file: Path | None = None,
) -> dict[str, Any]:
    """Atomically validate and persist both model profiles from bootstrap data."""
    payload = _normalize_bootstrap_payload(payload)
    profiles = payload.get("profiles")
    if not isinstance(profiles, dict):
        raise ConfigError("bootstrap profiles must be an object")
    config = load_config(config_file)
    secrets = (
        load_secrets(secret_file)
        if (secret_file or secrets_path()).is_file()
        else {}
    )
    summary: dict[str, Any] = {}
    for profile in PROFILE_NAMES:
        raw = profiles.get(profile)
        if not isinstance(raw, dict):
            raise ConfigError(f"bootstrap profile {profile} must be an object")
        backend = str(raw.get("backend") or "direct").strip()
        if backend not in BACKENDS:
            raise ConfigError(f"{profile} backend must be one of {BACKENDS}")
        model = str(raw.get("model") or "").strip()
        family = str(raw.get("family") or "").strip()
        if not model or not family:
            raise ConfigError(f"{profile} model and family are required")
        if backend == "direct":
            endpoint = normalize_endpoint(str(raw.get("endpoint") or ""))
            api_key = str(raw.get("api_key") or "").strip()
            if not api_key:
                raise ConfigError(f"{profile} api_key is required")
            key_env = ENV_NAMES[profile]["key"]
            config.update(
                {
                    "version": 1,
                    f"{profile}_backend": "direct",
                    f"{profile}_endpoint": endpoint,
                    f"{profile}_model": model,
                    f"{profile}_family": family,
                    f"{profile}_api_key_env": key_env,
                }
            )
            secrets[key_env] = api_key
            summary[profile] = {
                "backend": "direct",
                "endpoint": endpoint,
                "model": model,
                "family": family,
            }
        else:
            if "/" not in model:
                raise ConfigError(
                    f"{profile} OpenCode model must use provider/model format"
                )
            _prepare_opencode_storage(profile)
            config.update(
                {
                    "version": 1,
                    f"{profile}_backend": "opencode",
                    f"{profile}_model": model,
                    f"{profile}_family": family,
                    f"{profile}_opencode_data_home": str(
                        opencode_data_home(profile)
                    ),
                    f"{profile}_opencode_config_home": str(
                        opencode_config_home(profile)
                    ),
                }
            )
            summary[profile] = {
                "backend": "opencode",
                "model": model,
                "family": family,
            }
    errors = validate_separation(config, secrets)
    if errors:
        raise ConfigError("; ".join(errors))
    saved_config = save_config(config, config_file)
    saved_secrets = save_secrets(secrets, secret_file)
    return {
        "profiles": summary,
        "config": str(saved_config),
        "secrets": str(saved_secrets),
    }


def normalize_endpoint(value: str) -> str:
    value = value.strip()
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ConfigError("endpoint must be an absolute http(s) URL")
    path = parts.path.rstrip("/")
    return urlunsplit(
        (parts.scheme.casefold(), parts.netloc.casefold(), path, "", "")
    )


def configure_profile(
    profile: str,
    *,
    endpoint: str,
    model: str,
    family: str,
    api_key: str,
    config_file: Path | None = None,
    secret_file: Path | None = None,
) -> tuple[Path, Path]:
    if profile not in PROFILE_NAMES:
        raise ConfigError(f"unknown API profile: {profile}")
    endpoint = normalize_endpoint(endpoint)
    model = model.strip()
    family = family.strip()
    api_key = api_key.strip()
    if not model or not family or not api_key:
        raise ConfigError("model, family, and API key are required")

    config = load_config(config_file)
    config.update(
        {
            "version": 1,
            f"{profile}_backend": "direct",
            f"{profile}_endpoint": endpoint,
            f"{profile}_model": model,
            f"{profile}_family": family,
            f"{profile}_api_key_env": ENV_NAMES[profile]["key"],
        }
    )
    secrets = load_secrets(secret_file) if (secret_file or secrets_path()).is_file() else {}
    secrets[ENV_NAMES[profile]["key"]] = api_key
    if all(
        str(config.get(f"{name}_{field}", "")).strip()
        for name in PROFILE_NAMES
        for field in ("endpoint", "model", "family", "api_key_env")
    ):
        errors = validate_separation(config, secrets)
        if errors:
            raise ConfigError("; ".join(errors))
    saved_config = save_config(config, config_file)
    saved_secrets = save_secrets(secrets, secret_file)
    return saved_config, saved_secrets


def _prepare_opencode_storage(
    profile: str,
    *,
    registered_model: str | None = None,
) -> None:
    data_home = opencode_data_home(profile)
    config_home = opencode_config_home(profile)
    data_home.mkdir(parents=True, exist_ok=True)
    (config_home / "opencode").mkdir(parents=True, exist_ok=True)
    data_home.chmod(0o700)
    config_home.chmod(0o700)
    role_config = {
        "$schema": "https://opencode.ai/config.json",
        "permission": {
            "bash": "deny",
            "edit": "deny",
            "write": "deny",
            "read": "deny",
            "skill": "deny",
            "question": "deny",
        },
    }
    if registered_model:
        provider, model_id = registered_model.split("/", 1)
        role_config["provider"] = {
            provider: {
                "models": {
                    model_id: {
                        "name": model_id,
                    }
                }
            }
        }
    _atomic_write(
        config_home / "opencode" / "opencode.json",
        json.dumps(role_config, ensure_ascii=False, indent=2) + "\n",
        0o600,
    )


def configure_opencode_profile(
    profile: str,
    *,
    model: str,
    family: str,
    register_model: bool = False,
    config_file: Path | None = None,
) -> Path:
    if profile not in PROFILE_NAMES:
        raise ConfigError(f"unknown API profile: {profile}")
    model = model.strip()
    family = family.strip()
    if "/" not in model:
        raise ConfigError("OpenCode model must use provider/model format")
    if not family:
        raise ConfigError("model family is required")
    config = load_config(config_file)
    config.update(
        {
            "version": 1,
            f"{profile}_backend": "opencode",
            f"{profile}_model": model,
            f"{profile}_family": family,
            f"{profile}_opencode_data_home": str(opencode_data_home(profile)),
            f"{profile}_opencode_config_home": str(opencode_config_home(profile)),
        }
    )
    _prepare_opencode_storage(
        profile,
        registered_model=model if register_model else None,
    )
    if all(str(config.get(f"{name}_model", "")).strip() for name in PROFILE_NAMES):
        errors = validate_separation(config, load_secrets())
        if errors:
            raise ConfigError("; ".join(errors))
    return save_config(config, config_file)


def opencode_environment(profile: str) -> dict[str, str]:
    if profile not in PROFILE_NAMES:
        raise ConfigError(f"unknown OpenCode profile: {profile}")
    env = dict(os.environ)
    env["XDG_DATA_HOME"] = str(opencode_data_home(profile))
    env["XDG_CONFIG_HOME"] = str(opencode_config_home(profile))
    return env


def prompt_api_key(*, stdin: TextIO | None = None, from_stdin: bool = False) -> str:
    if from_stdin:
        stream = stdin
        if stream is None:
            import sys

            stream = sys.stdin
        return stream.readline().rstrip("\r\n")
    return getpass.getpass("API key (input hidden): ")


def _same_secret(left: str, right: str) -> bool:
    return bool(left and right) and hmac.compare_digest(left.encode(), right.encode())


def role_backend(config: dict[str, Any], profile: str) -> str:
    """Backend one role will actually use. ``direct`` is the historical default."""
    if profile not in PROFILE_NAMES:
        raise ConfigError(f"unknown API profile: {profile}")
    return str(config.get(f"{profile}_backend") or "direct")


def required_executables(
    config: dict[str, Any] | None = None,
    *,
    profiles: tuple[str, ...] = PROFILE_NAMES,
) -> tuple[str, ...]:
    """External tools this configuration genuinely needs.

    ``opencode`` is only mandatory for roles routed through it. Reporting a
    working direct-API install as broken because an optional host program is
    absent sends newcomers chasing a dependency they do not need.
    """
    config = config if config is not None else load_config()
    tools = ["git", "gh"]
    if any(role_backend(config, profile) == "opencode" for profile in profiles):
        tools.append("opencode")
    return tuple(tools)


def role_errors(
    config: dict[str, Any],
    secrets: dict[str, str],
    profile: str,
) -> list[str]:
    """Problems with one role alone, ignoring the cross-role isolation rule."""
    backend = role_backend(config, profile)
    if backend not in BACKENDS:
        return [f"{profile} backend must be one of {BACKENDS}"]
    errors: list[str] = []
    for field in ("model", "family"):
        if not str(config.get(f"{profile}_{field}", "")).strip():
            errors.append(f"{profile} {field} is not configured")
    if backend == "direct":
        for field in ("endpoint", "api_key_env"):
            if not str(config.get(f"{profile}_{field}", "")).strip():
                errors.append(f"{profile} {field} is not configured")
        env_name = str(config.get(f"{profile}_api_key_env", ""))
        if env_name and not secrets.get(env_name):
            errors.append(f"{profile} API key value is not configured")
    else:
        model = str(config.get(f"{profile}_model", ""))
        if "/" not in model:
            errors.append(f"{profile} OpenCode model must use provider/model")
        auth = opencode_data_home(profile) / "opencode" / "auth.json"
        if not auth.is_file():
            errors.append(
                f"{profile} OpenCode auth is missing; run "
                f"`radeon-issue configure opencode --role {profile}`"
            )
    return errors


def role_configured(
    config: dict[str, Any],
    secrets: dict[str, str],
    profile: str,
) -> bool:
    return not role_errors(config, secrets, profile)


def validate_separation(
    config: dict[str, Any] | None = None,
    secrets: dict[str, str] | None = None,
) -> list[str]:
    """Return safe diagnostics; never include a key or a key-derived value."""
    config = config if config is not None else load_config()
    secrets = secrets if secrets is not None else load_secrets()
    errors: list[str] = []
    for profile in PROFILE_NAMES:
        errors.extend(role_errors(config, secrets, profile))

    if errors:
        return errors

    if str(config["implement_model"]).strip().casefold() == str(
        config["validate_model"]
    ).strip().casefold():
        errors.append("implement and validate models must differ")
    if str(config["implement_family"]).strip().casefold() == str(
        config["validate_family"]
    ).strip().casefold():
        errors.append("implement and validate model families must differ")

    implement_backend = str(config.get("implement_backend") or "direct")
    validate_backend = str(config.get("validate_backend") or "direct")
    if implement_backend == validate_backend == "direct":
        if normalize_endpoint(str(config["implement_endpoint"])) == normalize_endpoint(
            str(config["validate_endpoint"])
        ):
            errors.append("implement and validate endpoints must differ")
        implement_key = secrets[str(config["implement_api_key_env"])]
        validate_key = secrets[str(config["validate_api_key_env"])]
        if _same_secret(implement_key, validate_key):
            errors.append("implement and validate API key values must differ")
    elif implement_backend == validate_backend == "opencode":
        implement_provider = str(config["implement_model"]).split("/", 1)[0].casefold()
        validate_provider = str(config["validate_model"]).split("/", 1)[0].casefold()
        if implement_provider == validate_provider:
            errors.append(
                "implement and validate OpenCode providers must differ so credentials "
                "cannot share one provider identity"
            )
        if opencode_data_home("implement") == opencode_data_home("validate"):
            errors.append("implement and validate OpenCode auth directories must differ")
    return errors


def require_configuration() -> tuple[dict[str, Any], dict[str, str]]:
    config = load_config()
    secrets = load_secrets()
    errors = validate_separation(config, secrets)
    if errors:
        raise ConfigError("; ".join(errors))
    return config, secrets


def require_role_configuration(
    profile: str,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Load and validate one role without imposing cross-role isolation.

    Reviewer mode uses the Implement profile for grounded classification and
    has no patch to independently validate, so requiring a second model there
    would be setup friction without a safety benefit.
    """
    config = load_config()
    secrets = load_secrets()
    errors = role_errors(config, secrets, profile)
    if errors:
        raise ConfigError("; ".join(errors))
    return config, secrets


def runtime_environment(
    config: dict[str, Any], secrets: dict[str, str]
) -> dict[str, str]:
    env = dict(os.environ)
    for profile in PROFILE_NAMES:
        if str(config.get(f"{profile}_backend") or "direct") != "direct":
            continue
        endpoint_env = ENV_NAMES[profile]["endpoint"]
        key_env = str(config[f"{profile}_api_key_env"])
        env[endpoint_env] = str(config[f"{profile}_endpoint"])
        env[key_env] = secrets[key_env]
    return env


def redacted_config(config: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": config.get("version", 1),
        "profiles": {
            profile: {
                "backend": config.get(f"{profile}_backend", "direct"),
                "endpoint": config.get(f"{profile}_endpoint"),
                "model": config.get(f"{profile}_model"),
                "family": config.get(f"{profile}_family"),
                "endpoint_env": ENV_NAMES[profile]["endpoint"],
                "api_key_env": config.get(f"{profile}_api_key_env"),
                "opencode_data_home": config.get(
                    f"{profile}_opencode_data_home"
                ),
            }
            for profile in PROFILE_NAMES
        },
    }


def render_runtime_registry(config: dict[str, Any], destination: Path) -> Path:
    """Write a standalone role registry containing names, never secret values."""
    lines = [
        "schema_version: radeon-agent-registry.v1",
        "agents:",
    ]
    for profile in PROFILE_NAMES:
        backend = str(config.get(f"{profile}_backend") or "direct")
        lines.extend((f"  {profile}:", f"    type: {backend}"))
        if backend == "direct":
            lines.extend(
                (
                    f"    endpoint_env: {ENV_NAMES[profile]['endpoint']}",
                    f"    api_key_env: {config[f'{profile}_api_key_env']}",
                )
            )
        else:
            lines.extend(
                (
                    f"    data_home: {json.dumps(str(opencode_data_home(profile)))}",
                    f"    config_home: {json.dumps(str(opencode_config_home(profile)))}",
                )
            )
        lines.extend(
            (
                f"    model: {json.dumps(config[f'{profile}_model'])}",
                f"    family: {json.dumps(config[f'{profile}_family'])}",
            )
        )
    _atomic_write(destination, "\n".join(lines) + "\n", 0o600)
    return destination


def contains_secret(text: str, secrets: dict[str, str]) -> bool:
    return any(value and value in text for value in secrets.values())


def redact_text(text: str, secrets: dict[str, str]) -> str:
    for value in sorted((v for v in secrets.values() if v), key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    return text
