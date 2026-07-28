# Runtime Configuration — gh-implement

Read this after Round 1 answers and before executing any phase.

---

## Required Variables

| Variable | Default | Source |
|----------|---------|--------|
| `TASK_ID` | (required) | Intake Q1 |
| `RUN_DIR` | discovered | Intake Q1, or newest `gh_fix_<task>_*` in CWD |
| `RUN_DIR_FLAG` | `""` | `--run-dir <path>` when the user named one |
| `MODE` | `plan` | Intake Q2 |
| `BACKEND` | `docker` | Intake Q3 |
| `TEST_SCOPE` | `affected` | Intake Q4: `affected`, `named`, `none` |
| `TEST_FLAG` | `""` | extra test selection args when `TEST_SCOPE=named` |
| `CHECKOUT` | from `location-plan.v1` | `source_ref.checkout` |
| `SNAPSHOT_REF` | (set in Phase 0) | git rev captured before the first edit |
| `TIMEOUT` | `1800` | build plus test wall clock, seconds |
| `SKILL_DIR` | `${HOME}/.claude/skills/gh-implement` | fixed installed path |
| `SCRIPTS_DIR` | `{{SKILL_DIR}}/scripts` | derived |
| `GH_PROJECT_ROOT` | auto-detected | `gh_env.py --print root` |
| `GH_BIN` | auto-detected | `gh_env.py --print bin` |
| `GH_PY` | auto-detected | `gh_env.py --print python` |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |
| `DEMO_MODE` | `1` | Intake Q5 |

---

## Bootstrap

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-implement"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check --llm || {
    echo "Preflight failed. Fix the FAIL items above."
    exit 1
}

GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
PROGRESS_FILE="${RUN_DIR}/progress.json"
mkdir -p "$LOGS_DIR"
export RUN_DIR LOGS_DIR

echo "Task    : {{TASK_ID}}"
echo "Run dir : $RUN_DIR"
```

---

## Phase Map

| Mode | Phases executed |
|------|----------------|
| `plan` | 0 -> 1 (dry) |
| `apply` | 0 -> 1 (armed) -> 2 |
| `test-only` | 0 -> 2 |

---

## Working Directory

Every engine command takes `--output "$GH_PROJECT_ROOT"`. Source edits land in
the checkout named by `location-plan.v1`, which is a different directory —
usually `data/checkouts/<owner>__<repo>/` under the project root.

---

## Snapshot and Rollback

The engine takes a git snapshot before editing and can roll back to it. Verify
the snapshot exists before arming, and know how to use it:

```bash
# Before editing: confirm the tree is clean and record the ref.
git -C "$CHECKOUT" status --porcelain
SNAPSHOT_REF="$(git -C "$CHECKOUT" rev-parse HEAD)"

# To undo everything this skill did:
git -C "$CHECKOUT" reset --hard "$SNAPSHOT_REF"
git -C "$CHECKOUT" clean -fd
```

A dirty tree before arming is a hard stop. Mixing the user's uncommitted work
into a generated patch makes both unreviewable.

---

## Test Scope

| `TEST_SCOPE` | Behaviour |
|---|---|
| `affected` | tests mapped from the changed files (default) |
| `named` | only the tests the user listed, via `TEST_FLAG` |
| `none` | apply and build, run nothing — for inspection only |

`affected` derives from the location plan's `test_targets`. If those are empty
the selection will be empty too, which is not the same as passing. Say so.

---

## Test Integrity Check

After the patch is applied, always run:

```bash
python3 "$SCRIPTS_DIR/check_test_integrity.py" --repo "$CHECKOUT"
```

It flags removed assertions, added skips, and widened tolerances in test files.
These are heuristics — present them for review, do not auto-reject.

---

## Demo Mode

When `DEMO_MODE=1`, pause after each numbered step with a one-line summary and
`Continue` / `Abort`. When `0`, run straight through.

---

## Execution Rules

1. Phases run in order.
2. One bash call per phase, wrapped in `{ ... } 2>&1 | tee -a "$PHASE_LOG"`.
   - Phase 0: timeout 300s
   - Phase 1: timeout 900s (patch generation is LLM-backed)
   - Phase 2: timeout 3600s (a native build can exceed 30 min)
3. **Never arm without showing the dry-run edit plan.** The user sees the files
   and the intent before anything is written.
4. Never edit outside the chosen candidate's `modification_points` without
   recording why.
5. Never weaken a test to make it pass.
6. On build failure, emit `feedback.to_module = plan` and stop. Do not
   improvise a fix the architect did not design.
7. Record `change-set.v1` through `run_state.py record` whether it succeeded or
   failed. A failed change set is the input to replanning.

---

## Bundled Scripts

```
scripts/check_test_integrity.py -- flag weakened assertions in the diff
scripts/gh_env.py               -- engine discovery + preflight        (shared)
scripts/run_state.py            -- run dir, progress, contract state   (shared)
scripts/validate_handoff.py     -- schema validation                   (shared)
scripts/summarize.py            -- artifact digests                    (shared)
```

If a script is missing:

```
ERROR: Required script missing: {{SCRIPTS_DIR}}/<name>.py
The skill installation is incomplete. Re-run install.sh.
```
