"""Built-in repository presets plus explicit user-provided repositories."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .github_api import validate_repo

PRESET_PATH = Path(__file__).parent / "data" / "repositories.json"


def load_presets(path: Path | None = None) -> dict[str, tuple[str, ...]]:
    source = path or PRESET_PATH
    try:
        payload: Any = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"repository preset file is invalid: {source}") from error
    if not isinstance(payload, dict) or payload.get("schema_version") != (
        "radeon-repository-presets.v1"
    ):
        raise ValueError("unsupported repository preset schema")
    raw_presets = payload.get("presets")
    if not isinstance(raw_presets, dict):
        raise ValueError("repository presets must be an object")
    result: dict[str, tuple[str, ...]] = {}
    for name, values in raw_presets.items():
        if not isinstance(name, str) or not name or not isinstance(values, list):
            raise ValueError("each repository preset must be a named list")
        result[name] = tuple(validate_repo(str(value)) for value in values)
    return result


def resolve_repositories(
    *,
    explicit: list[str] | tuple[str, ...] = (),
    presets: list[str] | tuple[str, ...] = (),
    path: Path | None = None,
) -> list[str]:
    catalog = load_presets(path)
    values: list[str] = []
    for preset in presets:
        if preset not in catalog:
            raise ValueError(
                f"unknown repository preset {preset!r}; choose from "
                + ", ".join(sorted(catalog))
            )
        values.extend(catalog[preset])
    values.extend(validate_repo(repo) for repo in explicit)
    repositories = list(dict.fromkeys(values))
    if not repositories:
        raise ValueError("select at least one --preset or --repo")
    return repositories


__all__ = ["PRESET_PATH", "load_presets", "resolve_repositories"]
