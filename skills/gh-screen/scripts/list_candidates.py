#!/usr/bin/env python3
"""Rank Phase 0 candidates from the store and print a table to choose from.

Reads the engine's SQLite store directly through its own Phase0Store class, so
this stays a light local query rather than another CLI round trip. Must be run
with the engine interpreter:

    "$(gh_env.py --print python)" list_candidates.py --limit 20

Columns are chosen to make the *reason to hesitate* visible, not just the score:
hardware fit and NV-only mentions decide more real outcomes than `overall` does.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Shared scripts sit beside this one once installed, but live in shared/scripts
# while developing in the repo. Support both so the script is testable in place.
_HERE = Path(__file__).resolve().parent
for _candidate in (_HERE, _HERE.parents[2] / "shared" / "scripts"):
    if (_candidate / "gh_env.py").is_file():
        sys.path.insert(0, str(_candidate))
        break
from gh_env import resolve_project_root  # noqa: E402

# Hardware named in an issue that means the report is not about an AMD part.
NV_ONLY = re.compile(
    r"\b(?:RTX\s?\d{3,4}|GTX\s?\d{3,4}|H100|H200|A100|A6000|V100|SM\d{2,3}|"
    r"CUDA\s+capability)\b",
    re.IGNORECASE,
)


def load_store(root: Path, db: Path | None):
    try:
        from github_agent.storage import Phase0Store
    except ImportError as error:
        print(
            f"ERROR: cannot import github_agent ({error}).\n"
            "       Run this with the engine interpreter:\n"
            '         "$(gh_env.py --print python)" list_candidates.py ...',
            file=sys.stderr,
        )
        raise SystemExit(2)
    path = db or root / "data" / "phase0.db"
    if not path.is_file():
        print(
            f"ERROR: no store at {path}.\n"
            "       Build it first: github-agent build-store --output <project-root>",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return Phase0Store(path, root)


def local_arch(root: Path) -> set[str]:
    """gfx targets present on this machine, for the hardware-fit column.

    Reads the KFD topology through the engine's own detector, so the skill and
    the engine agree on what this box can run. Empty set means "unknown", which
    renders as '?' rather than a false 'no'.
    """
    try:
        from github_agent.hardware import local_architectures
    except ImportError:
        return set()
    try:
        return {str(arch).casefold() for arch in local_architectures()}
    except Exception:
        return set()


def hardware_fit(record: dict, mine: set[str]) -> str:
    """Can this machine plausibly reproduce the issue?"""
    if not mine:
        return "?"
    gpu = ((record.get("record", {}) or {}).get("scores", {}) or {}).get(
        "gpu_requirements", {}
    ) or {}
    if gpu.get("locally_reproducible") is True:
        return "yes"
    if gpu.get("locally_reproducible") is False:
        return "no"
    targets = {str(t).casefold() for t in (gpu.get("hardware_targets") or [])}
    if targets and targets & mine:
        return "yes"
    if targets:
        return "no"
    return "?"


def nv_only_flag(row: dict, detail: dict | None) -> str:
    """Flag NV-only hardware in the title/body. Screening under-weights this."""
    text = row.get("title", "")
    if detail:
        text += " " + str((detail.get("record", {}) or {}).get("issue_ref", {}).get("title", ""))
        text += " " + str(detail.get("body", ""))[:4000]
    return "NV" if NV_ONLY.search(text) else ""


def main() -> int:
    parser = argparse.ArgumentParser(description="List Phase 0 candidates")
    parser.add_argument("--root", type=Path, help="github-agent-project path")
    parser.add_argument("--db", type=Path, help="explicit store path")
    parser.add_argument("--repo", help="filter to one owner/name")
    parser.add_argument("--difficulty", default="easy",
                        help="easy|medium|hard, or 'any'")
    parser.add_argument("--review-status", default="candidate",
                        help="candidate|selected|deferred|dropped, or 'any'")
    parser.add_argument("--issue-type", help="bug|feature_gap|feature_new")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--local-only", action="store_true",
                        help="only issues this machine can plausibly reproduce")
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args()

    root = (args.root or resolve_project_root())
    if root is None:
        print("ERROR: github-agent-project not found; set GH_PROJECT_ROOT",
              file=sys.stderr)
        return 1

    store = load_store(root, args.db)
    rows = store.list_records(
        repo=args.repo,
        issue_type=args.issue_type,
        difficulty=None if args.difficulty == "any" else args.difficulty,
        review_status=None if args.review_status == "any" else args.review_status,
        limit=max(args.limit * 4, 40),
    )
    # Only accepted records may be selected downstream, so do not offer others.
    rows = [r for r in rows if r.get("decision") == "accepted"]

    mine = local_arch(root)
    enriched = []
    for row in rows:
        detail = store.get_record(row["record_id"])
        entry = dict(row)
        entry["hw_fit"] = hardware_fit(detail or {}, mine)
        entry["nv_flag"] = nv_only_flag(row, detail)
        enriched.append(entry)

    if args.local_only:
        enriched = [e for e in enriched if e["hw_fit"] == "yes"]
    enriched = enriched[: args.limit]

    if args.as_json:
        print(json.dumps(enriched, ensure_ascii=False, indent=2))
        return 0

    if not enriched:
        print("\n  No accepted candidates match that filter.")
        print("  Try --difficulty any, --review-status any, or a fresh scan.\n")
        return 1

    print(f"\n  Accepted candidates  (difficulty={args.difficulty}, "
          f"local gfx={','.join(sorted(mine)) or 'unknown'})\n")
    print(f"  {'#':>2}  {'repo':<22} {'issue':>7}  {'score':>5}  "
          f"{'type':<12} {'hw':<4} {'':<3} title")
    print("  " + "-" * 108)
    for index, row in enumerate(enriched, 1):
        title = row.get("title", "")
        title = title if len(title) <= 44 else title[:43] + "\u2026"
        print(f"  {index:>2}  {row['repo']:<22} {row['number']:>7}  "
              f"{row.get('overall', 0):>5.2f}  {row.get('issue_type', ''):<12} "
              f"{row['hw_fit']:<4} {row['nv_flag']:<3} {title}")

    print("\n  Legend: hw = can this machine reproduce it; NV = NVIDIA-only "
          "hardware named in the issue")
    print("  A score reflects issue text only. Nothing here has read the code.\n")
    print("  record ids (for select_candidate.py):")
    for index, row in enumerate(enriched, 1):
        print(f"    {index:>2}  {row['record_id']}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
