# Phase 1: Locate

**Phase name**: `locate`  **Phase number**: 1  **Timeout**: 1800s

## Objective

1. Get the source: shallow + sparse clone, or an existing checkout.
2. Rank candidate files against the issue's symbols and keywords.
3. Emit a validated `location-plan.v1`.

## Before You Start

Cloning a large repository is the slowest step in the whole pipeline. Say so:

```
Cloning <repo> (shallow, sparse). First clone of a large repo such as
pytorch or vllm can take several minutes. Cached checkouts are reused.
```

## Execution

```bash
PHASE_LOG="${LOGS_DIR}/phase_1_locate.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase locate

{
set -uo pipefail
echo "[$(date +%T)] === Phase 1/2: locate — STARTING ==="

# ── Step 1: Clone and rank ─────────────────────────────────────────────────
echo "[$(date +%T)] [Step 1] Locating candidate code..."
T_START=$(date +%s)

"$GH_BIN" locate \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    {{CHECKOUT_FLAG}} \
    {{NO_CLONE_FLAG}} \
    {{COMMIT_FLAG}} \
    > "${LOGS_DIR}/locate_output.json"

LOCATE_RC=$?
T_END=$(date +%s)
echo "[$(date +%T)] [Step 1] Finished in $(( T_END - T_START ))s (rc=$LOCATE_RC)"

if [ "$LOCATE_RC" -ne 0 ]; then
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase locate --reason "locate exited $LOCATE_RC"
    echo "[$(date +%T)] === Phase 1/2: locate — FAILED: exit $LOCATE_RC ==="
    exit 1
fi

# ── Step 2: Record the contract ────────────────────────────────────────────
# The engine writes to artifacts/location-plans/<task>.json and overwrites on
# every run; recording copies it into the run dir so retries keep their history.
echo "[$(date +%T)] [Step 2] Recording location-plan.v1..."
PLAN="${GH_PROJECT_ROOT}/artifacts/location-plans/{{TASK_ID}}.json"
[ -f "$PLAN" ] || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase locate --reason "no location plan at $PLAN"
    echo "[$(date +%T)] === Phase 1/2: locate — FAILED: no artifact ==="
    exit 1
}

python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract location-plan.v1 \
    --file "$PLAN" --skill gh-locate || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase locate --reason "location plan failed validation"
    echo "[$(date +%T)] === Phase 1/2: locate — FAILED: invalid contract ==="
    exit 1
}

# ── Step 3: Summarize ──────────────────────────────────────────────────────
echo "[$(date +%T)] [Step 3] Location plan:"
python3 "$SCRIPTS_DIR/summarize.py" --file "$RUN_DIR/handoffs/location-plan.v1.json"

CANDIDATES="$("$GH_PY" -c "
import json
d = json.load(open('$RUN_DIR/handoffs/location-plan.v1.json'))
print(len(d.get('candidate_locations') or []))
")"

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase locate --metric "$CANDIDATES candidates"
echo "[$(date +%T)] === Phase 1/2: locate — DONE ($CANDIDATES candidates) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

`{{COMMIT_FLAG}}` is `--commit <sha>` when the user pinned a revision, else
empty.

## Completion

Report clone status, candidate count, top candidate paths, and the uncertainty
level.

**Say plainly what this ranking is.** Candidates come from filename and content
substring matching weighted by symbol hits. There is no AST parse, no call
graph, and no cross-language binding resolution. A `CHANGELOG.md` at the top of
the list means the keywords were generic, not that the changelog is the bug.

## Interpreting the result

| Signal | Meaning | Action |
|---|---|---|
| `clone_status: cached` | reused an existing checkout | May be a stale revision. Pass `--commit` if the issue is version-specific |
| `clone_status: reserved` | no checkout available | Nothing was ranked. Allow cloning or supply a path |
| `uncertainty.level: high` | no confident candidates | Surface `clarifications_needed` to the user before continuing |
| `confidence: weak` | keyword hits only, no symbol hits | The fix plan will be correspondingly speculative |
| 0 candidates | keywords too narrow, or wrong revision | Check the commit matches the issue's version |

If `clarifications_needed` is non-empty, present those questions to the user
now. The design intends a clarification loop here; the engine surfaces the
questions but does not ask them, so the skill must.
