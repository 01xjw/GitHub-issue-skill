# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 180s

## Objective

1. Resolve the engine and verify the LLM gateway actually answers.
2. Load the upstream contracts and judge how strong the evidence is.
3. Stop now if the plan would rest on nothing.

## Execution

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-fix-plan"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check --llm || exit 1
GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
mkdir -p "$LOGS_DIR"
PHASE_LOG="${LOGS_DIR}/phase_0_preflight.log"

{
set -uo pipefail
echo "[$(date +%T)] === Phase 0/2: preflight — STARTING ==="

# ── Step 1: LLM gateway ────────────────────────────────────────────────────
# This is the first stage that needs a model. A misconfigured gateway produces
# template output that looks like analysis, which is worse than stopping.
echo "[$(date +%T)] [Step 1] Verifying the LLM gateway..."
"$GH_BIN" llm-check --output "$GH_PROJECT_ROOT" || {
    echo "  LLM configuration is not usable."
    echo "  Fix it, then verify with: $GH_BIN llm-check --output $GH_PROJECT_ROOT --ping"
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: llm-check ==="
    exit 1
}

# ── Step 2: Upstream contracts ─────────────────────────────────────────────
echo "[$(date +%T)] [Step 2] Resolving upstream contracts..."
LOCATION="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" --contract location-plan.v1)" || {
    echo "  location-plan.v1 is missing. Run gh-locate first."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no location plan ==="
    exit 1
}
echo "  location plan: $LOCATION"

# Optional: feature gaps legitimately have nothing to reproduce.
REPRO="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" \
    --contract reproduction-report.v1 --optional)"
[ -n "$REPRO" ] && echo "  reproduction:  $REPRO" || echo "  reproduction:  (none)"

# ── Step 3: How strong is the evidence? ────────────────────────────────────
echo "[$(date +%T)] [Step 3] Evidence assessment..."
"$GH_PY" - <<PYEOF
import json, sys

loc = json.load(open("$LOCATION"))
scope = loc.get("code_scope", {}) or {}
unc = loc.get("uncertainty", {}) or {}
candidates = loc.get("candidate_locations") or []
primary = [c for c in candidates if c.get("role") == "primary"]

print(f"  candidates      : {len(candidates)} ({len(primary)} primary)")
print(f"  scope confidence: {scope.get('confidence')}")
print(f"  uncertainty     : {unc.get('level')}")

outcome = "none"
repro_path = "$REPRO".strip()
if repro_path:
    rep = json.load(open(repro_path))
    ex = rep.get("execution", {}) or {}
    outcome = ex.get("outcome", "unknown")
    print(f"  reproduction    : {outcome} (reproduced={ex.get('reproduced')})")

weak = []
if scope.get("confidence") == "weak":
    weak.append("location matched on keywords only, no symbol-level hits")
if unc.get("level") == "high":
    weak.append("location plan flagged high uncertainty")
if outcome not in ("reproduced",):
    weak.append(f"issue was not confirmed reproduced (outcome={outcome})")

if weak:
    print()
    print("  WEAK EVIDENCE:")
    for item in weak:
        print(f"    - {item}")
    print("  Candidates will be speculative. Say so when presenting them.")

# The evidence bar only blocks bug fixes: a feature gap has no failure to
# reproduce, so demanding one would be incoherent.
problem_type = (loc.get("problem_type")
                or loc.get("intake_ref", {}).get("type") or "bug")
if "{{REQUIRE_REPRO}}" == "1" and outcome != "reproduced" and problem_type == "bug":
    print()
    print("  BLOCKED: evidence bar requires a confirmed reproduction.")
    print("  Either run gh-locate with MODE=execute, or re-run with REQUIRE_REPRO=0.")
    sys.exit(3)
PYEOF

EVIDENCE_RC=$?
if [ "$EVIDENCE_RC" -eq 3 ]; then
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: evidence bar not met ==="
    exit 1
fi

echo "[$(date +%T)] === Phase 0/2: preflight — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the LLM gateway state, both upstream contracts, and the evidence
assessment.

If the assessment printed `WEAK EVIDENCE`, repeat those lines to the user before
generating anything. They should decide whether a speculative plan is worth the
model call.

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `llm-check` fails | gateway not configured | Configure it, verify with `llm-check --ping` |
| `no location plan` | `gh-locate` has not run | Run `gh-locate` for this task |
| `evidence bar not met` | bug never reproduced | `gh-locate` with `MODE=execute`, or set `REQUIRE_REPRO=0` |
