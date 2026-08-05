"""Canonical AMD GPU aliases and architecture-family metadata."""

from __future__ import annotations

import re

GFX_RE = re.compile(r"\bgfx[0-9a-f]{3,4}\b", re.IGNORECASE)

PRODUCT_TARGETS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:radeon\s+)?rx\s*7900(?:\s*(?:xtx|xt))?\b|\b7900xtx\b",
            re.IGNORECASE,
        ),
        "gfx1100",
    ),
    (
        re.compile(r"\b(?:radeon\s+)?rx\s*(?:7800|7700)\b", re.IGNORECASE),
        "gfx1101",
    ),
    (
        re.compile(r"\b(?:radeon\s+)?rx\s*9070\b|\br9700\b", re.IGNORECASE),
        "gfx1201",
    ),
    (re.compile(r"\b(?:mi300x?|mi308x?|mi325x?)\b", re.IGNORECASE), "gfx942"),
    (
        re.compile(
            r"\b(?:mi350x?|mi355x?|mi35x|mi450|mi455x)\b",
            re.IGNORECASE,
        ),
        "gfx950",
    ),
    (re.compile(r"\b(?:mi210|mi250x?)\b", re.IGNORECASE), "gfx90a"),
    (re.compile(r"\bmi100\b", re.IGNORECASE), "gfx908"),
    (re.compile(r"\b780m\b", re.IGNORECASE), "gfx1103"),
    (
        re.compile(r"\b(?:strix\s+halo|ryzen\s+ai\s+max)\b", re.IGNORECASE),
        "gfx1151",
    ),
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

GFX_DISPLAY_NAMES = {
    "gfx908": "MI100",
    "gfx90a": "MI200 series",
    "gfx942": "MI300/MI325",
    "gfx950": "MI350/MI355",
    "gfx1100": "RX 7900",
    "gfx1101": "RX 7700/7800",
    "gfx1103": "Radeon 780M",
    "gfx1151": "Strix Halo",
    "gfx1201": "RX 9070/R9700",
}


def extract_gfx_targets(text: str) -> list[str]:
    """Extract normalized gfx IDs and product aliases from text."""

    targets = [match.group(0).casefold() for match in GFX_RE.finditer(text)]
    for pattern, target in PRODUCT_TARGETS:
        if pattern.search(text):
            targets.append(target)
    return list(dict.fromkeys(targets))


def resolve_gpu_target(value: str) -> str | None:
    """Resolve one user-facing GPU or gfx name to a normalized gfx ID."""

    rendered = str(value).strip()
    match = GFX_RE.fullmatch(rendered)
    if match:
        return match.group(0).casefold()
    for pattern, target in PRODUCT_TARGETS:
        if pattern.search(rendered):
            return target
    return None


def architecture_family(gfx: str) -> str | None:
    return ARCHITECTURE_FAMILY.get(str(gfx).strip().casefold())


def display_gpu(gfx: str) -> str:
    normalized = str(gfx).strip().casefold()
    name = GFX_DISPLAY_NAMES.get(normalized)
    return f"{normalized} ({name})" if name else normalized
