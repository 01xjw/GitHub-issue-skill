#!/usr/bin/env python3
"""List candidates from a standalone radeon-issue run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args()
    path = args.run_dir / "phases" / "02-screen" / "candidates.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    candidates = payload.get("candidates", [])
    if args.as_json:
        print(json.dumps(candidates, ensure_ascii=False, indent=2))
        return 0
    for index, candidate in enumerate(candidates, 1):
        decision = candidate.get("decision", {}).get("classification", "?")
        print(
            f"{index:>2}. #{candidate.get('number')} [{decision}] "
            f"{candidate.get('title', '')}"
        )
    return 0 if candidates else 1


if __name__ == "__main__":
    raise SystemExit(main())
