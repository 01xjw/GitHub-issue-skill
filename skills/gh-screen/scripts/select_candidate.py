#!/usr/bin/env python3
"""Record a Mode A selection and emit the intake.v1 handoff.

Selecting is a reviewable event, not a file copy: the engine writes a
review_events row, flips review_status to `selected`, builds the handoff from
the issue snapshot, and stores it. This script drives that through the engine's
own Phase0Store so the audit trail is identical to the web review board.

Must run with the engine interpreter:

    "$(gh_env.py --print python)" select_candidate.py --record-id '<id>'
"""

from __future__ import annotations

import argparse
import json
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Select a candidate for LOCATE")
    parser.add_argument("--record-id", required=True,
                        help="screening record id from list_candidates.py")
    parser.add_argument("--root", type=Path, help="github-agent-project path")
    parser.add_argument("--db", type=Path, help="explicit store path")
    parser.add_argument("--actor", default="gh-screen",
                        help="who is selecting; recorded in the audit trail")
    parser.add_argument("--reason", default="selected via gh-screen skill")
    parser.add_argument("--mode", default="A", choices=("A", "B"))
    parser.add_argument("--out", type=Path,
                        help="also write the handoff here (default: engine artifacts dir only)")
    args = parser.parse_args()

    root = args.root or resolve_project_root()
    if root is None:
        print("ERROR: github-agent-project not found; set GH_PROJECT_ROOT",
              file=sys.stderr)
        return 1

    try:
        from github_agent.storage import Phase0Store
    except ImportError as error:
        print(
            f"ERROR: cannot import github_agent ({error}).\n"
            '       Run with: "$(gh_env.py --print python)" select_candidate.py ...',
            file=sys.stderr,
        )
        return 2

    db_path = args.db or root / "data" / "phase0.db"
    if not db_path.is_file():
        print(f"ERROR: no store at {db_path}", file=sys.stderr)
        return 1

    store = Phase0Store(db_path, root)

    if store.get_record(args.record_id) is None:
        print(
            f"ERROR: no screening record {args.record_id!r}.\n"
            "       Copy the id exactly from list_candidates.py output.",
            file=sys.stderr,
        )
        return 1

    try:
        result = store.review(
            args.record_id,
            actor=args.actor,
            action="select",
            reason=args.reason,
            mode=args.mode,
        )
    except ValueError as error:
        # The common case: the record is deferred, not accepted.
        print(
            f"ERROR: {error}\n"
            "       Only accepted candidates go straight to LOCATE. A deferred "
            "record must go through the escalation flow instead.",
            file=sys.stderr,
        )
        return 1

    if result is None:
        print(f"ERROR: review returned nothing for {args.record_id}", file=sys.stderr)
        return 1

    task_id = result.get("task_id") or (result.get("handoff") or {}).get("task_id")
    if not task_id:
        # review() returns the created intake task; shapes differ by version.
        for value in result.values():
            if isinstance(value, dict) and value.get("task_id"):
                task_id = value["task_id"]
                break
    if not task_id:
        print(f"ERROR: selection succeeded but no task_id came back: {result}",
              file=sys.stderr)
        return 1

    artifact = root / "artifacts" / "intake-handoffs" / f"{task_id}.json"
    if not artifact.is_file():
        print(f"ERROR: handoff not written at {artifact}", file=sys.stderr)
        return 1

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(artifact.read_text(encoding="utf-8"), encoding="utf-8")

    print(json.dumps({
        "task_id": task_id,
        "record_id": args.record_id,
        "handoff": str(artifact),
        "copied_to": str(args.out) if args.out else None,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
