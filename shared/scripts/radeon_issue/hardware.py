"""RX 7900/gfx1100 inventory and deterministic issue gate."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from importlib import metadata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

TARGET_GFX = "gfx1100"
KFD_NODES = Path("/sys/class/kfd/kfd/topology/nodes")

GFX_RE = re.compile(r"\bgfx\d{3,4}\b", re.IGNORECASE)
PRODUCT_TARGETS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:radeon\s+)?rx\s*7900(?:\s*(?:xtx|xt))?\b|\b7900xtx\b", re.I), "gfx1100"),
    (re.compile(r"\b(?:radeon\s+)?rx\s*(?:7800|7700)\b", re.I), "gfx1101"),
    (re.compile(r"\b(?:radeon\s+)?rx\s*9070\b|\br9700\b", re.I), "gfx1201"),
    (re.compile(r"\b(?:mi300x?|mi308x?|mi325x?)\b", re.I), "gfx942"),
    (re.compile(r"\b(?:mi350x?|mi355x?|mi35x|mi450|mi455x)\b", re.I), "gfx950"),
    (re.compile(r"\b(?:mi210|mi250x?|mi100)\b", re.I), "gfx90a"),
    (re.compile(r"\b(?:780m|strix\s+halo|ryzen\s+ai\s+max)\b", re.I), "gfx1103"),
)
NVIDIA_RE = re.compile(
    r"\b(?:nvidia[- ]only|requires?\s+(?:an?\s+)?nvidia|"
    r"rtx\s*\d{3,4}|gtx\s*\d{3,4}|h100|h200|a100|a6000|v100|"
    r"sm[_ -]?\d{2,3}|cuda[- ]only)\b",
    re.IGNORECASE,
)
NVIDIA_EXCLUSIVE_RE = re.compile(
    r"\b(?:nvidia[- ]only|requires?\s+(?:an?\s+)?nvidia|cuda[- ]only)\b",
    re.IGNORECASE,
)
AMD_CONTEXT_RE = re.compile(r"\b(?:amd|rocm|radeon|hip)\b", re.IGNORECASE)
NON_LINUX_RE = re.compile(
    r"\b(?:windows\s*(?:10|11)?|win32|wsl2?|macos|osx|darwin)[- ]only\b|"
    r"\[(?:windows|macos)\]|\brequires?\s+(?:windows|macos)\b",
    re.IGNORECASE,
)
MULTI_NODE_RE = re.compile(
    r"\b(?:multi[- ]node|multiple\s+nodes|cross[- ]node|2\+?\s*nodes|"
    r"distributed\s+across\s+nodes)\b",
    re.IGNORECASE,
)
MULTI_GPU_RE = re.compile(
    r"\b(?:multi[- ]gpu|multiple\s+gpus?|dual[- ]gpu|"
    r"(?:tp|tensor\s+parallel|ep|expert\s+parallel|dp)\s*[=:]?\s*[2-9]\d*)\b",
    re.IGNORECASE,
)
VRAM_RE = re.compile(
    r"\b(?:requires?|needs?|minimum|min\.?|at\s+least)?\s*"
    r"(\d{2,3}(?:\.\d+)?)\s*(?:gb|gib)\s*"
    r"(?:of\s+)?(?:vram|gpu\s+memory|video\s+memory)\b",
    re.IGNORECASE,
)
LARGE_MODEL_RE = re.compile(
    r"\b(?:llama[- ]?[34]?[- ]?(70|405)b|(?:deepseek|kimi)[-\w]*(?:236|671)b|"
    r"(\d{3,4})b\s+(?:model|parameters?))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class LocalHardware:
    architectures: tuple[str, ...]
    gpu_count: int
    vram_gb: float | None
    source: str
    rocm_version: str | None = None
    driver_version: str | None = None
    dependencies: dict[str, str | None] | None = None

    def matches_target(self, target_arch: str) -> bool:
        target = str(target_arch).strip().casefold()
        return bool(target) and bool(self.architectures) and set(
            value.casefold() for value in self.architectures
        ) == {target}

    @property
    def exact_gfx1100(self) -> bool:
        """Compatibility property for existing callers and persisted tests."""
        return self.matches_target(TARGET_GFX)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["dependencies"] = dict(self.dependencies or {})
        return payload | {"exact_gfx1100": self.exact_gfx1100}


@dataclass(frozen=True, slots=True)
class GateDecision:
    classification: str
    accepted: bool
    reasons: tuple[str, ...]
    targets: tuple[str, ...]
    required_vram_gb: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _properties(path: Path) -> dict[str, int]:
    result: dict[str, int] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("-").isdigit():
            result[parts[0]] = int(parts[1])
    return result


def _gfx_from_version(version: int) -> str | None:
    if version <= 0:
        return None
    major, minor, step = version // 10000, (version // 100) % 100, version % 100
    return f"gfx{major}{minor}{step:x}" if step > 9 else f"gfx{major}{minor}{step}"


def _sysfs_vram_gb() -> float | None:
    values: list[int] = []
    drm = Path("/sys/class/drm")
    for candidate in drm.glob("card*/device/mem_info_vram_total") if drm.is_dir() else ():
        try:
            amount = int(candidate.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if amount > 0:
            values.append(amount)
    return max(values) / (1024**3) if values else None


def _rocminfo_arches(
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> tuple[str, ...]:
    if not shutil.which("rocminfo"):
        return ()
    try:
        process = runner(
            ["rocminfo"], capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    return tuple(dict.fromkeys(match.casefold() for match in GFX_RE.findall(process.stdout)))


def detect_local_hardware(
    nodes_dir: Path | None = None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> LocalHardware:
    root = nodes_dir or KFD_NODES
    arches: list[str] = []
    if root.is_dir():
        for node in sorted(root.iterdir()):
            values = _properties(node / "properties")
            gfx = _gfx_from_version(values.get("gfx_target_version", 0))
            if gfx:
                arches.append(gfx)
    source = "kfd"
    if not arches:
        arches = list(_rocminfo_arches(runner))
        source = "rocminfo" if arches else "none"
    return LocalHardware(
        architectures=tuple(arches),
        gpu_count=len(arches),
        vram_gb=_sysfs_vram_gb(),
        source=source,
        rocm_version=_first_line(
            Path("/opt/rocm/.info/version"),
            Path("/opt/rocm/.info/version-dev"),
        ),
        driver_version=_first_line(Path("/sys/module/amdgpu/version")),
        dependencies={
            package: _package_version(package)
            for package in ("torch", "vllm", "triton", "aiter", "numpy")
        },
    )


def require_gfx1100(hardware: LocalHardware) -> None:
    require_arch(hardware, TARGET_GFX, label="RX 7900")


def require_arch(
    hardware: LocalHardware,
    target_arch: str,
    *,
    label: str | None = None,
) -> None:
    target = str(target_arch).strip().casefold()
    if not target:
        raise ValueError("target architecture must be non-empty")
    if not hardware.matches_target(target):
        detected = ", ".join(hardware.architectures) or "none"
        raise RuntimeError(
            f"{label or target} gate failed: expected only {target}, detected {detected}"
        )


def issue_text(issue: dict[str, Any]) -> str:
    labels = issue.get("labels") or []
    rendered_labels = " ".join(
        str(label.get("name", "")) if isinstance(label, dict) else str(label)
        for label in labels
    )
    comments = " ".join(
        str(comment.get("body", ""))
        for comment in (issue.get("comments") or [])
        if isinstance(comment, dict)
    )
    return "\n".join(
        (
            str(issue.get("title", "")),
            str(issue.get("body", "")),
            rendered_labels,
            comments,
        )
    )


def extract_targets(text: str) -> tuple[str, ...]:
    targets = [match.casefold() for match in GFX_RE.findall(text)]
    for pattern, target in PRODUCT_TARGETS:
        if pattern.search(text):
            targets.append(target)
    return tuple(dict.fromkeys(targets))


def required_vram_gb(text: str) -> float | None:
    explicit = [float(match) for match in VRAM_RE.findall(text)]
    if explicit:
        return max(explicit)
    model_sizes: list[int] = []
    for match in LARGE_MODEL_RE.finditer(text):
        groups = [group for group in match.groups() if group]
        model_sizes.extend(int(group) for group in groups)
    if not model_sizes:
        return None
    # Conservative fp16 lower bound; quantized repros can override by stating VRAM.
    return max(model_sizes) * 2.0


def classify_issue(
    issue: dict[str, Any],
    hardware: LocalHardware,
    *,
    target_arch: str = TARGET_GFX,
) -> GateDecision:
    text = issue_text(issue)
    targets = extract_targets(text)
    required = required_vram_gb(text)
    reasons: list[str] = []

    gpu_requirements = (
        (issue.get("score") or {}).get("gpu_requirements")
        if isinstance(issue.get("score"), dict)
        else {}
    ) or {}
    topology = str(gpu_requirements.get("topology", ""))
    non_linux = bool(gpu_requirements.get("non_linux"))

    if non_linux or NON_LINUX_RE.search(text):
        reasons.append("issue requires a non-Linux platform")
    if topology == "multi_node" or MULTI_NODE_RE.search(text):
        reasons.append("issue requires multiple nodes")
    if topology == "multi_gpu" or MULTI_GPU_RE.search(text):
        reasons.append("issue requires multiple GPUs")
    if required is not None and hardware.vram_gb is not None and required > hardware.vram_gb:
        reasons.append(
            f"estimated VRAM requirement {required:g} GiB exceeds local "
            f"{hardware.vram_gb:g} GiB"
        )

    target_arch = target_arch.casefold()
    has_target = target_arch in targets
    other_targets = tuple(target for target in targets if target != target_arch)
    nvidia_only = bool(NVIDIA_RE.search(text)) and not has_target and (
        bool(NVIDIA_EXCLUSIVE_RE.search(text)) or not AMD_CONTEXT_RE.search(text)
    )
    if nvidia_only:
        reasons.append("issue is NVIDIA-only")
    if targets and not has_target:
        reasons.append(
            "issue targets other AMD architecture(s): " + ", ".join(targets)
        )

    if reasons:
        return GateDecision("rejected", False, tuple(reasons), targets, required)
    if has_target and other_targets:
        return GateDecision(
            "multi_arch",
            True,
            (f"{target_arch} is explicitly included with other architectures",),
            targets,
            required,
        )
    if has_target:
        return GateDecision(
            "exact",
            True,
            (f"issue explicitly targets {target_arch}",),
            targets,
            required,
        )
    return GateDecision(
        "generic",
        True,
        ("no incompatible hardware, topology, OS, or VRAM requirement found",),
        targets,
        required,
    )


def gate_issues(
    issues: list[dict[str, Any]],
    hardware: LocalHardware,
    *,
    target_arch: str = TARGET_GFX,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for issue in issues:
        decision = classify_issue(issue, hardware, target_arch=target_arch)
        records.append(
            {
                "repo": issue.get("repository_url") or issue.get("repo"),
                "number": issue.get("number"),
                "title": issue.get("title"),
                "url": issue.get("html_url") or issue.get("url"),
                "decision": decision.to_dict(),
                "issue": issue,
            }
        )
    return records


def write_gate_outputs(
    records: list[dict[str, Any]],
    hardware: LocalHardware,
    json_path: Path,
    report_path: Path,
    *,
    stage: str,
    target_arch: str = TARGET_GFX,
) -> None:
    payload = {
        "schema_version": "radeon-hardware-gate.v1",
        "stage": stage,
        "target_architecture": target_arch,
        "local_hardware": hardware.to_dict(),
        "summary": {
            name: sum(
                1
                for record in records
                if record["decision"]["classification"] == name
            )
            for name in ("exact", "generic", "multi_arch", "rejected")
        },
        "records": records,
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        f"# {target_arch} Hardware Gate Report",
        "",
        f"- Stage: `{stage}`",
        f"- Local architectures: `{', '.join(hardware.architectures) or 'not detected'}`",
        f"- Local VRAM: `{hardware.vram_gb if hardware.vram_gb is not None else 'unknown'} GiB`",
        "",
        "## Summary",
        "",
    ]
    for name in ("exact", "generic", "multi_arch", "rejected"):
        lines.append(f"- `{name}`: {payload['summary'][name]}")
    lines.extend(("", "## Details", ""))
    for record in records:
        decision = record["decision"]
        reasons = "; ".join(decision["reasons"])
        lines.append(
            f"- #{record.get('number')} `{decision['classification']}` "
            f"{record.get('title', '')} — {reasons}"
        )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _first_line(*paths: Path) -> str | None:
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        if lines and lines[0].strip():
            return lines[0].strip()[:128]
    return None


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None
