#!/usr/bin/env python3
"""Check a PR body: disclosure intact, validation claims not overstated.

Two independent failure modes, both easy to introduce while polishing prose:

  1. The AI disclosure gets edited away. "Remove the AI tells" and "remove the
     statement that an AI wrote this" are different instructions; the second is
     never acceptable.
  2. The validation section claims more than the evidence supports. This is the
     failure that costs a maintainer real time.

Usage:
    check_disclosure.py --solution-report solution-report.v1.json
    check_disclosure.py --body pr_body.md --fix-confirmed null
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Any one of these is enough to count as disclosure. The gaps are generous
# because the wording is configurable per repository -- a false "missing
# disclosure" would block a correctly-disclosed PR, which is the worse error.
DISCLOSURE = [
    re.compile(r"\b(?:automated|AI|LLM|machine[- ]generated)\s+agent\b", re.IGNORECASE),
    re.compile(r"\bagent\b.{0,80}?\b"
               r"(?:prepared|generated|authored|wrote|assisted|produced)\b",
               re.IGNORECASE | re.DOTALL),
    re.compile(r"\b(?:prepared|generated|authored|written|produced|created)\b.{0,80}?"
               r"\b(?:by|with)\b.{0,80}?\b(?:agent|AI|LLM|automation|assistant|bot)\b",
               re.IGNORECASE | re.DOTALL),
    re.compile(r"\bAI[- ]?(?:generated|assisted|authored)\b", re.IGNORECASE),
    re.compile(r"\bco-authored-by:.*\b(?:bot|agent|ai)\b", re.IGNORECASE),
]

# Words that invert a claim. A sentence containing one is a disclaimer, not an
# overstatement -- "has NOT been verified on hardware" must not be flagged.
NEGATION = re.compile(
    r"\b(?:not|never|no|cannot|could\s+not|was\s+unable|without|lacks?|"
    r"unverified|untested|absent|pending|missing)\b", re.IGNORECASE)

# Claims of verification. Flagged when the evidence does not support them.
VERIFIED = [
    (re.compile(r"\b(?:tested|verified|validated|confirmed)\s+on\s+"
                r"(?:the\s+|a\s+|real\s+|target\s+|AMD\s+|Radeon\s+)*"
                r"(?:hardware|GPU|MI\d|gfx\d)", re.IGNORECASE),
     "claims hardware verification"),
    (re.compile(r"\b(?:fully|thoroughly|extensively)\s+tested\b", re.IGNORECASE),
     "claims thorough testing"),
    (re.compile(r"\bno\s+regressions?\b", re.IGNORECASE),
     "claims no regressions"),
    (re.compile(r"\bconfirms?\s+(?:the\s+)?fix\b", re.IGNORECASE),
     "claims the fix is confirmed"),
    (re.compile(r"\bthis\s+(?:fixes|resolves)\b(?!.{0,40}\bshould\b)", re.IGNORECASE),
     "asserts the issue is fixed"),
]


def sentence_of(body: str, index: int) -> str:
    """The sentence containing a match, used to test for negation."""
    start = max(body.rfind(".", 0, index), body.rfind("\n", 0, index)) + 1
    end_candidates = [p for p in (body.find(".", index), body.find("\n", index))
                      if p != -1]
    end = min(end_candidates) if end_candidates else len(body)
    return body[start:end]

# Phrases that read as machine-written. Style only, never blocking.
AI_TELLS = [
    (re.compile(r"\bIt(?:'s| is) (?:important|worth) (?:to note|noting)\b", re.IGNORECASE),
     "throat-clearing"),
    (re.compile(r"\b(?:Additionally|Furthermore|Moreover),", re.IGNORECASE),
     "connective padding"),
    (re.compile(r"\bcomprehensive\b", re.IGNORECASE), "vague intensifier"),
    (re.compile(r"\bseamlessly\b", re.IGNORECASE), "marketing tone"),
    (re.compile(r"\brobust(?:ly)?\b", re.IGNORECASE), "vague intensifier"),
    (re.compile(r"\bleverag(?:e|es|ing)\b", re.IGNORECASE), "jargon for 'use'"),
    (re.compile(r"\bdelve\s+into\b", re.IGNORECASE), "characteristic phrasing"),
    (re.compile(r"\bIn conclusion\b", re.IGNORECASE), "essay structure"),
]


def normalise(value) -> str:
    """Map a fix_confirmed value onto true / false / null."""
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str) and value.lower() in {"true", "false", "null", "none", ""}:
        return {"none": "null", "": "null"}.get(value.lower(), value.lower())
    return "null"


def check(body: str, fix_confirmed: str) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    style: list[str] = []

    if not any(p.search(body) for p in DISCLOSURE):
        errors.append(
            "No AI disclosure found. The PR body must state that it was prepared "
            "with agent assistance. Style editing may remove AI tells; it may not "
            "remove the disclosure."
        )

    if fix_confirmed != "true":
        for pattern, label in VERIFIED:
            for match in pattern.finditer(body):
                # A negated sentence is a disclaimer, not an overstatement.
                if NEGATION.search(sentence_of(body, match.start())):
                    continue
                quoted = " ".join(match.group(0).split())
                errors.append(
                    f"{label} (\"{quoted}\") but fix_confirmed is "
                    f"{fix_confirmed}. Reword to match the evidence."
                )
                break

    if fix_confirmed == "null":
        honest = re.search(
            r"\b(?:not\s+(?:been\s+)?(?:verified|validated|tested)|"
            r"unverified|without\s+(?:GPU|hardware)|no\s+(?:GPU|hardware)\s+"
            r"(?:evidence|validation|access))\b", body, re.IGNORECASE)
        if not honest:
            warnings.append(
                "fix_confirmed is null but the body never says the change is "
                "unverified on hardware. A reviewer will assume it was tested."
            )

    for pattern, label in AI_TELLS:
        match = pattern.search(body)
        if match:
            style.append(f"{label}: \"{match.group(0).strip()}\"")

    if len(body.strip()) < 200:
        warnings.append("PR body is very short; reviewers need context to act.")

    return errors, warnings, style


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a PR body before publishing")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--solution-report", type=Path)
    source.add_argument("--body", type=Path)
    parser.add_argument("--fix-confirmed", default=None,
                        help="true|false|null; read from the report when omitted")
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args()

    if args.solution_report:
        report = json.loads(args.solution_report.read_text(encoding="utf-8"))
        body = (report.get("pr_draft") or {}).get("body_markdown", "")
        fix_confirmed = args.fix_confirmed
        if fix_confirmed is None:
            # The completeness verdict is downstream of validation, so it is a
            # reliable stand-in when the raw value is not in this artifact.
            verdict = (report.get("completeness") or {}).get("verdict")
            fix_confirmed = {"complete": "true", "incomplete": "false"}.get(
                verdict, "null")
    else:
        body = args.body.read_text(encoding="utf-8")
        fix_confirmed = args.fix_confirmed or "null"

    fix_confirmed = normalise(fix_confirmed)
    errors, warnings, style = check(body, fix_confirmed)

    if args.as_json:
        print(json.dumps({
            "fix_confirmed": fix_confirmed,
            "errors": errors, "warnings": warnings, "style": style,
        }, indent=2))
        return 1 if errors else 0

    print()
    print(f"  PR body check  (fix_confirmed={fix_confirmed}, {len(body)} chars)")
    print("  " + "-" * 66)

    if errors:
        print(f"  {len(errors)} BLOCKING issue(s):")
        for item in errors:
            print(f"    [ERROR] {item}")
        print()
    if warnings:
        print(f"  {len(warnings)} warning(s):")
        for item in warnings:
            print(f"    [WARN]  {item}")
        print()
    if style:
        print(f"  {len(style)} style tell(s) -- non-blocking, worth editing:")
        for item in style:
            print(f"    [style] {item}")
        print()
    if not errors and not warnings and not style:
        print("  Disclosure present, claims match the evidence, no style tells.")
        print()

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
