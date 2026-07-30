"""ARCHIVED: deterministic image matching and local Docker cache management.

This file is preserved for future design work and is not imported or tested by
the active local-only product. The relative import must be adapted if restored.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

# Archived source originally imported Runner/run_command from the active
# radeon_issue.github_api module.
try:
    from radeon_issue.github_api import Runner, run_command
except ImportError:  # pragma: no cover - deferred snapshot is not executable
    Runner = Any  # type: ignore[misc,assignment]
    run_command = None  # type: ignore[assignment]

CATALOG_PATH = Path(__file__).with_name("execution-images.json")


class ImageCatalog:
    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries

    @classmethod
    def load(cls, path: Path | None = None) -> "ImageCatalog":
        source = path or CATALOG_PATH
        payload = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema_version") != (
            "radeon-execution-images.v1"
        ):
            raise ValueError("unsupported execution image catalog schema")
        raw = payload.get("images")
        if not isinstance(raw, list):
            raise ValueError("execution image catalog must contain an images list")
        return cls([dict(item) for item in raw if isinstance(item, dict)])

    def match(
        self,
        *,
        repo: str,
        gfx: str | None,
        rocm: str | None = None,
    ) -> dict[str, Any] | None:
        target = str(gfx or "").casefold()
        requested_series = _series(rocm)
        ranked: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
        for item in self.entries:
            if repo not in item.get("repos", []):
                continue
            arches = {str(value).casefold() for value in item.get("gfx", [])}
            arch_match = int(not target or target in arches)
            version_match = int(
                requested_series is None
                or requested_series == _series(item.get("rocm"))
            )
            runtime = int(item.get("role") == "runtime")
            ranked.append(((arch_match, version_match, runtime), item))
        ranked.sort(key=lambda value: value[0], reverse=True)
        if not ranked or (target and ranked[0][0][0] == 0):
            return None
        return dict(ranked[0][1])


class DockerRuntime:
    def __init__(self, *, runner: Runner = subprocess.run) -> None:
        self.runner = runner

    def ensure_image(self, image: str, *, timeout: int = 1800) -> dict[str, Any]:
        if run_command is None:
            raise RuntimeError("deferred Docker runtime is not wired")
        inspect = run_command(
            ["docker", "image", "inspect", image],
            timeout=60,
            runner=self.runner,
        )
        pulled = False
        if inspect.returncode != 0:
            pull = run_command(
                ["docker", "pull", image],
                timeout=timeout,
                runner=self.runner,
            )
            if pull.returncode != 0:
                raise RuntimeError(f"docker pull failed for {image}")
            pulled = True
        digest = run_command(
            [
                "docker",
                "image",
                "inspect",
                "--format",
                "{{index .RepoDigests 0}}",
                image,
            ],
            timeout=60,
            runner=self.runner,
        )
        if digest.returncode != 0 or not digest.stdout.strip():
            raise RuntimeError(f"docker could not resolve a digest for {image}")
        resolved = digest.stdout.strip().splitlines()[-1]
        return {
            "schema_version": "resolved-execution-image.v1",
            "declared": image,
            "resolved": resolved,
            "pulled": pulled,
            "cached": not pulled,
        }


def _series(value: Any) -> tuple[int, int] | None:
    rendered = str(value or "")
    parts = rendered.split(".")
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    return int(parts[0]), int(parts[1])
