# Phase 1: Draft

**Phase name**: `draft`  **Phase number**: 1  **Timeout**: 600s

## Objective

1. Judge completeness from the validation evidence.
2. Produce the PR title, body, and risk notes.
3. Verify the disclosure survived, and that no claim outruns the evidence.

## Execution — Step 1: Generate

```bash
PHASE_LOG="${LOGS_DIR}/phase_1_draft.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase draft

{
set -uo pipefail
echo "[$(date +%T)] === Phase 1/2: draft — STARTING ==="

echo "[$(date +%T)] [Step 1] Generating the solution report..."
"$GH_BIN" report \
    --output "$GH_PROJECT_ROOT" \
    --task-id "{{TASK_ID}}" \
    --validation-report "$VALIDATION" \
    > "${LOGS_DIR}/report_output.json"

SOLUTION="${GH_PROJECT_ROOT}/artifacts/solution-reports/{{TASK_ID}}.json"
[ -f "$SOLUTION" ] || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase draft --reason "no solution report produced"
    echo "[$(date +%T)] === Phase 1/2: draft — FAILED: no artifact ==="
    exit 1
}

python3 "$SCRIPTS_DIR/run_state.py" record \
    --run-dir "$RUN_DIR" --contract solution-report.v1 \
    --file "$SOLUTION" --skill gh-publish || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase draft --reason "solution report failed validation"
    exit 1
}

python3 "$SCRIPTS_DIR/summarize.py" --file "$RUN_DIR/handoffs/solution-report.v1.json"
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 2: Show the PR exactly as it would appear

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 2] PR draft..."

"$GH_PY" - <<'PYEOF'
import json, os
sol = json.load(open(os.environ["RUN_DIR"] + "/handoffs/solution-report.v1.json"))
pr = sol.get("pr_draft") or {}
print()
print("  " + "=" * 72)
print(f"  TITLE: {pr.get('title')}")
print("  " + "=" * 72)
for line in (pr.get("body_markdown") or "").splitlines():
    print(f"  {line}")
print("  " + "=" * 72)

risk = pr.get("risk_notes") or {}
print()
print(f"  scope    : {risk.get('scope')}")
print(f"  impact   : {risk.get('potential_impact')}")
for gap in risk.get("uncovered_scenarios") or []:
    print(f"  uncovered: {gap}")
PYEOF
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 3: Check the claims

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 3] Disclosure and claim check..."

python3 "$SCRIPTS_DIR/check_disclosure.py" \
    --solution-report "$RUN_DIR/handoffs/solution-report.v1.json" \
    --fix-confirmed "$FIX_CONFIRMED"
CHECK_RC=$?

if [ "$CHECK_RC" -ne 0 ]; then
    echo ""
    echo "  The draft has blocking issues. Fix the body before publishing:"
    echo "    - restore the AI disclosure if it is missing"
    echo "    - reword any claim the validation evidence does not support"
    echo "  See references/PR_STYLE.md for the wording to use at each"
    echo "  fix_confirmed level."
fi

# Compliance state the engine reports; several items are applied at commit time.
"$GH_PY" - <<'PYEOF'
import json, os
sol = json.load(open(os.environ["RUN_DIR"] + "/handoffs/solution-report.v1.json"))
comp = sol.get("contribution_compliance") or {}
print()
print("  Contribution compliance:")
print(f"    CONTRIBUTING read : {comp.get('contributing_read')}")
print(f"    DCO sign-off      : {comp.get('dco_signoff')} (applied at commit time)")
print(f"    commit format     : {comp.get('commit_format')}")
print(f"    PR template filled: {comp.get('pr_template_filled')}")
for item in comp.get("checklist") or []:
    print(f"      - {item}")
PYEOF

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase draft --metric "draft ready (checks rc=$CHECK_RC)"
echo "[$(date +%T)] === Phase 1/2: draft — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Show the full PR title and body verbatim — not a summary of it. The user is
approving this exact text.

Then report:

- The completeness verdict and why.
- Any blocking issue from the claim check.
- Any style tells worth editing, marked non-blocking.
- What the compliance checklist still needs.

## Editing the draft

If the user wants changes, edit the body and re-run the check. Two rules bound
what may be edited:

- **The disclosure stays.** Removing AI tells and removing the disclosure are
  different operations. Only the first is style editing.
- **Claims stay within the evidence.** With `fix_confirmed: null`, the body says
  the change is unverified on hardware. That sentence is not a style choice.

Everything else — tone, structure, length, ordering — is fair game, and
`references/PR_STYLE.md` describes what to aim for.

## Stopping here

`MODE=draft` ends at this phase, which is a complete and useful outcome: the
solution report holds the PR text, the risk notes, and the compliance checklist.
The user can paste it into GitHub themselves, or run Phase 2 later.

For `MODE=patch-only`, export the patch instead of publishing:

```bash
git -C "$CHECKOUT" format-patch "$SNAPSHOT_REF" --stdout > "$RUN_DIR/{{TASK_ID}}.patch"
echo "Patch: $RUN_DIR/{{TASK_ID}}.patch"
```
