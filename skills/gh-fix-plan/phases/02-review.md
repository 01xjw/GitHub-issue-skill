# Phase 2: Review

**Phase name**: `review`  **Phase number**: 2  **Timeout**: 120s
**Skipped when** `MODE=plan-only`.

## Objective

1. Present candidates so the trade-off is visible, not just the ranking.
2. Let the user choose which one `gh-implement` will build.
3. Record the choice in the run configuration.

## Execution — Step 1: Present

```bash
PHASE_LOG="${LOGS_DIR}/phase_2_review.log"

{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: review — STARTING ==="
echo "[$(date +%T)] [Step 1] Candidate comparison..."

"$GH_PY" - <<'PYEOF'
import json, os

plan = json.load(open(os.environ["RUN_DIR"] + "/handoffs/implementation-plan.v1.json"))
root = plan.get("root_cause", {}) or {}
recommended = plan.get("recommended")

print()
print(f"  Root cause : {root.get('hypothesis', 'unknown')}")
print(f"  Confidence : {root.get('confidence', '?')}")
print(f"  Evidence   : {len(root.get('evidence_refs') or [])} references")
print()
print(f"  {'':2} {'id':<8} {'approach':<16} {'risk':<7} {'files':>5}  title")
print("  " + "-" * 82)

for cand in plan.get("candidate_solutions", []) or []:
    mark = "->" if cand.get("id") == recommended else "  "
    est = cand.get("estimated_change", {}) or {}
    risk = (cand.get("risk", {}) or {}).get("level", "?")
    title = cand.get("title", "")
    title = title if len(title) <= 34 else title[:33] + "\u2026"
    print(f"  {mark} {cand.get('id', ''):<8} {cand.get('approach', ''):<16} "
          f"{risk:<7} {est.get('file_count', '?'):>5}  {title}")

print()
for cand in plan.get("candidate_solutions", []) or []:
    print(f"  [{cand.get('id')}] {cand.get('title')}")
    print(f"      {cand.get('summary', '')}")
    for reason in ((cand.get("risk", {}) or {}).get("reasons") or [])[:3]:
        print(f"      risk: {reason}")
    val = cand.get("validation", {}) or {}
    methods = ", ".join(val.get("method") or []) or "none stated"
    print(f"      verify: {methods} (gpu_required={val.get('gpu_required')})")
    nv = cand.get("nv_reference")
    if nv:
        print(f"      NV reference: {nv.get('gap_summary', '')[:70]}")
        print(f"      evidence strength: {nv.get('evidence_strength')}")
    print()
PYEOF
} 2>&1 | tee -a "$PHASE_LOG"
```

**Stop here and ask.** Present the comparison as plain text and ask which
candidate to implement. Include a `None of these` option — if every candidate is
weak, going back to `gh-locate` beats building the least bad one.

When you present, add one line per candidate saying what would make it the right
choice. For example:

- `cand-1` root-cause fix, high risk, 4 files — right if the reproduction is
  solid and you want the real fix.
- `cand-2` mitigation, low risk, 1 file — right if you need the symptom gone
  now and can disclose it as a workaround.

## Execution — Step 2: Record the choice

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 2] Recording the chosen candidate..."

python3 "$SCRIPTS_DIR/run_state.py" init \
    --task-id "{{TASK_ID}}" --run-dir "$RUN_DIR" \
    --set "chosen_candidate={{CHOSEN_CANDIDATE}}" \
    --set "chosen_at=$(date -Iseconds)" >/dev/null

echo "  chosen: {{CHOSEN_CANDIDATE}}"
python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase review --metric "chose {{CHOSEN_CANDIDATE}}"
echo "[$(date +%T)] === Phase 2/2: review — DONE ({{CHOSEN_CANDIDATE}}) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

Note that `run_state.py init` on an existing directory only adds config keys; it
never overwrites `config.json`, `progress.json`, or `state.json`.

## Completion

Print exactly this handoff block:

```
Plan ready: <n> candidates
Chosen:     <candidate_id> (<approach>, risk <level>, <n> files)
Root cause: <hypothesis> (confidence <level>)
Run dir:    <run_dir>

Next:
  Use gh-implement for task <task_id> in run dir <run_dir>.
```

## If the user rejects every candidate

Do not force a choice. Say what would help, based on what was weak:

- Location was weak -> re-run `gh-locate` with better symbols or the right
  commit.
- Reproduction never ran -> re-run `gh-locate` with `MODE=execute`; a confirmed
  failure narrows the plan considerably.
- The issue is genuinely hard -> record that. A `hard` issue reaching this stage
  means the Phase 0 difficulty estimate was wrong, which is useful signal in its
  own right.

## Note on the recommendation

The engine's ranking is deterministic: root-cause approaches get a bonus, then
file count, risk level, and kernel involvement subtract. It reflects change size
and risk — not whether the fix is correct. Correctness is `gh-validate`'s job,
and it needs the change to exist first.
