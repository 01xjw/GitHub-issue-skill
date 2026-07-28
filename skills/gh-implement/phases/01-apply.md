# Phase 1: Apply

**Phase name**: `apply`  **Phase number**: 1  **Timeout**: 900s
**Skipped when** `MODE=test-only`.

## Objective

1. Generate the patch as structured search/replace edits.
2. Show it before writing anything.
3. Apply it, run static checks, and check test integrity.

## Execution — Step 1: Generate the edit plan (dry)

```bash
PHASE_LOG="${LOGS_DIR}/phase_1_apply.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase apply

{
set -uo pipefail
echo "[$(date +%T)] === Phase 1/2: apply — STARTING (dry) ==="

echo "[$(date +%T)] [Step 1] Generating the edit plan..."
"$GH_BIN" implement \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --implementation-plan "$PLAN" \
    --location-plan "$LOCATION" \
    > "${LOGS_DIR}/implement_dry.json"

CHANGE_SET="${GH_PROJECT_ROOT}/artifacts/change-sets/{{TASK_ID}}.json"
[ -f "$CHANGE_SET" ] || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase apply --reason "no change set produced"
    echo "[$(date +%T)] === Phase 1/2: apply — FAILED: no artifact ==="
    exit 1
}

echo "[$(date +%T)] [Step 2] Planned edits:"
python3 "$SCRIPTS_DIR/summarize.py" --file "$CHANGE_SET"

"$GH_PY" - <<PYEOF
import json
cs = json.load(open("$CHANGE_SET"))
edits = cs.get("edits") or []
print()
print(f"  {len(edits)} edit(s) planned:")
for e in edits:
    print(f"    [{e.get('change_kind', 'edit'):<7}] {e.get('path')}")
    if e.get("symbol"):
        print(f"              symbol: {e['symbol']}")
    if e.get("rationale"):
        print(f"              why:    {e['rationale'][:80]}")
    for hazard in e.get("hazards") or []:
        print(f"              HAZARD: {hazard[:80]}")
    if e.get("diff"):
        print("              --- diff ---")
        for line in str(e["diff"]).splitlines()[:40]:
            print(f"              {line}")
if not any(e.get("diff") for e in edits):
    print()
    print("  No diffs generated. The engine planned edits but produced no patch")
    print("  content -- applying now would change nothing.")
PYEOF
} 2>&1 | tee -a "$PHASE_LOG"
```

**Stop here when `MODE=plan`.** Record the change set (Step 4) and finish.

## Execution — Step 2: Apply (only when `MODE=apply`)

Show the diff from Step 1 and get explicit agreement first.

```bash
{
set -uo pipefail
echo "[$(date +%T)] === Phase 1/2: apply — ARMED ==="
echo "  Checkout: $CHECKOUT"
echo "  Snapshot: $SNAPSHOT_REF"

"$GH_BIN" implement \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --implementation-plan "$PLAN" \
    --location-plan "$LOCATION" \
    --execute \
    > "${LOGS_DIR}/implement_armed.json"

APPLY_RC=$?
echo "[$(date +%T)] Apply finished (rc=$APPLY_RC)"

if [ "$APPLY_RC" -ne 0 ]; then
    echo "  Patch application failed. The tree may be partially modified."
    echo "  Roll back with:"
    echo "    git -C $CHECKOUT reset --hard $SNAPSHOT_REF && git -C $CHECKOUT clean -fd"
fi
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 3: Static checks and test integrity

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 3] What actually changed..."

git -C "$CHECKOUT" --no-pager diff --stat "$SNAPSHOT_REF" | sed 's/^/    /'
git -C "$CHECKOUT" --no-pager diff "$SNAPSHOT_REF" > "${LOGS_DIR}/applied.diff"
echo "  full diff: ${LOGS_DIR}/applied.diff"

# The core anti-cheating check: did the patch make tests pass by weakening them?
echo "[$(date +%T)] [Step 4] Test integrity..."
python3 "$SCRIPTS_DIR/check_test_integrity.py" --diff "${LOGS_DIR}/applied.diff"

# Confirm nothing outside the plan was touched.
echo "[$(date +%T)] [Step 5] Scope check..."
"$GH_PY" - <<PYEOF
import json, subprocess
plan = json.load(open("$PLAN"))
cand_id = "$CHOSEN"
cand = next((c for c in plan.get("candidate_solutions", [])
             if c.get("id") == cand_id), {})
allowed = {p.get("path") for p in (cand.get("modification_points") or [])}

changed = subprocess.run(
    ["git", "-C", "$CHECKOUT", "diff", "--name-only", "$SNAPSHOT_REF"],
    capture_output=True, text=True,
).stdout.split()

unexpected = [p for p in changed if p not in allowed]
if unexpected:
    print(f"  {len(unexpected)} file(s) changed that the plan did not name:")
    for p in unexpected:
        print(f"    {p}")
    print("  Scope expansion needs a recorded reason. Confirm each of these is")
    print("  necessary, or roll back and re-plan.")
else:
    print(f"  All {len(changed)} changed file(s) are within the plan.")
PYEOF
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 4: Record

```bash
{
set -uo pipefail
python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract change-set.v1 \
    --file "$CHANGE_SET" --skill gh-implement || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase apply --reason "change set failed validation"
    exit 1
}
python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase apply --metric "patch applied"
echo "[$(date +%T)] === Phase 1/2: apply — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the files changed with line counts, anything the integrity check flagged,
anything outside the plan's scope, and the rollback command.

## On `diff: null`

If every edit has `diff: null`, the engine planned the change but produced no
patch content. Applying achieves nothing. Say that plainly rather than reporting
"applied successfully" — an empty patch that passes tests is the most misleading
possible result.

## On Failure

A failed apply is not a dead end; it is input for replanning. Make sure the
change set carries `feedback.to_module = plan` with the real reason, then:

```
Use gh-fix-plan for task <task_id> in run dir <run_dir> with MODE=replan.
```

Roll back before retrying, so the next attempt starts from a clean tree.
