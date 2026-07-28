# Phase 3: Select

**Phase name**: `select`  **Phase number**: 3  **Timeout**: 300s

## Objective

1. Show a ranked candidate table with the reasons to hesitate visible.
2. Let the user choose. Never choose for them.
3. Record the selection as an audit event and emit a validated `intake.v1`.
4. Open the run directory the rest of the pipeline will share.

## Execution — Step 1: Present candidates

```bash
PHASE_LOG="${LOGS_DIR}/phase_3_select.log"

{
set -uo pipefail
echo "[$(date +%T)] === Phase 3/3: select — STARTING ==="

echo "[$(date +%T)] [Step 1] Ranking candidates..."
"$GH_PY" "$SCRIPTS_DIR/list_candidates.py" \
    --root "$GH_PROJECT_ROOT" \
    --difficulty {{DIFFICULTY}} \
    --limit {{MAX_CANDIDATES}} \
    {{LOCAL_ONLY_FLAG}}
} 2>&1 | tee -a "$PHASE_LOG"
```

`{{LOCAL_ONLY_FLAG}}` is `--local-only` when the user asked for locally
reproducible issues only, otherwise empty.

**Stop here and ask.** Present the table as plain text and ask the user to reply
with a row number. Do not proceed on your own judgement.

When you present the table, add one line per shortlisted row explaining the
hesitation, drawn from the `hw` and `NV` columns:

- `hw=no` — this machine cannot reproduce it; reproduction will need other hardware.
- `NV` — NVIDIA-only hardware named in the issue; may not be a ROCm problem at all.
- `hw=?` — hardware requirement unknown; `gh-locate` will have to determine it.

## Execution — Step 2: Record the selection

Only after the user picks. Substitute the exact `record_id` printed for that row.

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 2] Recording selection..."

SELECTION="$("$GH_PY" "$SCRIPTS_DIR/select_candidate.py" \
    --root "$GH_PROJECT_ROOT" \
    --record-id '{{RECORD_ID}}' \
    --actor 'gh-screen' \
    --reason 'selected via gh-screen skill')" || {
    echo "[$(date +%T)] === Phase 3/3: select — FAILED: selection rejected ==="
    exit 1
}
echo "$SELECTION"

TASK_ID="$(echo "$SELECTION" | "$GH_PY" -c 'import json,sys; print(json.load(sys.stdin)["task_id"])')"
HANDOFF="$(echo "$SELECTION" | "$GH_PY" -c 'import json,sys; print(json.load(sys.stdin)["handoff"])')"
echo "  task_id: $TASK_ID"
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 3: Open the run directory

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 3] Opening the shared run directory..."

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init \
    --task-id "$TASK_ID" \
    --set "project_root=$GH_PROJECT_ROOT" \
    --set "selected_by=gh-screen")"

python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase select

# Validates against intake-handoff.v1 before recording. A schema violation here
# stops the pipeline now rather than confusing gh-locate later.
python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" \
    --contract intake.v1 \
    --file "$HANDOFF" \
    --skill gh-screen || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase select --reason "intake handoff failed validation"
    echo "[$(date +%T)] === Phase 3/3: select — FAILED: invalid handoff ==="
    exit 1
}

# Carry the logs from the scratch dir into the run dir so the whole story
# lives in one place.
cp -r "$LOGS_DIR/." "$RUN_DIR/logs/" 2>/dev/null || true

python3 "$SCRIPTS_DIR/summarize.py" --file "$RUN_DIR/handoffs/intake.v1.json"
python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase select --metric "$TASK_ID"

echo ""
echo "  Run directory: $RUN_DIR"
echo "[$(date +%T)] === Phase 3/3: select — DONE ($TASK_ID) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Print exactly this handoff block:

```
Selected: <repo>#<number>
Task id:  <task_id>
Run dir:  <run_dir>
Contract: intake.v1 recorded and validated

Next:
  Use gh-locate for task <task_id> in run dir <run_dir>.
```

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `Only accepted candidates can be selected` | record is deferred | Pick an accepted row, or use the escalation flow for a deferred one |
| `no screening record <id>` | id copied wrong | Copy the full id including the `@timestamp` suffix |
| Empty table | filter too narrow | `--difficulty any`, or check Phase 2 actually imported records |
| Handoff fails validation | engine/schema drift | Read the reported field. Additive drift is tolerated; a missing required field is a real bug |

## Note on Re-selection

Selecting flips `review_status` to `selected`, so the record leaves the
candidate pool. Re-running `gh-screen` will not offer it again. The handoff
already on disk stays valid, so continue with `gh-locate` rather than
re-selecting.
