"""Reviewer target-scope resolution and conservative pre-enrichment filtering."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .gpu_catalog import (
    architecture_family,
    display_gpu,
    extract_gfx_targets,
    resolve_gpu_target,
)
from .gpu_requirements import problem_text

ROCM_VERSION_RE = re.compile(
    r"\brocm(?:\s+(?:version|release))?\s*[:=_/-]?\s*v?(\d+\.\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ReviewTargetScope:
    mode: str
    gpu_input: str
    architectures: tuple[str, ...]
    families: tuple[str, ...]
    rocm_input: str
    rocm_major_minor: str | None

    @property
    def enabled(self) -> bool:
        return bool(self.architectures or self.rocm_major_minor)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["enabled"] = self.enabled
        payload["display_gpus"] = [display_gpu(value) for value in self.architectures]
        return payload

    def describe(self) -> str:
        gpu = (
            ", ".join(display_gpu(value) for value in self.architectures)
            if self.architectures
            else "all GPUs"
        )
        rocm = f"ROCm {self.rocm_major_minor}" if self.rocm_major_minor else "all ROCm"
        return f"{gpu}; {rocm}"

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReviewTargetScope":
        return cls(
            mode=str(value.get("mode") or "all"),
            gpu_input=str(value.get("gpu_input") or "all"),
            architectures=tuple(
                str(item) for item in _items(value.get("architectures"))
            ),
            families=tuple(str(item) for item in _items(value.get("families"))),
            rocm_input=str(value.get("rocm_input") or "all"),
            rocm_major_minor=(
                str(value["rocm_major_minor"])
                if value.get("rocm_major_minor")
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class ScopeDecision:
    keep: bool
    reason: str
    issue_architectures: tuple[str, ...]
    issue_families: tuple[str, ...]
    issue_rocm_versions: tuple[str, ...]
    matched_by: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_review_target_scope(
    *,
    gpu: str = "local",
    rocm: str = "local",
    hardware: Any = None,
) -> ReviewTargetScope:
    """Resolve local, explicit, or all Reviewer targets."""

    gpu_input = str(gpu or "local").strip()
    gpu_token = gpu_input.casefold()
    local_arches = _hardware_architectures(hardware)
    if gpu_token in {"all", "any", "*"}:
        architectures: tuple[str, ...] = ()
        mode = "all"
    elif gpu_token in {"local", "auto", "current"}:
        architectures = local_arches
        mode = "local"
    else:
        resolved = resolve_gpu_target(gpu_input)
        if not resolved:
            raise ValueError(
                f"unknown GPU target {gpu_input!r}; use local, all, a gfx ID, "
                "or a product such as RX7900 or MI355"
            )
        architectures = (resolved,)
        mode = "explicit"

    rocm_input = str(rocm or "local").strip()
    rocm_token = rocm_input.casefold()
    if rocm_token in {"all", "any", "*", "none"}:
        rocm_major_minor = None
    elif rocm_token in {"local", "auto", "current"}:
        rocm_major_minor = _major_minor(_hardware_rocm_version(hardware))
    else:
        rocm_major_minor = _major_minor(rocm_input)
        if not rocm_major_minor:
            raise ValueError(
                f"invalid ROCm target {rocm_input!r}; use local, all, or MAJOR.MINOR"
            )

    families = tuple(
        dict.fromkeys(
            family
            for family in (architecture_family(value) for value in architectures)
            if family
        )
    )
    return ReviewTargetScope(
        mode=mode,
        gpu_input=gpu_input,
        architectures=architectures,
        families=families,
        rocm_input=rocm_input,
        rocm_major_minor=rocm_major_minor,
    )


def issue_in_review_scope(
    issue: Mapping[str, Any],
    scope: ReviewTargetScope,
) -> ScopeDecision:
    """Keep generic/same-family issues; drop only explicit incompatible targets."""

    if not scope.enabled:
        return ScopeDecision(True, "target filtering is disabled", (), (), (), ("all",))

    labels = " ".join(
        str(value.get("name") if isinstance(value, Mapping) else value)
        for value in _items(issue.get("labels"))
    )
    rendered = "\n".join((problem_text(issue), labels))
    issue_arches = tuple(extract_gfx_targets(rendered))
    issue_families = tuple(
        dict.fromkeys(
            family
            for family in (architecture_family(value) for value in issue_arches)
            if family
        )
    )
    versions = tuple(
        dict.fromkeys(
            value
            for value in (_major_minor(match) for match in ROCM_VERSION_RE.findall(rendered))
            if value
        )
    )
    if not issue_arches and not versions:
        return ScopeDecision(
            True,
            "issue has no explicit GPU or ROCm version target",
            issue_arches,
            issue_families,
            versions,
            ("generic",),
        )

    matched_by: list[str] = []
    if issue_arches and scope.architectures:
        if set(issue_arches) & set(scope.architectures):
            matched_by.append("gpu-exact")
        elif set(issue_families) & set(scope.families):
            matched_by.append("gpu-family")
    if versions and scope.rocm_major_minor in versions:
        matched_by.append("rocm-version")
    if matched_by:
        return ScopeDecision(
            True,
            "issue matches the active Reviewer target scope",
            issue_arches,
            issue_families,
            versions,
            tuple(matched_by),
        )

    return ScopeDecision(
        False,
        "explicit GPU/ROCm targets do not match the active Reviewer scope",
        issue_arches,
        issue_families,
        versions,
        (),
    )


def extract_rocm_versions(value: str) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            version
            for version in (_major_minor(match) for match in ROCM_VERSION_RE.findall(value))
            if version
        )
    )


def _hardware_architectures(hardware: Any) -> tuple[str, ...]:
    value = (
        hardware.get("architectures")
        if isinstance(hardware, Mapping)
        else getattr(hardware, "architectures", ())
    )
    values: Sequence[Any] = value if isinstance(value, (list, tuple, set)) else ()
    return tuple(
        dict.fromkeys(
            resolved
            for resolved in (resolve_gpu_target(str(item)) for item in values)
            if resolved
        )
    )


def _hardware_rocm_version(hardware: Any) -> str:
    value = (
        hardware.get("rocm_version")
        if isinstance(hardware, Mapping)
        else getattr(hardware, "rocm_version", "")
    )
    return "" if value is None else str(value)


def _major_minor(value: str) -> str | None:
    match = re.search(r"(?<!\d)(\d+)\.(\d+)", str(value))
    return f"{match.group(1)}.{match.group(2)}" if match else None


def _items(value: Any) -> Sequence[Any]:
    return value if isinstance(value, (list, tuple)) else ()
