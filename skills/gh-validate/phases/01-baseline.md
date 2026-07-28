# Phase 1: Baseline

**Phase name**: `baseline`  **Phase number**: 1  **Timeout**: 3600s
**Skipped when** `MODE=cpu-only`.

## Objective

1. Measure the pre-fix behavior under exactly the conditions the fixed run will
   use.
2. Confirm the original failure actually reproduces on the baseline.
3. Restore the fixed tree afterwards, whatever happens.

## Why this phase exists

Without a baseline there is nothing to compare against, and two claims become
unsupportable: "the original failure is gone" and "no performance regression".

Confirming the failure on the baseline also catches a common false positive: if
the issue does not reproduce before the fix either, then the fix is not what
made it pass.

## Execution

```bash
PHASE_LOG="${LOGS_DIR}/phase_1_baseline.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase baseline

{
set -uo pipefail
echo "[$(date +%T)] === Phase 1/2: baseline — STARTING ==="

# Any exit path must leave the tree on the fixed revision. Without this, a
# failure here silently invalidates Phase 2.
restore_fixed() {
    echo "[$(date +%T)] Restoring the fixed tree..."
    git -C "$CHECKOUT" checkout - >/dev/null 2>&1 || true
    git -C "$CHECKOUT" stash pop >/dev/null 2>&1 || true
    git -C "$CHECKOUT" status --porcelain | head -5
}
trap restore_fixed EXIT

# ── Step 1: Switch to the pre-fix revision ─────────────────────────────────
echo "[$(date +%T)] [Step 1] Switching to baseline $SNAPSHOT_REF..."
git -C "$CHECKOUT" stash push -u -m "gh-validate-fixed-{{TASK_ID}}" || {
    echo "  Nothing to stash, or stash failed. Continuing."
}
git -C "$CHECKOUT" checkout "$SNAPSHOT_REF" 2>&1 | tail -2 || {
    echo "[$(date +%T)] === Phase 1/2: baseline — FAILED: cannot checkout baseline ==="
    exit 1
}
echo "  now at: $(git -C "$CHECKOUT" rev-parse --short HEAD)"

# ── Step 2: Reproduce the original failure ─────────────────────────────────
# Reuse the reproduction the locate stage already built, so baseline and the
# original bug report describe the same thing.
echo "[$(date +%T)] [Step 2] Reproducing the original failure on the baseline..."
T_START=$(date +%s)

"$GH_BIN" reproduce \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --backend "{{BACKEND}}" \
    --execute \
    --flaky-repeat {{REPEATS}} \
    --timeout {{TIMEOUT}} \
    > "${LOGS_DIR}/baseline_repro.json" 2>&1

BASE_RC=$?
T_END=$(date +%s)
echo "[$(date +%T)] [Step 2] Baseline run took $(( T_END - T_START ))s (rc=$BASE_RC)"

cp "${GH_PROJECT_ROOT}/artifacts/reproduction-reports/{{TASK_ID}}.json" \
   "${LOGS_DIR}/baseline_reproduction.json" 2>/dev/null || true

# ── Step 3: Did it fail as expected? ───────────────────────────────────────
echo "[$(date +%T)] [Step 3] Baseline assessment..."
"$GH_PY" - <<'PYEOF'
import json, os
path = os.environ["LOGS_DIR"] + "/baseline_reproduction.json"
try:
    rep = json.load(open(path))
except Exception:
    print("  No baseline reproduction report; comparison will be weaker.")
    raise SystemExit(0)

ex = rep.get("execution") or {}
print(f"  outcome      : {ex.get('outcome')}")
print(f"  reproduced   : {ex.get('reproduced')}")
print(f"  repro rate   : {ex.get('repro_rate')}")
print(f"  exit code    : {ex.get('exit_code')}")

if ex.get("reproduced") is True:
    rate = ex.get("repro_rate")
    if isinstance(rate, (int, float)) and rate < 1.0:
        print()
        print(f"  FLAKY: reproduces {rate:.0%} of the time. A fixed run that")
        print("  passes may just have been lucky. Interpret Phase 2 with care.")
elif ex.get("reproduced") is False:
    print()
    print("  The original failure did NOT reproduce on the baseline.")
    print("  If it does not fail before the fix, a pass after the fix proves")
    print("  nothing. Check the environment matches the issue before continuing.")
else:
    print()
    print("  No baseline evidence gathered (reserved or not run).")
PYEOF

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase baseline --metric "baseline captured"
echo "[$(date +%T)] === Phase 1/2: baseline — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the baseline outcome, the reproduction rate, and where the artifacts
landed. Confirm explicitly that the tree is back on the fixed revision:

```bash
git -C "$CHECKOUT" rev-parse --short HEAD
git -C "$CHECKOUT" status --porcelain | head
```

If the tree is not restored, stop. Every measurement after this point would be
against the wrong code.

## Three baseline outcomes

| Baseline result | Meaning | Effect on Phase 2 |
|---|---|---|
| reproduced, rate 1.0 | clean, deterministic failure | strongest possible comparison |
| reproduced, rate < 1.0 | flaky | a fixed pass may be luck; more repeats needed |
| did not reproduce | environment mismatch, or already fixed | the comparison proves nothing; fix the environment first |

## Note on flaky baselines

A baseline that reproduces 30 percent of the time needs far more than
`{{REPEATS}}` runs on the fixed side to distinguish a real fix from chance. With
a 0.3 failure rate, ten clean runs still leave meaningful probability of luck.
Say this in the report rather than quietly treating ten passes as proof.
