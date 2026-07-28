# Runtime Configuration — gh-screen

Read this after Round 1 answers and before executing any phase.

---

## Required Variables

Resolve all of these before loading a phase doc. Phase docs use `{{VAR}}`.

| Variable | Default | Source |
|----------|---------|--------|
| `MODE` | `review` | Intake Q1 |
| `REPOS` | store default | Intake Q2 |
| `REPO_FLAGS` | `""` | derived from `REPOS`: `--repo owner/name`, repeated |
| `WORK_DIR` | `./gh_screen_<timestamp>` | scratch dir for phases 0-2 |
| `RUN_DIR` | `./gh_fix_<task>_<timestamp>` | created in Phase 3 |
| `SKILL_DIR` | `${HOME}/.claude/skills/gh-screen` | fixed installed path |
| `SCRIPTS_DIR` | `{{SKILL_DIR}}/scripts` | derived |
| `GH_PROJECT_ROOT` | auto-detected | `gh_env.py --print root` |
| `GH_BIN` | auto-detected | `gh_env.py --print bin` |
| `GH_PY` | auto-detected | `gh_env.py --print python` |
| `DB_PATH` | `{{GH_PROJECT_ROOT}}/data/phase0.db` | derived |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |
| `TASK_ID` | (set in Phase 3) | selection |
| `MONTHS` | `6` | fixed lookback window |
| `MAX_CANDIDATES` | `20` | how many to show the user |
| `DIFFICULTY` | `easy` | Phase 3 filter; widen on request |
| `LOCAL_ONLY_FLAG` | `""` | `--local-only` when Intake Q3 asked for it |
| `RECORD_ID` | (set in Phase 3) | the row the user picked |
| `DEMO_MODE` | `1` | Intake Q4 |

`RUN_DIR` is a chicken-and-egg case: the name embeds the task id, which is not
known until Phase 3. Use a temporary directory named `gh_screen_<timestamp>`
for phases 0-2, then create the real run directory in Phase 3 once the task id
exists.

---

## Bootstrap

Run once, before any phase:

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-screen"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

# Resolve the engine. Any failure here is fatal -- nothing downstream works.
python3 "$SCRIPTS_DIR/gh_env.py" --check || {
    echo "Preflight failed. Fix the items marked FAIL above."
    exit 1
}

GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"
DB_PATH="${GH_PROJECT_ROOT}/data/phase0.db"

# Scratch dir for phases 0-2; the real run dir is created in Phase 3.
WORK_DIR="$(pwd)/gh_screen_$(date +%Y%m%d_%H%M%S)"
LOGS_DIR="${WORK_DIR}/logs"
mkdir -p "$LOGS_DIR"

echo "Project root : $GH_PROJECT_ROOT"
echo "Engine       : $GH_BIN"
echo "Store        : $DB_PATH"
echo "Work dir     : $WORK_DIR"
echo "Logs         : $LOGS_DIR"
```

---

## Phase Map

| Mode | Phases executed |
|------|----------------|
| `review` | 0 -> 2 (store rebuild only) -> 3 |
| `full` | 0 -> 1 -> 2 -> 3 |
| `select-only` | 0 -> 3 |

For `select-only`, verify the store exists first:

```bash
[ -f "$DB_PATH" ] || { echo "No store at $DB_PATH. Use mode=review instead."; exit 1; }
```

---

## Working Directory

Every engine command takes `--output "$GH_PROJECT_ROOT"`. The engine writes
relative to that root, so running it from anywhere else silently scatters
artifacts into the current directory.

```bash
"$GH_BIN" <command> --output "$GH_PROJECT_ROOT"
```

---

## Demo Mode

When `DEMO_MODE=1` (default), after each numbered step in a phase:

1. Print a one-line summary of what the step produced.
2. Ask: `Phase N — Step M done. <summary>. Continue?` with options `Continue` / `Abort`.
3. On `Abort`, print completed steps and exit cleanly.

When `DEMO_MODE=0`, run every step without interruption. The pause never
applies inside a single bash block; the block runs as a unit.

---

## Execution Rules

1. Execute phases in the order the mode's phase map gives. Never skip forward.
2. Each phase is **one** bash call wrapped in `{ ... } 2>&1 | tee -a "$PHASE_LOG"`.
   Splitting it breaks the log.
   - Phase 0: timeout 180s
   - Phase 1: timeout 2400s (multi-repo scan with pagination)
   - Phase 2: timeout 900s
   - Phase 3: timeout 300s
3. A fresh scan needs a token. If `gh_env.py` reported `github-token WARN`, stop
   before Phase 1 and ask the user rather than starting a scan that will 401.
4. Never write into `{{GH_PROJECT_ROOT}}` by hand. Only the engine writes there.
5. If a repo reports `truncated`, surface it in the Phase 1 summary.
6. On any failure: `run_state.py phase-fail`, print the log path, stop.

---

## Bundled Scripts

```
scripts/list_candidates.py   -- ranked candidate table from the SQLite store
scripts/select_candidate.py  -- record the selection, write intake.v1
scripts/gh_env.py            -- engine discovery + preflight        (shared)
scripts/run_state.py         -- run dir, progress, contract state   (shared)
scripts/validate_handoff.py  -- schema validation                   (shared)
scripts/summarize.py         -- artifact digests                    (shared)
```

If a script is missing:

```
ERROR: Required script missing: {{SCRIPTS_DIR}}/<name>.py
The skill installation is incomplete. Re-run install.sh.
```
