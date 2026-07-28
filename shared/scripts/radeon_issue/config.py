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


def validate_separation(
    config: dict[str, Any] | None = None,
    secrets: dict[str, str] | None = None,
) -> list[str]:
    """Return safe diagnostics; never include a key or a key-derived value."""
    config = config if config is not None else load_config()
    secrets = secrets if secrets is not None else load_secrets()
    errors: list[str] = []
    for profile in PROFILE_NAMES:
        for field in ("endpoint", "model", "family", "api_key_env"):
            if not str(config.get(f"{profile}_{field}", "")).strip():
                errors.append(f"{profile} {field} is not configured")
        env_name = str(config.get(f"{profile}_api_key_env", ""))
        if env_name and not secrets.get(env_name):
            errors.append(f"{profile} API key value is not configured")

    if errors:
        return errors

    if normalize_endpoint(str(config["implement_endpoint"])) == normalize_endpoint(
        str(config["validate_endpoint"])
    ):
        errors.append("implement and validate endpoints must differ")
    if str(config["implement_model"]).strip().casefold() == str(
        config["validate_model"]
    ).strip().casefold():
        errors.append("implement and validate models must differ")
    if str(config["implement_family"]).strip().casefold() == str(
        config["validate_family"]
    ).strip().casefold():
        errors.append("implement and validate model families must differ")

    implement_key = secrets[str(config["implement_api_key_env"])]
    validate_key = secrets[str(config["validate_api_key_env"])]
    if _same_secret(implement_key, validate_key):
        errors.append("implement and validate API key values must differ")
    return errors


def require_configuration() -> tuple[dict[str, Any], dict[str, str]]:
    config = load_config()
    secrets = load_secrets()
    errors = validate_separation(config, secrets)
    if errors:
        raise ConfigError("; ".join(errors))
    return config, secrets


def runtime_environment(
    config: dict[str, Any], secrets: dict[str, str]
) -> dict[str, str]:
    env = dict(os.environ)
    for profile in PROFILE_NAMES:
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
                "endpoint": config.get(f"{profile}_endpoint"),
                "model": config.get(f"{profile}_model"),
                "family": config.get(f"{profile}_family"),
                "endpoint_env": ENV_NAMES[profile]["endpoint"],
                "api_key_env": config.get(f"{profile}_api_key_env"),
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
        lines.extend(
            (
                f"  {profile}:",
                "    type: openai_compatible",
                f"    endpoint_env: {ENV_NAMES[profile]['endpoint']}",
                f"    api_key_env: {config[f'{profile}_api_key_env']}",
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
