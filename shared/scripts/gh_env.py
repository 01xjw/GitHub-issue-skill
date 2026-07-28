#!/usr/bin/env python3
"""Compatibility preflight for the standalone ``radeon-issue`` command."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from radeon_issue.hardware import detect_local_hardware  # noqa: E402


def repository_root() -> Path:
    for candidate in (HERE, *HERE.parents):
        if (candidate / "bin" / "radeon-issue").is_file():
            return candidate
    return HERE


def resolve_cli() -> Path | None:
    installed = shutil.which("radeon-issue")
    if installed:
        return Path(installed)
    candidates = [repository_root() / "bin" / "radeon-issue"]
    candidates.extend(
        ancestor / ".local" / "bin" / "radeon-issue"
        for ancestor in (HERE, *HERE.parents)
    )
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def checks() -> list[dict[str, str]]:
    cli = resolve_cli()
    results: list[dict[str, str]] = []
    for name in ("git", "gh"):
        results.append(
            {
                "name": name,
                "state": "OK" if shutil.which(name) else "FAIL",
                "detail": shutil.which(name) or "not installed",
            }
        )
    if cli:
        process = subprocess.run(
            [sys.executable, str(cli), "--help"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        state = "OK" if process.returncode == 0 else "FAIL"
        detail = str(cli) if state == "OK" else "CLI help failed"
    else:
        state, detail = "FAIL", "radeon-issue not installed"
    results.append({"name": "radeon-issue", "state": state, "detail": detail})
    hardware = detect_local_hardware()
    results.append(
        {
            "name": "rx7900-gate",
            "state": "OK" if hardware.exact_gfx1100 else "FAIL",
            "detail": ",".join(hardware.architectures) or "no AMD GPU",
        }
    )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone Radeon preflight")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true")
    parser.add_argument(
        "--print",
        dest="print_key",
        choices=("bin", "python", "root", "argv"),
    )
    parser.add_argument("--require", help="accepted for compatibility")
    args = parser.parse_args()
    cli = resolve_cli()
    if args.print_key:
        values = {
            "bin": str(cli or ""),
            "python": sys.executable,
            "root": str(repository_root()),
            "argv": f"{sys.executable} {cli}" if cli else "",
        }
        if not values[args.print_key]:
            return 1
        print(values[args.print_key])
        return 0
    result = checks()
    if args.as_json:
        print(json.dumps({"checks": result}, indent=2))
    else:
        print("\n  standalone radeon-issue preflight")
        print("  " + "-" * 56)
        for item in result:
            print(f"  [{item['state']:4}] {item['name']:<16} {item['detail']}")
        print()
    return 1 if any(item["state"] == "FAIL" for item in result) else 0


if __name__ == "__main__":
    raise SystemExit(main())
