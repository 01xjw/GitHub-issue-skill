#!/usr/bin/env bash
set -euo pipefail

# Install the standalone Radeon skill(s) and terminal CLI.
#
# By default only the single guided entry point (radeon-issue-fix) is installed;
# the six per-phase skills are advanced entry points behind --legacy.
#
# Each skill is self-contained after install: the shared scripts under
# shared/scripts/ are copied into every skill's scripts/ directory, so an
# installed skill never reaches back into this repo.

PRIMARY_SKILLS=(radeon-issue-fix)
LEGACY_SKILLS=(gh-screen gh-locate gh-fix-plan gh-implement gh-validate gh-publish)
ALL_SKILLS=("${PRIMARY_SKILLS[@]}" "${LEGACY_SKILLS[@]}")
SKILL_NAMES=("${PRIMARY_SKILLS[@]}")
MODE="copy"
ONLY=""
CURSOR_PROJECT=""
BOOTSTRAP_FILE=""

usage() {
  cat <<'EOF'
Install the standalone Radeon issue skill suite.

Usage:
  ./install.sh                          Install skill + CLI; import local config if present
  ./install.sh --legacy                 Also install six legacy phase skills
  ./install.sh --only gh-locate         Install one skill
  ./install.sh --project /path/to/proj  Install into a project
  ./install.sh --config-file FILE       Import secure model + GitHub bootstrap
  ./install.sh --link                   Symlink instead of copy (development)
  ./install.sh --uninstall              Remove default skill and CLI

Options:
  --project PATH   Install under PATH/.claude and PATH/.cursor
  --config-file FILE  Read credentials/config once; overrides config/bootstrap.json
  --only NAME      Install a single skill; repeatable
  --legacy         Install the six legacy phase skills as well
  --link           Symlink the skill dir so repo edits take effect immediately
  --copy           Copy files (default)
  --uninstall      Remove installed skills and generated rules
  -h, --help       Show this help
EOF
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARED_SCRIPTS="$REPO_ROOT/shared/scripts"
SHARED_TESTS="$REPO_ROOT/shared/tests"
CLI_SOURCE="$REPO_ROOT/bin/radeon-issue"
DEFAULT_BOOTSTRAP_FILE="$REPO_ROOT/config/bootstrap.json"
UNINSTALL=0
CONFIG_IMPORTED=0
declare -a SELECTED=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      [[ $# -ge 2 ]] || { echo "Missing value for --project" >&2; exit 1; }
      CURSOR_PROJECT="$2"; shift 2 ;;
    --only)
      [[ $# -ge 2 ]] || { echo "Missing value for --only" >&2; exit 1; }
      SELECTED+=("$2"); shift 2 ;;
    --config-file)
      [[ $# -ge 2 ]] || { echo "Missing value for --config-file" >&2; exit 1; }
      BOOTSTRAP_FILE="$2"; shift 2 ;;
    --legacy)
      SKILL_NAMES=("${ALL_SKILLS[@]}"); shift ;;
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
    for known in "${ALL_SKILLS[@]}"; do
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
CLI_BIN_DIR="${CURSOR_PROJECT:-$HOME}/.local/bin"
CLI_LIB_DIR="${CURSOR_PROJECT:-$HOME}/.local/share/radeon-issue"

# --- uninstall -------------------------------------------------------------

if [[ $UNINSTALL -eq 1 ]]; then
  echo "Removing skills..."
  for SKILL_NAME in "${SKILL_NAMES[@]}"; do
    rm -rf "${CLAUDE_BASE}/.claude/skills/${SKILL_NAME}"
    rm -f  "${CURSOR_BASE}/.cursor/skills/${SKILL_NAME}"
    rm -f  "${CURSOR_BASE}/.cursor/rules/${SKILL_NAME}.mdc"
    echo "  removed $SKILL_NAME"
  done
  rm -f "$CLI_BIN_DIR/radeon-issue"
  rm -rf "$CLI_LIB_DIR"
  echo "  removed radeon-issue CLI"
  echo "Done."
  exit 0
fi

# A private, ignored config/bootstrap.json is the zero-argument setup path.
# --config-file remains available when the credential file lives elsewhere.
if [[ -z "$BOOTSTRAP_FILE" && -f "$DEFAULT_BOOTSTRAP_FILE" ]]; then
  BOOTSTRAP_FILE="$DEFAULT_BOOTSTRAP_FILE"
  echo "Using local bootstrap configuration: $BOOTSTRAP_FILE"
fi

# --- validation ------------------------------------------------------------

require_dir() {
  [[ -d "$1" ]] || { echo "Required directory not found: $1" >&2; exit 1; }
}
require_file() {
  [[ -f "$1" ]] || { echo "Required file not found: $1" >&2; exit 1; }
}

require_dir "$SHARED_SCRIPTS"
require_dir "$SHARED_SCRIPTS/radeon_issue"
require_file "$CLI_SOURCE"
if [[ -n "$BOOTSTRAP_FILE" ]]; then
  require_file "$BOOTSTRAP_FILE"
fi
for script in gh_env.py run_state.py validate_handoff.py summarize.py radeon_issue.py; do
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
    radeon-issue-fix)
      echo "Three-mode AMD/ROCm workflow: multi-repository semantic Reviewer with Cursor Canvas, user-selected local End-to-End solving, and phase-by-phase Interactive Issue-to-Draft-PR." ;;
    *) echo "A thin phase skill for the standalone Radeon issue workflow." ;;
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
    cp -R "$SHARED_SCRIPTS"/. "$SOURCE_DIR/scripts/"
    cp "$SHARED_TESTS/validate_skill.py" "$SOURCE_DIR/tests/"
    write_test_shim "$SOURCE_DIR/tests/validate.py"
    ln -s "$SOURCE_DIR" "$DEST_DIR"
    echo "  linked  -> $DEST_DIR"
  else
    mkdir -p "$DEST_DIR"
    cp -R "$SOURCE_DIR"/. "$DEST_DIR"/
    mkdir -p "$DEST_DIR/scripts" "$DEST_DIR/tests"
    cp -R "$SHARED_SCRIPTS"/. "$DEST_DIR/scripts/"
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
    | sed "s|](INTERACTIVE.md)|](${DEST_DIR}/INTERACTIVE.md)|g" \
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

install_cli() {
  mkdir -p "$CLI_BIN_DIR" "$(dirname "$CLI_LIB_DIR")"
  rm -rf "$CLI_LIB_DIR"
  rm -f "$CLI_BIN_DIR/radeon-issue"
  if [[ "$MODE" == "link" ]]; then
    ln -s "$SHARED_SCRIPTS" "$CLI_LIB_DIR"
    ln -s "$CLI_SOURCE" "$CLI_BIN_DIR/radeon-issue"
  else
    mkdir -p "$CLI_LIB_DIR"
    cp -R "$SHARED_SCRIPTS"/. "$CLI_LIB_DIR/"
    cp "$CLI_SOURCE" "$CLI_BIN_DIR/radeon-issue"
  fi
  chmod +x "$CLI_BIN_DIR/radeon-issue" "$CLI_LIB_DIR/radeon_issue.py"
  echo "  CLI:      $CLI_BIN_DIR/radeon-issue"
  echo "  library:  $CLI_LIB_DIR"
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

echo "Installing standalone Radeon skills (${MODE})..."
echo "  target: ${CLAUDE_BASE}/.claude/skills/"
install_cli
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

echo "Checking the standalone CLI..."
"$CLI_BIN_DIR/radeon-issue" --help >/dev/null
if [[ -n "$BOOTSTRAP_FILE" ]]; then
  echo "Importing secure bootstrap configuration..."
  "$CLI_BIN_DIR/radeon-issue" bootstrap --file "$BOOTSTRAP_FILE"
  CONFIG_IMPORTED=1
fi
echo ""
echo "Next:"
echo "  export PATH=\"$CLI_BIN_DIR:\$PATH\""
if [[ $CONFIG_IMPORTED -eq 1 ]]; then
  echo "  radeon-issue doctor         # verify imported GitHub + model access"
else
  echo "  radeon-issue setup          # guided: GitHub + both models + verification"
  echo ""
  echo "Or copy config/bootstrap.example.json to config/bootstrap.json,"
  echo "fill the two API key/model_id pairs and GitHub token, chmod 600 it,"
  echo "then re-run ./install.sh."
fi
echo ""
echo "Then choose a mode:"
echo "  radeon-issue review --preset amd-ai"
echo "  radeon-issue solve <review-run>"
echo "  radeon-issue interactive owner/repo --issue N"
echo ""
echo "Already know the pieces? Configure them individually instead:"
echo "  radeon-issue configure github"
echo "  radeon-issue configure opencode --role implement"
echo "  radeon-issue configure opencode --role validate"
echo "  radeon-issue doctor --mode reviewer"
