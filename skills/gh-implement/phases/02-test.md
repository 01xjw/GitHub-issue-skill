# Phase 2: Test

**Phase name**: `test`  **Phase number**: 2  **Timeout**: 3600s
**Skipped when** `MODE=plan` or `TEST_SCOPE=none`.

## Objective

1. Build, if the change touches native code.
2. Run the affected tests.
3. Report the quality gate as it actually is, including "not run".

## Before You Start

A native build is the longest step in the pipeline. Say so:

```
Building <repo> (incremental) and running <n> affected tests in the
<backend> backend. A native ROCm build can take 20-40 minutes the first time.
```

## Execution

```bash
PHASE_LOG="${LOGS_DIR}/phase_2_test.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase test

{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: test — STARTING ==="

# ── Step 1: Build and test ─────────────────────────────────────────────────
echo "[$(date +%T)] [Step 1] Build and test via the execution backend..."
T_START=$(date +%s)

"$GH_BIN" implement \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --implementation-plan "$PLAN" \
    --location-plan "$LOCATION" \
    --execute \
    {{TEST_FLAG}} \
    > "${LOGS_DIR}/implement_test.json"

TEST_RC=$?
T_END=$(date +%s)
echo "[$(date +%T)] [Step 1] Finished in $(( T_END - T_START ))s (rc=$TEST_RC)"

CHANGE_SET="${GH_PROJECT_ROOT}/artifacts/change-sets/{{TASK_ID}}.json"

# ── Step 2: Record, pass or fail ───────────────────────────────────────────
# A failed change set is still a contract: it is what gh-fix-plan replans from.
echo "[$(date +%T)] [Step 2] Recording change-set.v1..."
python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract change-set.v1 \
    --file "$CHANGE_SET" --skill gh-implement || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase test --reason "change set failed validation"
    echo "[$(date +%T)] === Phase 2/2: test — FAILED: invalid contract ==="
    exit 1
}

python3 "$SCRIPTS_DIR/summarize.py" --file "$RUN_DIR/handoffs/change-set.v1.json"

# ── Step 3: Interpret the gate ─────────────────────────────────────────────
echo "[$(date +%T)] [Step 3] Quality gate..."
"$GH_PY" - <<PYEOF
import json, sys

cs = json.load(open("$RUN_DIR/handoffs/change-set.v1.json"))
build = cs.get("build") or {}
tests = cs.get("tests") or {}
report = tests.get("report") or {}
gate = cs.get("quality_gate") or {}
feedback = cs.get("feedback") or {}
execution = cs.get("execution") or {}

print(f"  execution : {execution.get('status')}")
print(f"  build     : {build.get('status')} (required={build.get('required')})")
print(f"  tests     : {tests.get('status')}")
print(f"  passed    : {report.get('passed')}   failed: {report.get('failed')}")
print(f"  gate      : {gate.get('passed')}")
for reason in (gate.get("reasons") or [])[:4]:
    print(f"              {reason}")

for err in (build.get("errors") or [])[:5]:
    print(f"  BUILD ERROR: {str(err)[:100]}")

selected = tests.get("selected") or []
if not selected:
    print()
    print("  No tests were selected. This is NOT a pass -- nothing verified the")
    print("  change. Selection comes from the location plan's test_targets,")
    print("  which were empty. Name tests explicitly with TEST_SCOPE=named.")

if gate.get("passed") is None:
    print()
    print("  Gate is null: not run, which is different from passed.")

if feedback.get("to_module"):
    print()
    print(f"  FEEDBACK -> {feedback['to_module']}")
    print(f"    stage : {feedback.get('failed_stage')}")
    print(f"    reason: {feedback.get('reason')}")
    sys.exit(7)
PYEOF

GATE_RC=$?

# ── Step 4: Re-check test integrity against the final tree ─────────────────
echo "[$(date +%T)] [Step 4] Final test integrity check..."
git -C "$CHECKOUT" --no-pager diff "$SNAPSHOT_REF" > "${LOGS_DIR}/final.diff"
python3 "$SCRIPTS_DIR/check_test_integrity.py" --diff "${LOGS_DIR}/final.diff"

if [ "$GATE_RC" -eq 7 ]; then
    python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
        --phase test --metric "failed, feedback to plan"
    echo "[$(date +%T)] === Phase 2/2: test — DONE (needs replan) ==="
else
    python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
        --phase test --metric "gate evaluated"
    echo "[$(date +%T)] === Phase 2/2: test — DONE ==="
fi
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report build status, test counts, the quality gate, and the integrity check.

Then give the honest verdict, using this mapping:

| State | Say | Next |
|---|---|---|
| gate `true`, tests ran, integrity clean | change applied and verified locally | `gh-validate` |
| gate `true`, integrity flagged | tests pass, but a test was weakened | review the flags before continuing |
| gate `true`, zero tests selected | applied, **nothing verified it** | name tests, re-run |
| gate `null` | not run, evidence absent | arm the run, or configure the backend |
| gate `false` | failed | read the feedback, replan |
| `feedback.to_module = plan` | needs a different approach | `gh-fix-plan` with `MODE=replan` |

## Why the integrity check runs twice

Once after applying, once after the full build-and-test cycle. The second pass
matters because a build or test step can modify files itself — generated
sources, updated fixtures, refreshed snapshots. Only the final diff shows what
actually goes into the PR.

## Handing to validation

`gh-validate` is deliberately a separate skill with a separate model context.
It does not read this skill's conclusions; it reads the change set and forms its
own judgement. Do not pre-empt it by declaring the fix confirmed. Local tests
passing is evidence, not a verdict.

```
Use gh-validate for task <task_id> in run dir <run_dir>.
```
