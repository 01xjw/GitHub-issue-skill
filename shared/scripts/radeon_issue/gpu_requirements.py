"""Pure, hardware-aware GPU requirement classification for GitHub issues.

The classifier answers where an issue fails, rather than merely checking
whether ROCm or GPU terms occur in its text.  It deliberately has no dependency
on :mod:`radeon_issue.hardware`: callers may pass any object (or mapping) with
``architectures``, ``gpu_count``, and optionally ``vram_gb`` attributes.

All public results contain only JSON-serializable standard-library values.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol


class LocalHardwareLike(Protocol):
    """Structural type accepted by :func:`classify_gpu_requirements`."""

    architectures: Sequence[str]
    gpu_count: int
    vram_gb: float | None


# Stages are ordered from the earliest to the latest point in a program's life.
# When no device execution is evident, the earliest strong signal wins.
STAGE_SIGNALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "packaging",
        re.compile(
            r"(?i)(?:\bpip(?:3)?\s+install\b|\.whl\b|\bwheels?\b|\babi3\b|"
            r"\bcp3\d{2}\b|\bpypi\b|\bpackage metadata\b|"
            r"\bdependency resolution\b|\bfalls? back to\b|"
            r"\brequirements\.txt\b|\bextra[- ]index[- ]url\b|"
            r"\bconda\s+install\b)"
        ),
    ),
    (
        "import",
        re.compile(
            r"(?i)\b(?:importerror|modulenotfounderror|cannot import|"
            r"undefined symbol|no module named|import errors?)\b"
        ),
    ),
    (
        "config",
        re.compile(
            r"(?i)\b(?:attributeerror|keyerror|typeerror|valueerror|"
            r"attribute_map|config(?:uration)? (?:error|mismatch)|"
            r"fails? to load|pydantic|validation error)\b"
        ),
    ),
    (
        "api",
        re.compile(
            r"(?i)(?:\bhttp\s*\d{3}\b|\b/v\d/[a-z]|\brouter\b|"
            r"\bendpoint\b|\brest api\b|\bopenai[- ]protocol\b|"
            r"\brequest body\b|\bjson schema\b)"
        ),
    ),
    (
        "build",
        re.compile(
            r"(?i)\b(?:compil(?:e|ation) (?:error|fail)|hipcc|cmake error|"
            r"ninja: build stopped|link(?:er)? error|undefined reference|"
            r"build error|fail(?:s|ed)? to build|hipmoduleload)\b"
        ),
    ),
)

DEVICE_EXECUTION_RE = re.compile(
    r"(?i)\b(?:hiperror\w*|gpu runtime|device[- ]side assert|"
    r"illegal memory access|memory access fault|page fault|segfault|sigsegv|"
    r"crash(?:es|ed|ing)?|hangs?|hung|deadlock|freeze|nan\b|"
    r"incorrect results?|wrong results?|numerical|precision|accuracy|"
    r"tflops|tokens?/s|throughput|latency|perf(?:ormance)? regression|"
    r"\d+(?:\.\d+)?x slower|kernel (?:execution|launch|crash|fail)|"
    r"watchdog|gpu reset|xgmi|rccl|hbm|out of memory|oom)\b"
)
PRE_DEVICE_STAGES = frozenset({"packaging", "import", "config", "api"})


# Issue templates frequently append collect-env output containing wheel names,
# pip commands, and versions.  Those details remain available for architecture
# extraction, but are removed before failure-stage and test-type classification.
ANY_HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s+\S.*$")
ENVIRONMENT_HEADING_RE = re.compile(
    r"(?i)^\s*#{1,6}\s*(?:your current environment|"
    r"environment(?: information| details)?|collect[-_ ]?env(?: output)?|"
    r"operating system|os\b|cpu|gpu|rocm version|rocm component|"
    r"system info(?:rmation)?|versions? of relevant libraries|"
    r"other environment|hardware|optional for linux users)\s*:?\s*$"
)
ENVIRONMENT_DETAILS_RE = re.compile(
    r"(?is)<details\b[^>]*>\s*<summary\b[^>]*>[^<]*"
    r"(?:environment|collect[-_ ]?env|system info)[^<]*</summary>.*?</details>"
)
UNHEADED_COLLECT_ENV_RE = re.compile(
    r"(?ims)^\s*(?:collect[-_ ]?env(?:\.py)?(?: output)?|"
    r"collecting environment information)\s*:?\s*$.*?"
    r"(?=^\s*#{1,6}\s+\S|\Z)"
)

NON_LINUX_RE = re.compile(
    r"(?i)\bwindows\s*1[01]\b|\[windows\]|\bwsl2?\b|"
    r"\bmacos\b|\[macos\]|\bdarwin\b"
)
MULTI_NODE_RE = re.compile(
    r"(?i)\b(?:multi[- ]node|multiple nodes?|cross[- ]node|"
    r"distributed across nodes?|2\+?\s*nodes?|disaggregated|p/d)\b"
)
MULTI_GPU_RE = re.compile(
    r"(?i)\b(?:multi[- ]gpu|multiple gpus?|dual[- ]gpu|[2-9]\d*\s*gpus?|"
    r"(?:tp|ep|dp|world[_ -]?size|tensor parallel|expert parallel)"
    r"\s*[=:]?\s*[2-9]\d*|"
    r"(?:nproc_per_node|num_gpus)\s*[=:]?\s*[2-9]\d*)\b"
)
LARGE_MODEL_RE = re.compile(
    r"(?i)\b(?:\d{3,4}b\b|kimi-?k2|deepseek-?[rv]\d|"
    r"llama-?[34]-?(?:70|405)b)\b"
)


GFX_RE = re.compile(r"\bgfx[0-9a-f]{3,4}\b", re.IGNORECASE)
PRODUCT_TARGETS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(?:radeon\s+)?rx\s*7900(?:\s*(?:xtx|xt))?\b|\b7900xtx\b", re.I),
        "gfx1100",
    ),
    (re.compile(r"\b(?:radeon\s+)?rx\s*(?:7800|7700)\b", re.I), "gfx1101"),
    (re.compile(r"\b(?:radeon\s+)?rx\s*9070\b|\br9700\b", re.I), "gfx1201"),
    (re.compile(r"\b(?:mi300x?|mi308x?|mi325x?)\b", re.I), "gfx942"),
    (
        re.compile(r"\b(?:mi350x?|mi355x?|mi35x|mi450|mi455x)\b", re.I),
        "gfx950",
    ),
    (re.compile(r"\b(?:mi210|mi250x?)\b", re.I), "gfx90a"),
    (re.compile(r"\bmi100\b", re.I), "gfx908"),
    (re.compile(r"\b780m\b", re.I), "gfx1103"),
    (re.compile(r"\b(?:strix\s+halo|ryzen\s+ai\s+max)\b", re.I), "gfx1151"),
)

ARCHITECTURE_FAMILY = {
    "gfx908": "cdna",
    "gfx90a": "cdna",
    "gfx942": "cdna",
    "gfx950": "cdna",
    "gfx1010": "rdna",
    "gfx1030": "rdna",
    "gfx1100": "rdna",
    "gfx1101": "rdna",
    "gfx1103": "rdna",
    "gfx1151": "rdna",
    "gfx1200": "rdna",
    "gfx1201": "rdna",
}


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _items(value: Any) -> Sequence[Any]:
    return value if isinstance(value, (list, tuple)) else ()


def issue_text(issue: Mapping[str, Any]) -> str:
    """Render the issue fields used for hardware-target extraction."""

    labels = " ".join(
        _text(label.get("name")) if isinstance(label, Mapping) else _text(label)
        for label in _items(issue.get("labels"))
    )
    comments = " ".join(
        _text(comment.get("body")) if isinstance(comment, Mapping) else _text(comment)
        for comment in _items(issue.get("comments"))
    )
    return "\n".join(
        (_text(issue.get("title")), _text(issue.get("body")), labels, comments)
    )


def _strip_environment_sections(value: str) -> str:
    cleaned = ENVIRONMENT_DETAILS_RE.sub("", value)
    cleaned = UNHEADED_COLLECT_ENV_RE.sub("", cleaned)
    headings = list(ANY_HEADING_RE.finditer(cleaned))
    if not headings:
        return cleaned

    kept = [cleaned[: headings[0].start()]]
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(cleaned)
        if ENVIRONMENT_HEADING_RE.match(heading.group(0)):
            continue
        kept.append(cleaned[heading.start() : end])
    return "\n".join(kept)


def problem_text(issue: Mapping[str, Any]) -> str:
    """Return issue narrative with collect-env template sections removed."""

    parts = [_text(issue.get("title")), _strip_environment_sections(_text(issue.get("body")))]
    parts.extend(
        _strip_environment_sections(
            _text(comment.get("body")) if isinstance(comment, Mapping) else _text(comment)
        )
        for comment in _items(issue.get("comments"))
    )
    return "\n".join(parts)


def extract_gfx_targets(issue_or_text: Mapping[str, Any] | str) -> list[str]:
    """Extract normalized gfx targets from an issue or plain text."""

    rendered = (
        issue_text(issue_or_text)
        if isinstance(issue_or_text, Mapping)
        else _text(issue_or_text)
    )
    targets = [match.group(0).casefold() for match in GFX_RE.finditer(rendered)]
    for pattern, target in PRODUCT_TARGETS:
        if pattern.search(rendered):
            targets.append(target)
    return list(dict.fromkeys(targets))


def _normalize_architectures(values: Any) -> list[str]:
    if isinstance(values, str):
        candidates: Sequence[Any] = (values,)
    elif isinstance(values, (list, tuple, set, frozenset)):
        candidates = tuple(values)
    else:
        candidates = ()

    normalized: list[str] = []
    for candidate in candidates:
        match = GFX_RE.search(_text(candidate))
        if match:
            normalized.append(match.group(0).casefold())
    return list(dict.fromkeys(normalized))


def _hardware_snapshot(
    hardware: LocalHardwareLike | Mapping[str, Any] | None,
) -> tuple[list[str], int, float | None]:
    if hardware is None:
        return [], 0, None

    if isinstance(hardware, Mapping):
        raw_architectures = hardware.get("architectures", ())
        raw_count = hardware.get("gpu_count")
        raw_vram = hardware.get("vram_gb")
    else:
        raw_architectures = getattr(hardware, "architectures", ())
        raw_count = getattr(hardware, "gpu_count", None)
        raw_vram = getattr(hardware, "vram_gb", None)

    architectures = _normalize_architectures(raw_architectures)
    try:
        count = max(0, int(raw_count)) if raw_count is not None else len(architectures)
    except (TypeError, ValueError):
        count = len(architectures)
    count = max(count, len(architectures))
    try:
        vram = float(raw_vram) if raw_vram is not None else None
    except (TypeError, ValueError):
        vram = None
    return architectures, count, vram


def architecture_match(
    gfx_targets: Sequence[str],
    hardware: LocalHardwareLike | Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Compare normalized issue targets with duck-typed local hardware."""

    targets = _normalize_architectures(gfx_targets)
    local, _gpu_count, _vram_gb = _hardware_snapshot(hardware)
    if not local:
        return {
            "status": "unknown",
            "detail": "No AMD GPU was detected on the local host",
            "targets": targets,
            "local": [],
        }
    if not targets:
        return {
            "status": "unspecified",
            "detail": "The issue does not specify a target architecture",
            "targets": [],
            "local": sorted(local),
        }

    exact = sorted(set(targets) & set(local))
    if exact:
        return {
            "status": "exact",
            "detail": f"Target architecture matches local hardware: {exact}",
            "targets": targets,
            "local": sorted(local),
        }

    target_families = {
        ARCHITECTURE_FAMILY[target]
        for target in targets
        if target in ARCHITECTURE_FAMILY
    }
    local_families = {
        ARCHITECTURE_FAMILY[target]
        for target in local
        if target in ARCHITECTURE_FAMILY
    }
    if target_families & local_families:
        return {
            "status": "same_family",
            "detail": (
                "Same architecture family but different models "
                f"(local {sorted(local)}, target {targets})"
            ),
            "targets": targets,
            "local": sorted(local),
        }
    return {
        "status": "mismatch",
        "detail": (
            f"Target architectures {targets} are a different generation from "
            f"local {sorted(local)}; kernel-level behavior cannot be reproduced "
            "on this host"
        ),
        "targets": targets,
        "local": sorted(local),
    }


def classify_gpu_requirements(
    issue: Mapping[str, Any],
    hardware: LocalHardwareLike | Mapping[str, Any] | None = None,
    *,
    local_hardware: LocalHardwareLike | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify an issue's execution, validation, and local hardware needs.

    ``local_hardware`` is a keyword alias for callers that prefer the explicit
    name.  Passing both hardware arguments is an error.
    """

    if not isinstance(issue, Mapping):
        raise TypeError("issue must be a mapping")
    if hardware is not None and local_hardware is not None:
        raise ValueError("pass either hardware or local_hardware, not both")
    selected_hardware = local_hardware if local_hardware is not None else hardware

    narrative = problem_text(issue)
    complete_text = issue_text(issue)
    stage_signals = [
        name for name, pattern in STAGE_SIGNALS if pattern.search(narrative)
    ]
    device_execution = bool(DEVICE_EXECUTION_RE.search(narrative))
    targets = extract_gfx_targets(complete_text)
    non_linux = bool(NON_LINUX_RE.search(narrative))

    pre_device = [stage for stage in stage_signals if stage in PRE_DEVICE_STAGES]
    if pre_device and not device_execution:
        failure_stage = pre_device[0]
    elif device_execution:
        failure_stage = "device_runtime"
    elif stage_signals:
        failure_stage = stage_signals[0]
    else:
        failure_stage = "unknown"

    reproduction_required = failure_stage in {"device_runtime", "build"}
    validation_required = reproduction_required or bool(targets) or device_execution
    topology = _topology(narrative, reproduction_required, targets)
    test_types = _test_types(narrative, failure_stage, validation_required)
    duration_class = _duration(test_types, topology)
    match = architecture_match(targets, selected_hardware)
    large_model = bool(LARGE_MODEL_RE.search(narrative))
    _local_architectures, gpu_count, _vram_gb = _hardware_snapshot(selected_hardware)

    return {
        "failure_stage": failure_stage,
        "failure_stage_signals": stage_signals,
        "reproduction_required": reproduction_required,
        "validation_required": validation_required,
        "topology": topology,
        "test_types": test_types,
        "duration_class": duration_class,
        "hardware_targets": list(targets[:12]),
        "gfx_targets": list(targets[:12]),
        "architecture_match": match,
        "locally_reproducible": _locally_reproducible(
            reproduction_required,
            match,
            topology,
            gpu_count,
            large_model,
            non_linux,
        ),
        "large_model": large_model,
        "non_linux": non_linux,
        "reasons": _reasons(
            failure_stage,
            validation_required,
            targets,
            topology,
            match,
            large_model,
        ),
    }


def _topology(text: str, reproduce: bool, targets: Sequence[str]) -> str:
    if MULTI_NODE_RE.search(text):
        return "multi_node"
    if MULTI_GPU_RE.search(text):
        return "multi_gpu"
    if reproduce or targets:
        return "single_gpu"
    return "cpu_only"


def _test_types(text: str, failure_stage: str, validate: bool) -> list[str]:
    lowered = text.casefold()
    test_types: list[str] = []
    if any(
        token in lowered
        for token in ("performance", "throughput", "latency", "slower", "tflops")
    ):
        test_types.append("performance")
    if any(
        token in lowered
        for token in ("incorrect", "nan", "accuracy", "precision", "wrong result")
    ):
        test_types.append("correctness")
    if any(
        token in lowered
        for token in ("crash", "hang", "fault", "reset", "segfault", "deadlock")
    ):
        test_types.append("stability")
    if failure_stage == "build" or "hipcc" in lowered:
        test_types.append("build_or_kernel")
    if failure_stage in PRE_DEVICE_STAGES:
        test_types.append("software_only")
    if not test_types and validate:
        test_types.append("smoke")
    return test_types


def _duration(test_types: Sequence[str], topology: str) -> str:
    if "performance" in test_types or topology in {"multi_gpu", "multi_node"}:
        return "long"
    if {"stability", "correctness"} & set(test_types):
        return "medium"
    return "short"


def _locally_reproducible(
    reproduce: bool,
    match: Mapping[str, Any],
    topology: str,
    gpu_count: int,
    large_model: bool,
    non_linux: bool,
) -> dict[str, Any]:
    if non_linux:
        return {
            "verdict": False,
            "reason": "The issue is limited to a non-Linux platform",
        }
    if not reproduce:
        return {
            "verdict": True,
            "reason": "Reproduction does not require a kernel on the target GPU",
        }
    if match["status"] == "unknown":
        return {
            "verdict": False,
            "reason": "No AMD GPU was detected on the local host",
        }
    if match["status"] in {"mismatch", "same_family"}:
        return {"verdict": False, "reason": _text(match["detail"])}
    if large_model:
        return {
            "verdict": False,
            "reason": "The model is too large for workstation-class VRAM",
        }
    if topology == "multi_node":
        return {"verdict": False, "reason": "A multi-node topology is required"}
    if topology == "multi_gpu" and gpu_count < 2:
        return {
            "verdict": False,
            "reason": (
                "A multi-GPU topology is required, but only "
                f"{gpu_count} local GPU(s) were detected"
            ),
        }
    return {"verdict": True, "reason": _text(match["detail"])}


def _reasons(
    failure_stage: str,
    validate: bool,
    targets: Sequence[str],
    topology: str,
    match: Mapping[str, Any],
    large_model: bool,
) -> list[str]:
    labels = {
        "packaging": "Failure occurs during packaging or installation, before device use",
        "import": "Failure occurs during import, before device use",
        "config": "Failure occurs while parsing configuration, before device use",
        "api": "Failure occurs at the service or protocol layer, before device use",
        "build": (
            "Failure occurs during compilation and requires a toolchain, but "
            "not necessarily the target GPU"
        ),
        "device_runtime": (
            "Failure occurs during device execution and must be reproduced on "
            "the target GPU"
        ),
        "unknown": "The failure stage cannot be determined from the issue text",
    }
    reasons = [labels[failure_stage]]
    if targets:
        reasons.append(f"Target architectures: {', '.join(targets[:6])}")
    if match["status"] in {"mismatch", "same_family"}:
        reasons.append(_text(match["detail"]))
    if large_model:
        reasons.append("The issue involves a very large model with high VRAM demand")
    if topology in {"multi_gpu", "multi_node"}:
        reasons.append(f"A {topology} topology is required")
    if not validate:
        reasons.append("Current evidence does not indicate that a GPU is required")
    return reasons
