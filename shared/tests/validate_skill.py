#!/usr/bin/env python3
"""Structural validator shared by every skill in this suite.

Checks that a skill directory is internally consistent and installable:

  1. Required files exist and are non-trivial
  2. SKILL.md frontmatter declares name and description, and the name matches
     the directory
  3. SKILL.md links to INTAKE.md, RUNTIME.md, and every phase doc it lists
  4. Every phase doc referenced by SKILL.md exists, and every phase doc on disk
     is referenced
  5. Phase docs have an Objective and delegate status/logging to radeon-issue
  6. Every {{VAR}} used anywhere is declared in RUNTIME.md
  7. Relative markdown links resolve
  8. Python scripts parse
  9. The skill documents standalone structured outputs

Usage:
    python3 validate_skill.py --skill-dir skills/gh-locate
    python3 validate_skill.py --all           # every skill in the repo
    python3 validate_skill.py --all --verbose
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

REQUIRED_FILES = ("SKILL.md", "INTAKE.md", "RUNTIME.md", "README.md")
MIN_BYTES = 200

# Variables the runtime layer supplies to every skill; a skill need not
# redeclare them, but it may.
UNIVERSAL_VARS = {
    "SKILL_DIR", "SCRIPTS_DIR",
    "RUN_DIR", "LOGS_DIR", "PROGRESS_FILE", "TASK_ID", "DEMO_MODE",
}

VAR_RE = re.compile(r"\{\{([A-Z_][A-Z0-9_]*)\}\}")
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#:]+\.(?:md|py))\)")
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


class Check:
    def __init__(self, category: str, name: str, passed: bool, detail: str = "") -> None:
        self.category = category
        self.name = name
        self.passed = passed
        self.detail = detail


def check_files(skill: Path) -> list[Check]:
    checks = []
    for rel in REQUIRED_FILES:
        path = skill / rel
        ok = path.is_file() and path.stat().st_size > MIN_BYTES
        detail = f"{path.stat().st_size} bytes" if path.is_file() else "MISSING"
        checks.append(Check("files", rel, ok, detail))
    phases = sorted((skill / "phases").glob("*.md")) if (skill / "phases").is_dir() else []
    checks.append(Check("files", "phases/ has docs", bool(phases), f"{len(phases)} found"))
    return checks


def parse_frontmatter(text: str) -> dict:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    data = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, _, value = line.partition(":")
            data[key.strip()] = value.strip().strip('"\'')
    return data


def check_skill_md(skill: Path) -> list[Check]:
    path = skill / "SKILL.md"
    if not path.is_file():
        return [Check("SKILL.md", "exists", False, "MISSING")]
    text = path.read_text(encoding="utf-8")
    front = parse_frontmatter(text)

    checks = [
        Check("SKILL.md", "has frontmatter", bool(front)),
        Check("SKILL.md", "declares name", bool(front.get("name"))),
        Check("SKILL.md", "name matches directory",
              front.get("name") == skill.name,
              f"{front.get('name')!r} vs {skill.name!r}"),
        Check("SKILL.md", "declares description",
              len(front.get("description", "")) > 40),
        Check("SKILL.md", "links INTAKE.md", "INTAKE.md" in text),
        Check("SKILL.md", "links RUNTIME.md", "RUNTIME.md" in text),
        Check("SKILL.md", "has hard constraints",
              re.search(r"hard constraint", text, re.IGNORECASE) is not None),
        Check("SKILL.md", "has status contract",
              re.search(r"status contract", text, re.IGNORECASE) is not None),
        Check("SKILL.md", "has first-turn rule",
              re.search(r"first.turn", text, re.IGNORECASE) is not None),
        Check("SKILL.md", "names the next skill",
              re.search(r"next skill|terminal", text, re.IGNORECASE) is not None),
    ]

    # Phase docs listed vs on disk.
    listed = {Path(m).name for m in LINK_RE.findall(text) if "phases/" in m}
    on_disk = {p.name for p in (skill / "phases").glob("*.md")} if (skill / "phases").is_dir() else set()
    checks.append(Check("SKILL.md", "lists every phase doc",
                        on_disk <= listed,
                        f"unlisted: {sorted(on_disk - listed)}" if on_disk - listed else ""))
    checks.append(Check("SKILL.md", "every listed phase exists",
                        listed <= on_disk,
                        f"missing: {sorted(listed - on_disk)}" if listed - on_disk else ""))
    return checks


def check_intake(skill: Path) -> list[Check]:
    path = skill / "INTAKE.md"
    if not path.is_file():
        return [Check("INTAKE.md", "exists", False, "MISSING")]
    text = path.read_text(encoding="utf-8")
    return [
        Check("INTAKE.md", "has Round 1", "Round 1" in text),
        Check("INTAKE.md", "has rendering rule",
              re.search(r"rendering rule", text, re.IGNORECASE) is not None),
        Check("INTAKE.md", "has status messages", "Status 1/" in text),
        Check("INTAKE.md", "has confirmation",
              re.search(r"confirm", text, re.IGNORECASE) is not None),
        Check("INTAKE.md", "has a plan summary block", "Plan summary:" in text),
    ]


def check_runtime(skill: Path) -> list[Check]:
    path = skill / "RUNTIME.md"
    if not path.is_file():
        return [Check("RUNTIME.md", "exists", False, "MISSING")]
    text = path.read_text(encoding="utf-8")
    return [
        Check("RUNTIME.md", "has variable table", "| Variable |" in text),
        Check("RUNTIME.md", "has bootstrap",
              re.search(r"bootstrap", text, re.IGNORECASE) is not None),
        Check("RUNTIME.md", "has phase map",
              re.search(r"phase map", text, re.IGNORECASE) is not None),
        Check("RUNTIME.md", "has execution rules",
              re.search(r"execution rules", text, re.IGNORECASE) is not None),
        Check("RUNTIME.md", "declares timeouts",
              re.search(r"timeout \d+", text, re.IGNORECASE) is not None),
        Check("RUNTIME.md", "lists bundled scripts",
              "radeon_issue.py" in text and "run_state.py" in text),
    ]


def check_phases(skill: Path) -> list[Check]:
    checks = []
    phases_dir = skill / "phases"
    if not phases_dir.is_dir():
        return [Check("phases", "directory exists", False, "MISSING")]
    for path in sorted(phases_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        name = path.name
        checks.append(Check("phases", f"{name}: has Objective",
                            re.search(r"^##\s+Objective", text, re.MULTILINE) is not None))
        checks.append(Check("phases", f"{name}: declares timeout",
                            re.search(r"timeout", text, re.IGNORECASE) is not None))
        checks.append(Check(
            "phases",
            f"{name}: delegates logging",
            "radeon-issue" in text
            and re.search(r"log|日志", text, re.IGNORECASE) is not None,
        ))
        checks.append(Check("phases", f"{name}: has Completion",
                            re.search(r"^##\s+Completion", text, re.MULTILINE) is not None))
    return checks


def check_variables(skill: Path) -> list[Check]:
    runtime = (skill / "RUNTIME.md")
    if not runtime.is_file():
        return [Check("variables", "RUNTIME.md readable", False, "MISSING")]
    declared = set(VAR_RE.findall(runtime.read_text(encoding="utf-8")))
    # Table rows use bare names, not {{...}}. Pick those up too.
    for line in runtime.read_text(encoding="utf-8").splitlines():
        cells = [c.strip().strip("`") for c in line.split("|")]
        if len(cells) > 2 and re.fullmatch(r"[A-Z_][A-Z0-9_]*", cells[1] or ""):
            declared.add(cells[1])
    declared |= UNIVERSAL_VARS

    used: dict[str, set[str]] = {}
    for path in list(skill.rglob("*.md")):
        for var in VAR_RE.findall(path.read_text(encoding="utf-8")):
            used.setdefault(var, set()).add(path.name)

    undeclared = {v: f for v, f in used.items() if v not in declared}
    return [Check("variables", "all {{VARS}} declared in RUNTIME.md",
                  not undeclared,
                  "; ".join(f"{v} ({', '.join(sorted(f))})"
                            for v, f in sorted(undeclared.items())))]


def check_links(skill: Path) -> list[Check]:
    checks = []
    for path in sorted(skill.rglob("*.md")):
        for target in LINK_RE.findall(path.read_text(encoding="utf-8")):
            if target.startswith(("http", "/")):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                checks.append(Check("links", f"{path.name} -> {target}", False, "broken"))
    if not checks:
        checks.append(Check("links", "all relative links resolve", True))
    return checks


def check_scripts(skill: Path) -> list[Check]:
    checks = []
    scripts = skill / "scripts"
    if not scripts.is_dir():
        return [Check("scripts", "directory exists", True, "none bundled")]
    for path in sorted(scripts.rglob("*.py")):
        try:
            ast.parse(path.read_text(encoding="utf-8"))
            checks.append(Check("scripts", f"{path.name}: parses", True))
        except SyntaxError as error:
            checks.append(Check("scripts", f"{path.name}: parses", False, str(error)))
    return checks


def check_contracts(skill: Path) -> list[Check]:
    text = "".join(p.read_text(encoding="utf-8") for p in skill.rglob("*.md"))
    known = (
        "location-plan.v1",
        "reproduction-report.v1",
        "implementation-plan.v1",
        "change-set.v1",
        "validation-report.v1",
        "solution-report.v1",
        "result.json",
        "progress.json",
    )
    mentioned = [c for c in known if c in text]
    return [
        Check("outputs", "names structured output", bool(mentioned),
              ", ".join(mentioned)),
        Check("outputs", "documents persistence",
              "atomic" in text.casefold() or "原子" in text),
    ]


def run(skill: Path, verbose: bool = False) -> tuple[int, int]:
    checks: list[Check] = []
    checks += check_files(skill)
    checks += check_skill_md(skill)
    checks += check_intake(skill)
    checks += check_runtime(skill)
    checks += check_phases(skill)
    checks += check_variables(skill)
    checks += check_links(skill)
    checks += check_scripts(skill)
    checks += check_contracts(skill)

    passed = sum(1 for c in checks if c.passed)
    failed = len(checks) - passed

    print(f"\n  {skill.name}  ({passed}/{len(checks)})")
    grouped: dict[str, list[Check]] = {}
    for c in checks:
        grouped.setdefault(c.category, []).append(c)
    for category, items in grouped.items():
        bad = [c for c in items if not c.passed]
        status = "ok" if not bad else f"{len(bad)} FAIL"
        print(f"    [{status:>8}] {category}")
        for c in (items if verbose else bad):
            mark = "ok " if c.passed else "ERR"
            detail = f"  -- {c.detail}" if c.detail else ""
            print(f"       {mark} {c.name}{detail}")
    return passed, failed


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate skill structure")
    parser.add_argument("--skill-dir", type=Path)
    parser.add_argument("--all", action="store_true", help="every skill in the repo")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    if args.all:
        repo = Path(__file__).resolve().parents[2]
        targets = sorted(p for p in (repo / "skills").iterdir()
                         if p.is_dir() and (p / "SKILL.md").is_file())
        if not targets:
            print(f"ERROR: no skills found under {repo / 'skills'}", file=sys.stderr)
            return 1
    elif args.skill_dir:
        targets = [args.skill_dir.resolve()]
    else:
        here = Path(__file__).resolve().parent.parent
        if not (here / "SKILL.md").is_file():
            parser.error("pass --skill-dir or --all")
        targets = [here]

    total_pass = total_fail = 0
    for skill in targets:
        if not (skill / "SKILL.md").is_file():
            print(f"\n  {skill.name}: no SKILL.md, skipping")
            continue
        passed, failed = run(skill, args.verbose)
        total_pass += passed
        total_fail += failed

    print(f"\n  {'=' * 60}")
    print(f"  TOTAL: {total_pass} passed, {total_fail} failed")
    print(f"  {'=' * 60}\n")
    return 1 if total_fail else 0


if __name__ == "__main__":
    sys.exit(main())
