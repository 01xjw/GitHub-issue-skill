# Phase 1: Plan

**Phase name**: `plan`  **Phase number**: 1  **Timeout**: 600s

## Objective

1. Generate a root-cause hypothesis and ranked fix candidates.
2. Emit a validated `implementation-plan.v1`.
3. Cross-check anything kernel-adjacent against the porting reference.

## Before You Start

This calls the model. Say what it costs:

```
Generating fix candidates for <repo>#<number>.
One to three minutes depending on gateway latency.
```

## Execution

```bash
PHASE_LOG="${LOGS_DIR}/phase_1_plan.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase plan

{
set -uo pipefail
echo "[$(date +%T)] === Phase 1/2: plan — STARTING ==="

# ── Step 1: Generate ───────────────────────────────────────────────────────
echo "[$(date +%T)] [Step 1] Generating candidates..."
T_START=$(date +%s)

"$GH_BIN" fix-plan \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --location-plan "$LOCATION" \
    {{REPRO_FLAG}} \
    > "${LOGS_DIR}/fix_plan_output.json"

PLAN_RC=$?
T_END=$(date +%s)
echo "[$(date +%T)] [Step 1] Finished in $(( T_END - T_START ))s (rc=$PLAN_RC)"

if [ "$PLAN_RC" -ne 0 ]; then
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase plan --reason "fix-plan exited $PLAN_RC"
    echo "[$(date +%T)] === Phase 1/2: plan — FAILED: exit $PLAN_RC ==="
    exit 1
fi

# ── Step 2: Record ─────────────────────────────────────────────────────────
echo "[$(date +%T)] [Step 2] Recording implementation-plan.v1..."
PLAN="${GH_PROJECT_ROOT}/artifacts/implementation-plans/{{TASK_ID}}.json"
[ -f "$PLAN" ] || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase plan --reason "no implementation plan at $PLAN"
    echo "[$(date +%T)] === Phase 1/2: plan — FAILED: no artifact ==="
    exit 1
}

python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract implementation-plan.v1 \
    --file "$PLAN" --skill gh-fix-plan || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase plan --reason "implementation plan failed validation"
    echo "[$(date +%T)] === Phase 1/2: plan — FAILED: invalid contract ==="
    exit 1
}

python3 "$SCRIPTS_DIR/summarize.py" --file "$RUN_DIR/handoffs/implementation-plan.v1.json"

# ── Step 3: Kernel risk cross-check ────────────────────────────────────────
# The engine ranks by change size and risk. It does not know the specific
# NV-to-ROCm traps, so flag them here for the human review in Phase 2.
echo "[$(date +%T)] [Step 3] Kernel risk cross-check..."
"$GH_PY" - <<'PYEOF'
import json, os

plan = json.load(open(os.environ["RUN_DIR"] + "/handoffs/implementation-plan.v1.json"))
kernel_ext = (".cu", ".cuh", ".hip", ".hpp", ".cpp", ".cc", ".h")
flagged = False

for cand in plan.get("candidate_solutions", []) or []:
    est = cand.get("estimated_change", {}) or {}
    paths = [p.get("path", "") for p in (cand.get("modification_points") or [])]
    touches = est.get("touches_kernel_or_compiler") or any(
        p.endswith(kernel_ext) or "csrc/" in p or "kernel" in p.lower() for p in paths
    )
    if not touches:
        continue
    flagged = True
    print(f"  {cand.get('id')}: touches kernel or native code")
    for p in paths[:5]:
        print(f"      {p}")
    print("      review against references/ROCM_PORTING.md:")
    print("        wavefront width, ballot width, LDS banking, atomic dtype support,")
    print("        hipify-generated file, library substitution")
    val = cand.get("validation", {}) or {}
    if not val.get("gpu_required"):
        print("      WARNING: kernel change but validation.gpu_required is false.")
        print("               A kernel fix without GPU evidence is unverifiable.")

if not flagged:
    print("  No candidate touches kernel or native code.")
PYEOF

RECOMMENDED="$("$GH_PY" -c "
import json
d = json.load(open('$RUN_DIR/handoffs/implementation-plan.v1.json'))
print(d.get('recommended', '?'))
")"

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase plan --metric "recommended=$RECOMMENDED"
echo "[$(date +%T)] === Phase 1/2: plan — DONE (recommended=$RECOMMENDED) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

`{{REPRO_FLAG}}` is `--reproduction-report "$REPRO"` when one exists, else
empty. `RUN_DIR` must be exported for the Step 3 heredoc to read it.

## Completion

Report:

- The root-cause hypothesis and its confidence.
- Every candidate: id, title, approach, risk level, file count.
- Which is recommended, and why it beat the others.
- Any kernel risk flagged in Step 3.

## Reading the Candidates

The `approach` field is the one to read first:

- `root_cause_fix` — addresses the underlying defect.
- `mitigation` — guards or works around it. Legitimate when a root-cause fix is
  too risky, but it must be labelled as such in the eventual PR.

Ranking prefers root-cause fixes, then penalises file count, risk, and kernel
involvement. A mitigation ranked first means the root-cause option was assessed
as materially riskier.

## When the plan looks thin

Symptoms and what they mean:

| Symptom | Meaning |
|---|---|
| one candidate, `root_cause: unknown` | the model had nothing to work with; treat as an investigation prompt |
| `modification_points` are docs or changelogs | the location plan matched generic keywords; re-run `gh-locate` with better seeds |
| `confidence: weak` on the root cause | the hypothesis is a guess; `gh-implement` will likely fail its quality gate |

In all three cases, going back to `gh-locate` is cheaper than implementing a
plan built on nothing.
