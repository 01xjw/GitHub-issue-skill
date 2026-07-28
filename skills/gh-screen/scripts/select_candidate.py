#!/usr/bin/env python3
"""Select one already-gated candidate in a standalone run."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for candidate in (HERE, *HERE.parents):
    if (candidate / "radeon_issue").is_dir():
        sys.path.insert(0, str(candidate))
        break
    scripts = candidate / "shared" / "scripts"
    if (scripts / "radeon_issue").is_dir():
        sys.path.insert(0, str(scripts))
        break

from radeon_issue.state import RunState  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--issue", type=int, required=True)
    args = parser.parse_args()
    state = RunState.open(args.run_dir)
    payload = json.loads(
        (state.path / "phases" / "02-screen" / "candidates.json").read_text(
            encoding="utf-8"
        )
    )
    matches = [
        item
        for item in payload.get("candidates", [])
        if int(item.get("number") or -1) == args.issue
        and item.get("decision", {}).get("accepted") is True
    ]
    if not matches:
        print("ERROR: Issue is absent or rejected", file=sys.stderr)
        return 1
    selected = matches[0]
    state.set_value("selected_issue", selected["issue"])
    state.set_value("hardware_classification", selected["decision"])
    task_id = f"gh-{state.config['repo'].split('/', 1)[1].casefold()}-{args.issue}"
    state.merge_config({"task_id": task_id, "issue_number": args.issue})
    print(json.dumps({"task_id": task_id, "issue": args.issue}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
