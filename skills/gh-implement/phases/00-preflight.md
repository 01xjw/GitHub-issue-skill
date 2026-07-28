# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 300s

## Objective

1. Resolve the engine, the plan, and the checkout.
2. Confirm the working tree is clean and record a snapshot to roll back to.
3. Show exactly which files the chosen candidate will touch.

## Execution

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-implement"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check --llm || exit 1
GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
mkdir -p "$LOGS_DIR"
export RUN_DIR LOGS_DIR
PHASE_LOG="${LOGS_DIR}/phase_0_preflight.log"

{
set -uo pipefail
echo "[$(date +%T)] === Phase 0/2: preflight — STARTING ==="

# ── Step 1: Upstream contracts ─────────────────────────────────────────────
echo "[$(date +%T)] [Step 1] Resolving contracts..."
PLAN="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" --contract implementation-plan.v1)" || {
    echo "  implementation-plan.v1 is missing. Run gh-fix-plan first."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no plan ==="
    exit 1
}
LOCATION="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" --contract location-plan.v1)" || {
    echo "  location-plan.v1 is missing. Run gh-locate first."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no location plan ==="
    exit 1
}
echo "  plan     : $PLAN"
echo "  location : $LOCATION"

# ── Step 2: The candidate we are about to build ────────────────────────────
echo "[$(date +%T)] [Step 2] Chosen candidate..."
CHOSEN="$("$GH_PY" -c "
import json
cfg = json.load(open('$RUN_DIR/config.json'))
plan = json.load(open('$PLAN'))
print(cfg.get('chosen_candidate') or plan.get('recommended') or '')
")"
[ -n "$CHOSEN" ] || {
    echo "  No candidate chosen and no recommendation in the plan."
    echo "  Re-run gh-fix-plan review, or name a candidate id."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no candidate ==="
    exit 1
}

"$GH_PY" - <<PYEOF
import json
plan = json.load(open("$PLAN"))
cand = next((c for c in plan.get("candidate_solutions", [])
             if c.get("id") == "$CHOSEN"), None)
if cand is None:
    raise SystemExit(f"  candidate $CHOSEN not found in the plan")
est = cand.get("estimated_change", {}) or {}
print(f"  id       : {cand.get('id')}")
print(f"  title    : {cand.get('title')}")
print(f"  approach : {cand.get('approach')}")
print(f"  risk     : {(cand.get('risk') or {}).get('level')}")
print(f"  files    : {est.get('file_count')}")
print("  will modify:")
for point in cand.get("modification_points") or []:
    print(f"    {point.get('change_kind', 'edit'):<7} {point.get('path')}")
if cand.get("approach") == "mitigation":
    print()
    print("  NOTE: this is a mitigation, not a root-cause fix. The PR must say so.")
PYEOF

# ── Step 3: Checkout state and snapshot ────────────────────────────────────
echo "[$(date +%T)] [Step 3] Working tree..."
CHECKOUT="$("$GH_PY" -c "
import json
print((json.load(open('$LOCATION')).get('source_ref') or {}).get('checkout') or '')
")"
[ -n "$CHECKOUT" ] && [ -d "$CHECKOUT" ] || {
    echo "  No usable checkout in location-plan.v1 (got: '${CHECKOUT:-empty}')."
    echo "  Re-run gh-locate so a checkout is cloned or provided."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no checkout ==="
    exit 1
}
echo "  checkout: $CHECKOUT"

DIRTY="$(git -C "$CHECKOUT" status --porcelain 2>/dev/null | head -20)"
if [ -n "$DIRTY" ]; then
    echo "  Working tree is DIRTY:"
    echo "$DIRTY" | sed 's/^/    /'
    echo "  Patching over uncommitted work makes the result unreviewable."
    echo "  Stash or commit first, then re-run."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: dirty tree ==="
    exit 1
fi

SNAPSHOT_REF="$(git -C "$CHECKOUT" rev-parse HEAD 2>/dev/null)"
echo "  clean at $SNAPSHOT_REF"
echo "  rollback: git -C $CHECKOUT reset --hard $SNAPSHOT_REF && git -C $CHECKOUT clean -fd"

python3 "$SCRIPTS_DIR/run_state.py" init \
    --task-id "{{TASK_ID}}" --run-dir "$RUN_DIR" \
    --set "checkout=$CHECKOUT" \
    --set "snapshot_ref=$SNAPSHOT_REF" \
    --set "chosen_candidate=$CHOSEN" >/dev/null

echo "[$(date +%T)] === Phase 0/2: preflight — DONE ($CHOSEN, clean tree) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the chosen candidate, the files it will touch, the checkout path, and the
snapshot ref. Include the rollback command in the message — the user should not
have to ask how to undo this.

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `no plan` | `gh-fix-plan` has not run | Run it for this task |
| `no candidate` | review phase was skipped | Re-run `gh-fix-plan` review, or name a candidate id |
| `no checkout` | location plan was `reserved` | Re-run `gh-locate` allowing a clone |
| `dirty tree` | uncommitted work in the checkout | Stash or commit, then retry |
