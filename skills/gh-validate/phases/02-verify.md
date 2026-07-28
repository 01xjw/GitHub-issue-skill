# Phase 2: Verify

**Phase name**: `verify`  **Phase number**: 2  **Timeout**: 3600s

## Objective

1. Run the fixed code under the baseline's exact conditions.
2. Compare: is the failure gone, are numerics within tolerance, is performance
   intact.
3. Emit a validated `validation-report.v1` with an honest verdict.

## Execution — Step 1: Build the evaluation plan

```bash
PHASE_LOG="${LOGS_DIR}/phase_2_verify.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase verify

{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: verify — STARTING ==="

echo "[$(date +%T)] [Step 1] Building the evaluation plan..."
"$GH_BIN" validate \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --change-set "$CHANGE_SET" \
    {{DTYPE_FLAG}} \
    > "${LOGS_DIR}/validate_plan.json"

REPORT="${GH_PROJECT_ROOT}/artifacts/validation-reports/{{TASK_ID}}.json"
[ -f "$REPORT" ] || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase verify --reason "no validation report produced"
    echo "[$(date +%T)] === Phase 2/2: verify — FAILED: no artifact ==="
    exit 1
}

python3 "$SCRIPTS_DIR/summarize.py" --file "$REPORT"

echo ""
echo "  Tolerance in use:"
"$GH_PY" -c "
import json
t = (json.load(open('$REPORT')).get('gpu_eval') or {}).get('tolerance') or {}
print(f\"    dtype={t.get('dtype')} rtol={t.get('rtol')} atol={t.get('atol')} source={t.get('source')}\")
if t.get('source') == 'heuristic':
    print('    NOTE: default for the dtype, not chosen for this operator.')
    print('    See references/TOLERANCE.md -- reduction length matters.')
"
} 2>&1 | tee -a "$PHASE_LOG"
```

**Stop here when `MODE=plan`.** Record the report (Step 3) and finish with a
`null` verdict, which is correct: nothing was measured.

## Execution — Step 2: Run the fixed side (only when `MODE=execute`)

```bash
{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: verify — ARMED ==="
echo "  GPU: ${GPU_ARCH:-none}   dtype: {{DTYPE}}   repeats: {{REPEATS}}"

# Same reproduction, same repeats, same backend as the baseline. Any difference
# here makes the comparison measure the difference in conditions.
echo "[$(date +%T)] [Step 2] Running the fixed code..."
T_START=$(date +%s)

"$GH_BIN" reproduce \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --backend "{{BACKEND}}" \
    --execute \
    --flaky-repeat {{REPEATS}} \
    --timeout {{TIMEOUT}} \
    > "${LOGS_DIR}/fixed_repro.json" 2>&1

T_END=$(date +%s)
echo "[$(date +%T)] [Step 2] Fixed run took $(( T_END - T_START ))s"

cp "${GH_PROJECT_ROOT}/artifacts/reproduction-reports/{{TASK_ID}}.json" \
   "${LOGS_DIR}/fixed_reproduction.json" 2>/dev/null || true

# ── Step 3: Compare the two sides ──────────────────────────────────────────
echo "[$(date +%T)] [Step 3] Baseline versus fixed..."
"$GH_PY" - <<'PYEOF'
import json, os

logs = os.environ["LOGS_DIR"]

def load(name):
    try:
        return json.load(open(f"{logs}/{name}"))
    except Exception:
        return None

base = load("baseline_reproduction.json")
fixed = load("fixed_reproduction.json")

if not base or not fixed:
    print("  Missing one side; no comparison is possible.")
    print(f"    baseline: {'ok' if base else 'MISSING'}")
    print(f"    fixed   : {'ok' if fixed else 'MISSING'}")
    raise SystemExit(0)

b = base.get("execution") or {}
f = fixed.get("execution") or {}

print(f"  {'':14} {'baseline':>12} {'fixed':>12}")
print("  " + "-" * 40)
print(f"  {'reproduced':14} {str(b.get('reproduced')):>12} {str(f.get('reproduced')):>12}")
print(f"  {'repro rate':14} {str(b.get('repro_rate')):>12} {str(f.get('repro_rate')):>12}")
print(f"  {'exit code':14} {str(b.get('exit_code')):>12} {str(f.get('exit_code')):>12}")
print(f"  {'outcome':14} {str(b.get('outcome')):>12} {str(f.get('outcome')):>12}")
print()

if b.get("reproduced") is True and f.get("reproduced") is False:
    rate = b.get("repro_rate")
    print("  The original failure reproduced before the fix and not after.")
    if isinstance(rate, (int, float)) and rate < 1.0:
        print(f"  Caveat: the baseline was flaky ({rate:.0%}), so a clean fixed")
        print("  run is weaker evidence than it looks.")
    else:
        print("  This is the strongest evidence this stage can produce.")
elif b.get("reproduced") is True and f.get("reproduced") is True:
    print("  The failure still reproduces after the fix. It did not work.")
elif b.get("reproduced") is False:
    print("  The baseline never failed, so a passing fixed run proves nothing")
    print("  about this fix.")
else:
    print("  Not enough evidence on one or both sides for a conclusion.")
PYEOF
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 3: Record and judge

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 4] Recording validation-report.v1..."

python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract validation-report.v1 \
    --file "$REPORT" --skill gh-validate || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase verify --reason "validation report failed validation"
    exit 1
}

VERDICT="$("$GH_PY" -c "
import json
v = (json.load(open('$RUN_DIR/handoffs/validation-report.v1.json')).get('verdict') or {})
print(v.get('fix_confirmed'))
")"

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase verify --metric "fix_confirmed=$VERDICT"
echo "[$(date +%T)] === Phase 2/2: verify — DONE (fix_confirmed=$VERDICT) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the verdict with its exact meaning, and never round `null` up:

| `fix_confirmed` | Say | Next |
|---|---|---|
| `true` | verified on <gfx arch>: failure gone, no regression | `gh-publish` |
| `false` | not fixed, or a regression appeared | back to `gh-fix-plan` |
| `null` | **no target-environment evidence** | `gh-publish` will mark it incomplete |

Also report:

- **Evidence references.** Which artifacts back the verdict. An empty
  `evidence_refs` with `fix_confirmed: true` is a contradiction — challenge it.
- **Tolerance and its source.** `heuristic` means a dtype default.
- **Regression status.** Performance and precision separately, each `true`,
  `false`, or `null`.
- **Environment fingerprint.** ROCm version, gfx arch, container digest.

## The verdict is yours, not the engine's

The engine leaves `fix_confirmed: null` unless real evidence exists. Do not
override that from reasoning. If you believe the fix is correct but no GPU run
happened, the honest report is:

```
fix_confirmed: null — no GPU evidence was gathered.
The change is consistent with the root cause and local tests pass, but
nothing has verified it on target hardware.
```

That is a useful, publishable statement. "Looks right to me" is not evidence,
and the whole reason this skill is separate from `gh-implement` is so that
distinction survives to the PR.
