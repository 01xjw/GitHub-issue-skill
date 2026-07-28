# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 300s

## Objective

1. Detect the GPU and record its architecture.
2. Read the change set and decide independently whether GPU evaluation is
   needed.
3. Confirm there is actually something to validate.

## Execution

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-validate"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check || exit 1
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

# ── Step 1: Hardware ───────────────────────────────────────────────────────
echo "[$(date +%T)] [Step 1] GPU detection..."
GPU_ARCH=""
if [ -e /dev/kfd ]; then
    GPU_ARCH="$(rocminfo 2>/dev/null | awk '/Name:.*gfx/{print $2; exit}')"
    GPU_COUNT="$(ls /sys/class/kfd/kfd/topology/nodes 2>/dev/null | wc -l)"
    echo "  ROCm device present: ${GPU_ARCH:-unknown arch}, ${GPU_COUNT} topology nodes"
    command -v rocm-smi >/dev/null 2>&1 && rocm-smi --showproductname 2>/dev/null | sed 's/^/    /'
elif command -v nvidia-smi >/dev/null 2>&1; then
    echo "  NVIDIA device present. Useful as a reference, not as the ROCm target."
else
    echo "  No GPU. Evaluation will be reserved and the verdict will be null."
fi

# ── Step 2: The change set ─────────────────────────────────────────────────
echo "[$(date +%T)] [Step 2] Reading the change set..."
CHANGE_SET="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" --contract change-set.v1)" || {
    echo "  change-set.v1 is missing. Run gh-implement first."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no change set ==="
    exit 1
}
python3 "$SCRIPTS_DIR/summarize.py" --file "$CHANGE_SET"

# ── Step 3: Is there anything to validate? ─────────────────────────────────
echo "[$(date +%T)] [Step 3] Independent trigger assessment..."
"$GH_PY" - <<PYEOF
import json, sys

cs = json.load(open("$CHANGE_SET"))
edits = cs.get("edits") or []
applied = [e for e in edits if e.get("status") == "applied" or e.get("diff")]
execution = cs.get("execution") or {}

print(f"  edits         : {len(edits)} planned, {len(applied)} with content")
print(f"  execution     : {execution.get('status')}")
print(f"  quality gate  : {(cs.get('quality_gate') or {}).get('passed')}")

if not applied:
    print()
    print("  Nothing was actually changed: no edit carries a diff.")
    print("  There is no fix to validate. Return to gh-implement.")
    sys.exit(4)

# Decide the trigger from the change itself, not from what the implementer said.
kernel_ext = (".cu", ".cuh", ".hip")
reasons = []
for e in edits:
    path = str(e.get("path", ""))
    low = path.casefold()
    if low.endswith(kernel_ext) or "csrc/" in low or "kernel" in low:
        reasons.append(f"kernel or native path: {path}")
    if e.get("hazards"):
        reasons.append(f"declared hazards on {path}")
if (cs.get("build") or {}).get("required"):
    reasons.append("native build required")
if ((cs.get("tests") or {}).get("cpu_gpu_split") or {}).get("gpu"):
    reasons.append("test selection includes GPU cases")

if reasons:
    print("  GPU evaluation TRIGGERED:")
    for r in dict.fromkeys(reasons):
        print(f"    - {r}")
else:
    print("  GPU evaluation not triggered by the diff.")
    print("  If the issue itself is about precision, performance, model loading,")
    print("  or inference correctness, trigger it anyway -- the file extensions")
    print("  do not capture those cases.")
PYEOF

TRIGGER_RC=$?
if [ "$TRIGGER_RC" -eq 4 ]; then
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: nothing to validate ==="
    exit 1
fi

# ── Step 4: Independent test-integrity read ────────────────────────────────
# gh-implement runs this too. Repeating it here is the point: the evaluator
# does not inherit the implementer's conclusions.
echo "[$(date +%T)] [Step 4] Independent test-diff review..."
CHECKOUT="$("$GH_PY" -c "
import json
print(json.load(open('$RUN_DIR/config.json')).get('checkout', ''))
")"
SNAPSHOT_REF="$("$GH_PY" -c "
import json
print(json.load(open('$RUN_DIR/config.json')).get('snapshot_ref', ''))
")"
if [ -n "$CHECKOUT" ] && [ -n "$SNAPSHOT_REF" ] && [ -d "$CHECKOUT" ]; then
    git -C "$CHECKOUT" --no-pager diff "$SNAPSHOT_REF" -- '*test*' | head -200
    echo "  (reviewing test changes independently of gh-implement's report)"
else
    echo "  No checkout or snapshot recorded; skipping the diff review."
fi

echo "[$(date +%T)] === Phase 0/2: preflight — DONE (gpu=${GPU_ARCH:-none}) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the GPU architecture, what the change set contains, whether GPU
evaluation is triggered and why, and anything the independent test-diff review
turned up.

State the expected verdict ceiling up front: with no GPU, the best achievable
outcome is `null`. The user should know that before spending time.

## Trigger Judgement

The engine triggers on file extensions and declared hazards. That misses cases
where the *issue* is numerical or performance-related but the fix is pure
Python — a scheduling change in vLLM, for example, can absolutely alter
inference output.

Read the original issue type and description from the intake, and if the issue
is about precision, performance, model loading, or inference correctness,
trigger GPU evaluation regardless of what the extensions say.

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `no change set` | `gh-implement` has not run | Run it for this task |
| `nothing to validate` | every edit has `diff: null` | The patch was never generated; return to `gh-implement` |
| no GPU | no ROCm device | Use `cpu-only`, or accept a `null` verdict |
