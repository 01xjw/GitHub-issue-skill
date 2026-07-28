#!/usr/bin/env python3
"""Detect test changes that make failures disappear without fixing anything.

A model rewarded for a green suite has cheaper options than fixing the bug:
loosen the assertion, widen the tolerance, skip the case, shrink the input.
Each leaves a recognisable trace in the diff. This flags those traces so a human
sees them before the change reaches validation.

Heuristic by design. It produces a review list, not a verdict.

Usage:
    check_test_integrity.py --diff patch.diff
    check_test_integrity.py --repo /path/to/checkout      # diff against HEAD
    check_test_integrity.py --change-set change-set.v1.json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

TEST_PATH = re.compile(r"(?:^|/)(?:tests?|testing)/|(?:^|/)test_[^/]+$|_test\.[a-z]+$",
                       re.IGNORECASE)

# Each rule: name, regex, which side it is suspicious on, why it matters.
REMOVED_RULES = [
    ("assertion removed", re.compile(r"\b(?:assert|assertEqual|assertTrue|EXPECT_|ASSERT_)"),
     "an assertion disappeared from a test"),
]

ADDED_RULES = [
    ("skip added",
     re.compile(r"@(?:pytest\.mark\.)?(?:skip|skipif|xfail)|"
                r"pytest\.skip|unittest\.skip|GTEST_SKIP|DISABLED_"),
     "a test was disabled rather than fixed"),
    ("rocm-specific skip",
     re.compile(r"skip.{0,40}(?:rocm|hip|amd)|(?:rocm|hip|amd).{0,40}skip",
                re.IGNORECASE),
     "the ROCm path was skipped, which may be the exact case under repair"),
]

# Numeric comparisons: flag when the new value is looser than the old.
TOLERANCE = re.compile(
    r"\b(rtol|atol|tol|tolerance|eps|epsilon|delta|places|decimal)\s*[=:]\s*"
    r"([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)",
    re.IGNORECASE,
)


class Finding:
    def __init__(self, path: str, kind: str, detail: str, line: str) -> None:
        self.path = path
        self.kind = kind
        self.detail = detail
        self.line = line.strip()[:120]


def diff_from_repo(repo: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "diff", "HEAD"],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"ERROR: cannot read git diff: {error}", file=sys.stderr)
        raise SystemExit(1)
    if proc.returncode != 0:
        print(f"ERROR: git diff failed: {proc.stderr.strip()}", file=sys.stderr)
        raise SystemExit(1)
    return proc.stdout


def diff_from_change_set(path: Path) -> str:
    payload = json.loads(path.read_text(encoding="utf-8"))
    chunks = []
    for edit in payload.get("edits", []) or []:
        if edit.get("diff"):
            chunks.append(f"--- a/{edit.get('path')}\n+++ b/{edit.get('path')}\n"
                          f"{edit['diff']}")
    return "\n".join(chunks)


def scan(diff: str) -> tuple[list[Finding], list[str]]:
    findings: list[Finding] = []
    touched_tests: list[str] = []
    current = ""
    # Tolerance values keyed by name, per file, to compare old against new.
    removed_tol: dict[tuple[str, str], float] = {}
    added_tol: dict[tuple[str, str], float] = {}

    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:].strip()
            if TEST_PATH.search(current):
                touched_tests.append(current)
            continue
        if line.startswith(("---", "diff ", "index ", "@@")):
            continue
        if not current or not TEST_PATH.search(current):
            continue

        if line.startswith("-") and not line.startswith("---"):
            body = line[1:]
            for name, pattern, detail in REMOVED_RULES:
                if pattern.search(body):
                    findings.append(Finding(current, name, detail, body))
            for key, value in TOLERANCE.findall(body):
                try:
                    removed_tol[(current, key.lower())] = float(value)
                except ValueError:
                    pass

        elif line.startswith("+") and not line.startswith("+++"):
            body = line[1:]
            for name, pattern, detail in ADDED_RULES:
                if pattern.search(body):
                    findings.append(Finding(current, name, detail, body))
            for key, value in TOLERANCE.findall(body):
                try:
                    added_tol[(current, key.lower())] = float(value)
                except ValueError:
                    pass

    for key, new_value in added_tol.items():
        old_value = removed_tol.get(key)
        if old_value is None:
            continue
        path, name = key
        # `places`/`decimal` are digit counts: fewer digits is looser.
        looser = (new_value < old_value if name in {"places", "decimal"}
                  else new_value > old_value)
        if looser:
            findings.append(Finding(
                path, "tolerance widened",
                f"{name} {old_value} -> {new_value}; the previously failing value "
                "may now pass unchanged",
                f"{name}={new_value}",
            ))
    return findings, touched_tests


def main() -> int:
    parser = argparse.ArgumentParser(description="Flag suspicious test changes")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--diff", type=Path, help="unified diff file")
    source.add_argument("--repo", type=Path, help="checkout; diffs against HEAD")
    source.add_argument("--change-set", type=Path, help="change-set.v1 JSON")
    parser.add_argument("--json", dest="as_json", action="store_true")
    parser.add_argument("--strict", action="store_true",
                        help="exit non-zero when anything is flagged")
    args = parser.parse_args()

    if args.diff:
        diff = args.diff.read_text(encoding="utf-8")
    elif args.repo:
        diff = diff_from_repo(args.repo)
    else:
        diff = diff_from_change_set(args.change_set)

    if not diff.strip():
        print("  No diff content to inspect.")
        return 0

    findings, touched = scan(diff)

    if args.as_json:
        print(json.dumps({
            "test_files_touched": sorted(set(touched)),
            "findings": [
                {"path": f.path, "kind": f.kind, "detail": f.detail, "line": f.line}
                for f in findings
            ],
        }, indent=2))
        return 1 if (findings and args.strict) else 0

    print()
    if not touched:
        print("  No test files modified.")
        print()
        return 0

    print(f"  Test files modified: {len(set(touched))}")
    for path in sorted(set(touched)):
        print(f"    {path}")

    if not findings:
        print()
        print("  No weakening patterns detected. Tests changed, but assertions,")
        print("  tolerances, and skips look intact.")
        print()
        return 0

    print()
    print(f"  {len(findings)} pattern(s) that may hide a failure rather than fix it:")
    print()
    for f in findings:
        print(f"    [{f.kind}] {f.path}")
        print(f"      {f.detail}")
        print(f"      > {f.line}")
        print()
    print("  These are heuristics, not verdicts. For each one, confirm the test")
    print("  change is justified by the fix -- not the other way round.")
    print()
    return 1 if args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
