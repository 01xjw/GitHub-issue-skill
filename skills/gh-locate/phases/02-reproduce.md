# Phase 2: Reproduce

**Phase name**: `reproduce`  **Phase number**: 2
**Timeout**: 120s dry, 3600s armed
**Skipped when** `MODE=locate-only`.

## Objective

1. Match a pre-built ROCm container for the repository and architecture.
2. Build a minimal reproduction script from the issue evidence.
3. Dry run first. Then, only on request, actually run it.
4. Emit a validated `reproduction-report.v1`.

## Execution — Step 1: Dry run (always)

Produces the full plan without running anything.

```bash
PHASE_LOG="${LOGS_DIR}/phase_2_reproduce.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase reproduce

{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: reproduce — STARTING (dry) ==="

echo "[$(date +%T)] [Step 1] Building the reproduction plan..."
"$GH_BIN" reproduce \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --backend "{{BACKEND}}" \
    --flaky-repeat {{FLAKY_REPEAT}} \
    > "${LOGS_DIR}/reproduce_dry.json"

REPORT="${GH_PROJECT_ROOT}/artifacts/reproduction-reports/{{TASK_ID}}.json"
[ -f "$REPORT" ] || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase reproduce --reason "no reproduction report produced"
    echo "[$(date +%T)] === Phase 2/2: reproduce — FAILED: no artifact ==="
    exit 1
}

echo "[$(date +%T)] [Step 2] Planned reproduction:"
python3 "$SCRIPTS_DIR/summarize.py" --file "$REPORT"

echo ""
echo "  --- script that would run ---"
"$GH_PY" -c "
import json
d = json.load(open('$REPORT'))
print(d.get('reproduction_plan', {}).get('script', '(none)'))
"
echo "  --- end script ---"
} 2>&1 | tee -a "$PHASE_LOG"
```

**Stop here when `MODE=plan`.** Show the script and the matched container, then
record the contract (Step 3) and finish.

## Execution — Step 2: Armed run (only when `MODE=execute`)

Show the script from Step 1 and get explicit agreement before this runs.

```bash
{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: reproduce — ARMED ==="
echo "  Backend: {{BACKEND}}   Repeats: {{FLAKY_REPEAT}}   Timeout: {{TIMEOUT}}s"

T_START=$(date +%s)
"$GH_BIN" reproduce \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --backend "{{BACKEND}}" \
    --execute \
    --flaky-repeat {{FLAKY_REPEAT}} \
    --timeout {{TIMEOUT}} \
    {{CHECKOUT_FLAG}} \
    > "${LOGS_DIR}/reproduce_armed.json"

REPRO_RC=$?
T_END=$(date +%s)
echo "[$(date +%T)] Armed run finished in $(( T_END - T_START ))s (rc=$REPRO_RC)"
} 2>&1 | tee -a "$PHASE_LOG"
```

A non-zero exit is not automatically a phase failure: "did not reproduce" is a
legitimate, informative result. Read `execution.outcome` before deciding.

## Execution — Step 3: Record and interpret

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 3] Recording reproduction-report.v1..."

python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract reproduction-report.v1 \
    --file "$REPORT" --skill gh-locate || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase reproduce --reason "reproduction report failed validation"
    exit 1
}

python3 "$SCRIPTS_DIR/summarize.py" --file "$RUN_DIR/handoffs/reproduction-report.v1.json"

OUTCOME="$("$GH_PY" -c "
import json
d = json.load(open('$RUN_DIR/handoffs/reproduction-report.v1.json'))
print((d.get('execution') or {}).get('outcome', 'unknown'))
")"

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase reproduce --metric "$OUTCOME"
echo "[$(date +%T)] === Phase 2/2: reproduce — DONE ($OUTCOME) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the outcome using its exact meaning. Do not flatten these into "failed":

| `execution.outcome` | What to tell the user | Next |
|---|---|---|
| `reproduced` | confirmed on this environment, with repro rate | continue to `gh-fix-plan` |
| `not_reproduced_env` | environment does not match the issue | fix env, re-run Phase 2 |
| `not_reproduced_fixed` | already fixed upstream | stop; the task is obsolete |
| `error` | the harness broke, nothing was learned | read the log, fix, retry |
| `not_run` | dry run, or backend reserved | arm the run, or configure the backend |

Also report:

- **Container**: matched name and whether the gfx architecture actually covers
  the target. `status: matched` with a gfx warning is a partial match.
- **Fingerprint**: ROCm version and gfx arch, when captured. Without these the
  result is not reproducible later.
- **Repro rate**: with `--flaky-repeat > 1`, the fraction of runs that hit the
  signature. Anything below 1.0 means flaky, and the fix will be hard to verify.

## A Note on `reserved`

`execution.status = reserved` with a prepared script is the designed behaviour
when the GPU backend is not configured. Present it as "ready to run once a GPU
backend exists", not as a failure. The plan, container match, and script are all
still valid work.
