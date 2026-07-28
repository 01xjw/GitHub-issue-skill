#!/usr/bin/env python3
"""Render concise summaries of standalone Radeon artifacts and runs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def summarize(payload: dict, source: Path | None = None) -> str:
    lines = [
        "",
        f"  {payload.get('schema_version', 'unknown artifact')}",
        "  " + "-" * 70,
    ]
    keys = (
        "task_id",
        "repo",
        "stage",
        "status",
        "fix_confirmed",
        "changed_files",
        "publication",
        "error",
    )
    for key in keys:
        if key in payload:
            value = payload[key]
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            text = " ".join(str(value).split())
            lines.append(f"    {key:<20} {text[:180]}")
    if source:
        lines.append(f"    {'source':<20} {source}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize standalone artifacts")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--run-dir", type=Path)
    args = parser.parse_args()
    if not args.file and not args.run_dir:
        parser.error("pass --file or --run-dir")
    targets: list[Path] = []
    if args.file:
        targets.append(args.file)
    if args.run_dir:
        state_file = args.run_dir / "state.json"
        if state_file.is_file():
            state = json.loads(state_file.read_text(encoding="utf-8"))
            targets.extend(
                Path(path)
                for path in state.get("artifacts", {}).values()
                if isinstance(path, str)
            )
        targets.extend(sorted((args.run_dir / "phases").glob("*/result.json")))
    seen: set[Path] = set()
    failures = 0
    for path in targets:
        if path in seen:
            continue
        seen.add(path)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            print(f"ERROR: {path}: {error}", file=sys.stderr)
            failures += 1
            continue
        print(summarize(payload, path))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
