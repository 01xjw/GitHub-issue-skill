# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 180s

## Objective

1. Resolve the engine, the store, and the token situation.
2. Fail now, with a fix, rather than half way through a scan.
3. Open the work directory and start the log.

## Execution

Run as a single bash call.

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-screen"
SCRIPTS_DIR="${SKILL_DIR}/scripts"
WORK_DIR="$(pwd)/gh_screen_$(date +%Y%m%d_%H%M%S)"
LOGS_DIR="${WORK_DIR}/logs"
mkdir -p "$LOGS_DIR"
PHASE_LOG="${LOGS_DIR}/phase_0_preflight.log"

{
set -uo pipefail

echo "[$(date +%T)] === Phase 0/3: preflight — STARTING ==="

# ── Step 1: Engine discovery ───────────────────────────────────────────────
echo "[$(date +%T)] [Step 1] Resolving the github-agent engine..."
python3 "$SCRIPTS_DIR/gh_env.py" --check
PREFLIGHT_RC=$?
if [ "$PREFLIGHT_RC" -ne 0 ]; then
    echo "[$(date +%T)] === Phase 0/3: preflight — FAILED: engine not drivable ==="
    exit 1
fi

GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"
DB_PATH="${GH_PROJECT_ROOT}/data/phase0.db"

# ── Step 2: Store status ───────────────────────────────────────────────────
echo "[$(date +%T)] [Step 2] Checking the Phase 0 store..."
if [ -f "$DB_PATH" ]; then
    DB_SIZE="$(du -h "$DB_PATH" | cut -f1)"
    RECORD_COUNT="$("$GH_PY" -c "
import sqlite3, sys
try:
    c = sqlite3.connect('$DB_PATH')
    print(c.execute('SELECT COUNT(*) FROM screening_records').fetchone()[0])
except Exception as e:
    print('unknown', file=sys.stderr); print(0)
" 2>/dev/null | tail -1)"
    echo "  Store: $DB_PATH ($DB_SIZE, $RECORD_COUNT screening records)"
else
    echo "  Store: absent. Phase 2 will build it from bundled data."
    RECORD_COUNT=0
fi

# ── Step 3: Token, only if a fresh scan was requested ──────────────────────
echo "[$(date +%T)] [Step 3] Token check for MODE={{MODE}}..."
if [ "{{MODE}}" = "full" ]; then
    if [ -z "${GITHUB_TOKEN:-}${GH_TOKEN:-}${GITHUB_FINE_GRAINED_TOKEN:-}" ] \
       && ! gh auth token --hostname github.com >/dev/null 2>&1; then
        echo "  No token. A fresh scan will fail on authentication."
        echo "  Either export GITHUB_TOKEN, or re-run with MODE=review."
        echo "[$(date +%T)] === Phase 0/3: preflight — FAILED: fresh scan needs a token ==="
        exit 1
    fi
    echo "  Token present."
    echo "  NOTE: the ROCm org rejects classic PATs. Use a fine-grained token."
else
    echo "  Not needed for MODE={{MODE}}."
fi

# ── Step 4: Freeze the resolved values ─────────────────────────────────────
echo "[$(date +%T)] [Step 4] Writing preflight.json..."
"$GH_PY" -c "
import json
json.dump({
    'project_root': '$GH_PROJECT_ROOT',
    'engine': '$GH_BIN',
    'python': '$GH_PY',
    'db_path': '$DB_PATH',
    'screening_records': $RECORD_COUNT,
    'mode': '{{MODE}}',
}, open('$WORK_DIR/preflight.json', 'w'), indent=2)
"

echo "[$(date +%T)] === Phase 0/3: preflight — DONE (engine ok, $RECORD_COUNT records) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report: project root, engine path, store size, record count, token state.

Carry `GH_PROJECT_ROOT`, `GH_BIN`, `GH_PY`, `DB_PATH`, `WORK_DIR`, `LOGS_DIR`
into every later phase.

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `project-root FAIL` | `github-agent-project` not beside the CWD | `export GH_PROJECT_ROOT=/path/to/github-agent-project` |
| `github-agent FAIL` | engine not installed | `cd github-agent-project && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'` |
| `schemas FAIL` | wrong directory resolved | check `GH_PROJECT_ROOT` points at the repo root, not `src/` |
| fresh scan, no token | nothing exported, `gh` not logged in | export a fine-grained PAT, or switch to `MODE=review` |
