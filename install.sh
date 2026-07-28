#!/usr/bin/env bash
set -euo pipefail

# Install the six github-agent skills for Claude Code, OpenCode, and Cursor.
#
# Each skill is self-contained after install: the shared scripts under
# shared/scripts/ are copied into every skill's scripts/ directory, so an
# installed skill never reaches back into this repo.

SKILL_NAMES=(gh-screen gh-locate gh-fix-plan gh-implement gh-validate gh-publish)
MODE="copy"
ONLY=""
CURSOR_PROJECT=""

usage() {
  cat <<'EOF'
Install the github-agent skill suite.

Usage:
  ./install.sh                          Install all six globally
  ./install.sh --only gh-locate         Install one skill
  ./install.sh --project /path/to/proj  Install into a project
  ./install.sh --link                   Symlink instead of copy (development)
  ./install.sh --uninstall              Remove all six

Options:
  --project PATH   Install under PATH/.claude and PATH/.cursor
  --only NAME      Install a single skill; repeatable
  --link           Symlink the skill dir so repo edits take effect immediately
  --copy           Copy files (default)
  --uninstall      Remove installed skills and generated rules
  -h, --help       Show this help
EOF
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARED_SCRIPTS="$REPO_ROOT/shared/scripts"
SHARED_TESTS="$REPO_ROOT/shared/tests"
UNINSTALL=0
declare -a SELECTED=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      [[ $# -ge 2 ]] || { echo "Missing value for --project" >&2; exit 1; }
      CURSOR_PROJECT="$2"; shift 2 ;;
    --only)
      [[ $# -ge 2 ]] || { echo "Missing value for --only" >&2; exit 1; }
      SELECTED+=("$2"); shift 2 ;;
    --link)      MODE="link"; shift ;;
    --copy)      MODE="copy"; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help)   usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
  esac
done

if [[ ${#SELECTED[@]} -gt 0 ]]; then
  for name in "${SELECTED[@]}"; do
    found=0
    for known in "${SKILL_NAMES[@]}"; do
      [[ "$name" == "$known" ]] && found=1 && break
    done
    [[ $found -eq 1 ]] || {
      echo "Unknown skill: $name" >&2
      echo "Known: ${SKILL_NAMES[*]}" >&2
      exit 1
    }
  done
  SKILL_NAMES=("${SELECTED[@]}")
fi

CLAUDE_BASE="${CURSOR_PROJECT:-$HOME}"
CURSOR_BASE="${CURSOR_PROJECT:-$HOME}"

# --- uninstall -------------------------------------------------------------

if [[ $UNINSTALL -eq 1 ]]; then
  echo "Removing skills..."
  for SKILL_NAME in "${SKILL_NAMES[@]}"; do
    rm -rf "${CLAUDE_BASE}/.claude/skills/${SKILL_NAME}"
    rm -f  "${CURSOR_BASE}/.cursor/skills/${SKILL_NAME}"
    rm -f  "${CURSOR_BASE}/.cursor/rules/${SKILL_NAME}.mdc"
    echo "  removed $SKILL_NAME"
  done
  echo "Done."
  exit 0
fi

# --- validation ------------------------------------------------------------

require_dir() {
  [[ -d "$1" ]] || { echo "Required directory not found: $1" >&2; exit 1; }
}
require_file() {
  [[ -f "$1" ]] || { echo "Required file not found: $1" >&2; exit 1; }
}

require_dir "$SHARED_SCRIPTS"
for script in gh_env.py run_state.py validate_handoff.py summarize.py; do
  require_file "$SHARED_SCRIPTS/$script"
done

# --- description used for the generated Cursor rule ------------------------

skill_description() {
  case "$1" in
    gh-screen)
      echo "Phase 0 of the GitHub issue-fix pipeline. Use when the user asks to find, scan, screen, or triage GitHub issues for AMD/ROCm work, or to pick an issue worth fixing." ;;
    gh-locate)
      echo "Module 1 of the GitHub issue-fix pipeline. Use when the user asks to locate the code behind an issue, clone and rank candidate files, or reproduce a reported failure." ;;
    gh-fix-plan)
      echo "Module 2 of the GitHub issue-fix pipeline. Use when the user asks how to fix a located issue, wants a fix strategy, root-cause analysis, or ranked implementation proposals." ;;
    gh-implement)
      echo "Module 3 of the GitHub issue-fix pipeline. Use when the user asks to implement, apply, or land a fix plan, generate a patch, or run the affected tests for a change." ;;
    gh-validate)
      echo "Module 4a of the GitHub issue-fix pipeline. Use when the user asks to validate or verify a fix, run GPU numerical checks, or compare baseline against fixed behavior." ;;
    gh-publish)
      echo "Module 4b of the GitHub issue-fix pipeline. Use when the user asks to publish a fix, write a PR description, or open a draft pull request for completed work." ;;
    *) echo "A skill in the github-agent issue-fix pipeline." ;;
  esac
}

# --- install ---------------------------------------------------------------

install_skill() {
  local SKILL_NAME="$1"
  local SOURCE_DIR="$REPO_ROOT/skills/$SKILL_NAME"
  local DEST_DIR="${CLAUDE_BASE}/.claude/skills/${SKILL_NAME}"

  require_dir "$SOURCE_DIR"
  require_file "$SOURCE_DIR/SKILL.md"
  require_file "$SOURCE_DIR/INTAKE.md"
  require_file "$SOURCE_DIR/RUNTIME.md"
  require_file "$SOURCE_DIR/README.md"
  require_dir  "$SOURCE_DIR/phases"

  mkdir -p "$(dirname "$DEST_DIR")"
  [[ -e "$DEST_DIR" || -L "$DEST_DIR" ]] && rm -rf "$DEST_DIR"

  if [[ "$MODE" == "link" ]]; then
    # Linked installs need the shared scripts inside the repo tree, since the
    # link points back here. Sync them first so both modes behave the same.
    mkdir -p "$SOURCE_DIR/scripts" "$SOURCE_DIR/tests"
    cp "$SHARED_SCRIPTS"/*.py "$SOURCE_DIR/scripts/"
    cp "$SHARED_TESTS/validate_skill.py" "$SOURCE_DIR/tests/"
    write_test_shim "$SOURCE_DIR/tests/validate.py"
    ln -s "$SOURCE_DIR" "$DEST_DIR"
    echo "  linked  -> $DEST_DIR"
  else
    mkdir -p "$DEST_DIR"
    cp -R "$SOURCE_DIR"/. "$DEST_DIR"/
    mkdir -p "$DEST_DIR/scripts" "$DEST_DIR/tests"
    cp "$SHARED_SCRIPTS"/*.py "$DEST_DIR/scripts/"
    cp "$SHARED_TESTS/validate_skill.py" "$DEST_DIR/tests/"
    write_test_shim "$DEST_DIR/tests/validate.py"
    echo "  copied  -> $DEST_DIR"
  fi

  local script_count
  script_count="$(find "$DEST_DIR/scripts" -maxdepth 1 -name '*.py' | wc -l | tr -d ' ')"
  echo "          scripts: $script_count"

  # Cursor native skill: symlink to the installed copy.
  local CURSOR_SKILL_DIR="${CURSOR_BASE}/.cursor/skills/${SKILL_NAME}"
  mkdir -p "$(dirname "$CURSOR_SKILL_DIR")"
  ln -sfn "$DEST_DIR" "$CURSOR_SKILL_DIR"

  # Cursor rule: SKILL.md body with relative links rewritten to absolute.
  local CURSOR_RULE_DEST="${CURSOR_BASE}/.cursor/rules/${SKILL_NAME}.mdc"
  local SKILL_BODY SKILL_BODY_ABS DESC
  SKILL_BODY="$(awk '/^---/{if(++c==2){found=1;next}} found' "${DEST_DIR}/SKILL.md")"
  SKILL_BODY_ABS="$(printf '%s\n' "$SKILL_BODY" \
    | sed "s|](INTAKE.md)|](${DEST_DIR}/INTAKE.md)|g" \
    | sed "s|](RUNTIME.md)|](${DEST_DIR}/RUNTIME.md)|g" \
    | sed "s|](README.md)|](${DEST_DIR}/README.md)|g" \
    | sed "s|](phases/|](${DEST_DIR}/phases/|g" \
    | sed "s|](scripts/|](${DEST_DIR}/scripts/|g" \
    | sed "s|](references/|](${DEST_DIR}/references/|g")"
  DESC="$(skill_description "$SKILL_NAME")"

  mkdir -p "$(dirname "$CURSOR_RULE_DEST")"
  printf '%s\n' "---
description: >-
  ${DESC}
alwaysApply: false
---
${SKILL_BODY_ABS}" > "$CURSOR_RULE_DEST"
  echo "          rule:    $CURSOR_RULE_DEST"
}

# Each installed skill gets a tests/validate.py that runs the shared validator
# against itself, so a skill can be checked without this repo present.
write_test_shim() {
  cat > "$1" <<'SHIM'
#!/usr/bin/env python3
"""Validate this skill's structure. Delegates to the shared validator."""
import runpy
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
shared = here / "validate_skill.py"
if not shared.is_file():
    print(f"ERROR: shared validator missing at {shared}", file=sys.stderr)
    print("       Re-run install.sh to restore it.", file=sys.stderr)
    sys.exit(1)

if not any(a.startswith("--skill-dir") for a in sys.argv[1:]) and "--all" not in sys.argv:
    sys.argv += ["--skill-dir", str(here.parent)]
sys.argv[0] = str(shared)
runpy.run_path(str(shared), run_name="__main__")
SHIM
  chmod +x "$1"
}

echo "Installing github-agent skills (${MODE})..."
echo "  target: ${CLAUDE_BASE}/.claude/skills/"
for SKILL_NAME in "${SKILL_NAMES[@]}"; do
  echo ""
  echo "=== $SKILL_NAME ==="
  install_skill "$SKILL_NAME"
done

echo ""
echo "============================================"
echo "  Installation complete"
echo "============================================"
echo "Installed: ${SKILL_NAMES[*]}"
echo "Compatible with: Claude Code, OpenCode, Cursor"
echo ""

# The suite is useless without the engine, so check for it now rather than
# letting the first skill invocation be the thing that discovers it is missing.
echo "Checking that the engine is reachable..."
if python3 "$SHARED_SCRIPTS/gh_env.py" --check; then
  echo ""
  echo "Ready. Start with:"
  echo "  Use gh-screen to find ROCm issues worth fixing."
else
  echo ""
  echo "The skills are installed, but the github-agent engine was not found."
  echo "Set GH_PROJECT_ROOT, or install the engine:"
  echo "  cd github-agent-project && python3 -m venv .venv && \\"
  echo "      .venv/bin/pip install -e '.[dev]'"
  exit 1
fi
