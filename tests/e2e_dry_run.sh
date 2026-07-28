#!/usr/bin/env bash
#
# End-to-end dry run: prove the skill suite can actually drive github-agent.
#
# Walks all six stages against a synthetic checkout, recording and validating
# every handoff through the shared state layer. Nothing is pushed, no GPU is
# used, and the target repository is a throwaway git repo in a temp directory.
#
# Exercised for real:
#   - engine discovery and preflight
#   - run directory, progress, and contract state
#   - schema validation at every boundary
#   - all six engine stages: locate, fix-plan, implement, validate, report
#   - artifact summarisation
#
# Not exercised (needs credentials or hardware, reported as skipped):
#   - fresh GitHub scan, armed reproduction, GPU evaluation, PR publication
#
# Usage:
#   bash tests/e2e_dry_run.sh
#   bash tests/e2e_dry_run.sh --keep      # leave the work directory behind

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPTS="$REPO_ROOT/shared/scripts"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1

PASS=0; FAIL=0; SKIP=0
declare -a FAILURES=()

ok()   { PASS=$((PASS+1)); printf '  [ ok ] %s\n' "$1"; }
bad()  { FAIL=$((FAIL+1)); FAILURES+=("$1"); printf '  [FAIL] %s\n' "$1"; [[ -n "${2:-}" ]] && printf '         %s\n' "$2"; }
skip() { SKIP=$((SKIP+1)); printf '  [skip] %s\n' "$1"; [[ -n "${2:-}" ]] && printf '         %s\n' "$2"; }
head2() { printf '\n%s\n%s\n' "$1" "$(printf '%.0s-' $(seq 1 ${#1}))"; }

WORK="$(mktemp -d -t gh-skill-e2e-XXXXXX)"
cleanup() {
  if [[ $KEEP -eq 1 ]]; then
    printf '\nWork directory kept: %s\n' "$WORK"
  else
    rm -rf "$WORK"
  fi
}
trap cleanup EXIT

printf '\n===========================================================\n'
printf '  github-agent-skill  end-to-end dry run\n'
printf '===========================================================\n'
printf 'Work dir: %s\n' "$WORK"

# --- 1. Skill structure ----------------------------------------------------

head2 "1. Skill structure"
if python3 "$REPO_ROOT/shared/tests/validate_skill.py" --all > "$WORK/validate.log" 2>&1; then
  ok "all six skills validate ($(grep -oE 'TOTAL: [0-9]+ passed' "$WORK/validate.log" | tail -1))"
else
  bad "skill validation failed" "see $WORK/validate.log"
  tail -20 "$WORK/validate.log" | sed 's/^/         /'
fi

for skill in gh-screen gh-locate gh-fix-plan gh-implement gh-validate gh-publish; do
  [[ -f "$REPO_ROOT/skills/$skill/SKILL.md" ]] \
    && ok "$skill present" \
    || bad "$skill missing"
done

# --- 2. Engine discovery ---------------------------------------------------

head2 "2. Engine discovery"
if ! python3 "$SCRIPTS/gh_env.py" --check > "$WORK/preflight.log" 2>&1; then
  bad "engine not drivable" "see $WORK/preflight.log"
  sed 's/^/         /' "$WORK/preflight.log"
  printf '\nCannot continue without the engine.\n'
  exit 1
fi
ok "preflight reports drivable"

PROJ="$(python3 "$SCRIPTS/gh_env.py" --print root)"
BIN="$(python3 "$SCRIPTS/gh_env.py" --print bin)"
PY="$(python3 "$SCRIPTS/gh_env.py" --print python)"
ok "project root: $PROJ"
ok "engine: $(basename "$BIN")"

# --- 3. Contract registry --------------------------------------------------

head2 "3. Contract registry"
if python3 "$SCRIPTS/validate_handoff.py" --list > "$WORK/contracts.log" 2>&1; then
  ok "contract registry lists $(grep -cE '^\s+\S+\.v1' "$WORK/contracts.log") contracts"
else
  bad "contract registry unreadable"
fi

for schema in intake-handoff location-plan reproduction-report implementation-plan \
              change-set validation-report solution-report; do
  [[ -f "$PROJ/schemas/${schema}.v1.schema.json" ]] \
    && ok "schema present: ${schema}.v1" \
    || bad "schema missing: ${schema}.v1"
done

# --- 4. Fixtures -----------------------------------------------------------

head2 "4. Fixtures"

# An intake handoff produced by a real Phase 0 run. Without one there is
# nothing for the downstream stages to consume.
INTAKE="$(ls -1 "$PROJ"/artifacts/intake-handoffs/*.json 2>/dev/null | head -1)"
if [[ -z "$INTAKE" ]]; then
  skip "no intake handoff on disk" "run gh-screen once, then re-run this test"
  printf '\nCannot continue without an intake fixture.\n'
  exit 1
fi
TASK_ID="$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))['task_id'])" "$INTAKE")"
ok "intake fixture: $TASK_ID"

# Throwaway checkout with a ROCm-shaped file, so locate has something to rank.
CHECKOUT="$WORK/fake-repo"
mkdir -p "$CHECKOUT/csrc/moe" "$CHECKOUT/tests"
cat > "$CHECKOUT/csrc/moe/fused_moe.hip" <<'EOF'
extern "C" __global__ void fused_moe(float* out, const float* in) {
    int lane = threadIdx.x % 32;   // wrong on CDNA: wavefront is 64
    out[lane] = in[lane];
}
EOF
cat > "$CHECKOUT/tests/test_moe.py" <<'EOF'
def test_fused_moe():
    assert True
EOF
( cd "$CHECKOUT" && git init -q . \
  && git config user.email e2e@test.local && git config user.name "E2E Test" \
  && git add -A && git commit -qm "fixture" ) || bad "cannot create fixture repo"
ok "fixture checkout: $CHECKOUT"

# --- 5. Run state ----------------------------------------------------------

head2 "5. Run state"
cd "$WORK"
RUN_DIR="$(python3 "$SCRIPTS/run_state.py" init --task-id "$TASK_ID" --set "e2e=1")"
[[ -d "$RUN_DIR" ]] && ok "run dir created" || bad "run dir not created"

for f in config.json progress.json state.json; do
  [[ -f "$RUN_DIR/$f" ]] && ok "$f written" || bad "$f missing"
done

if python3 "$SCRIPTS/run_state.py" record --run-dir "$RUN_DIR" \
     --contract intake.v1 --file "$INTAKE" --skill gh-screen > "$WORK/rec.log" 2>&1; then
  ok "intake.v1 recorded and validated"
else
  bad "intake.v1 rejected" "$(tail -3 "$WORK/rec.log")"
fi

RESOLVED="$(python3 "$SCRIPTS/run_state.py" resolve --run-dir "$RUN_DIR" --contract intake.v1 2>/dev/null)"
[[ -f "$RESOLVED" ]] && ok "intake.v1 resolves" || bad "intake.v1 does not resolve"

# A contract nobody has produced must fail loudly, not resolve to something.
# Use a task id with no engine artifacts: for the real task, resolution step 3
# would legitimately find leftovers from an earlier bare CLI run.
UNKNOWN_DIR="$(python3 "$SCRIPTS/run_state.py" init \
                 --task-id "gh-e2e-nonexistent-$$" --run-dir "$WORK/unknown")"
if python3 "$SCRIPTS/run_state.py" resolve --run-dir "$UNKNOWN_DIR" \
     --contract solution-report.v1 >/dev/null 2>&1; then
  bad "missing contract resolved anyway"
else
  ok "missing contract fails with guidance"
fi

# And the guidance must name the skill that produces it, not just error out.
GUIDANCE="$(python3 "$SCRIPTS/run_state.py" resolve --run-dir "$UNKNOWN_DIR" \
              --contract change-set.v1 2>&1 || true)"
if grep -q "gh-implement" <<<"$GUIDANCE"; then
  ok "missing-contract error names the producing skill"
else
  bad "missing-contract error lacks guidance" "$GUIDANCE"
fi

# --- 6. Pipeline stages ----------------------------------------------------

head2 "6. Pipeline stages (dry)"

stage() {
  local name="$1" contract="$2" artifact="$3" skill="$4"; shift 4
  local log="$WORK/${name}.log"
  if ! "$@" > "$log" 2>&1; then
    bad "$name failed" "$(tail -2 "$log")"
    return 1
  fi
  if [[ ! -f "$artifact" ]]; then
    bad "$name produced no artifact" "expected $artifact"
    return 1
  fi
  if python3 "$SCRIPTS/run_state.py" record --run-dir "$RUN_DIR" \
       --contract "$contract" --file "$artifact" --skill "$skill" \
       > "$WORK/${name}-record.log" 2>&1; then
    ok "$name -> $contract validated and recorded"
  else
    bad "$name produced an invalid $contract" "$(tail -3 "$WORK/${name}-record.log")"
    return 1
  fi
  return 0
}

A="$PROJ/artifacts"

stage locate location-plan.v1 "$A/location-plans/$TASK_ID.json" gh-locate \
  "$BIN" locate --output "$PROJ" --task-id "$TASK_ID" \
    --checkout "$CHECKOUT" --no-clone

stage reproduce reproduction-report.v1 "$A/reproduction-reports/$TASK_ID.json" gh-locate \
  "$BIN" reproduce --output "$PROJ" --task-id "$TASK_ID" --backend local

# fix-plan does not resolve the location plan from the task id; the skill layer
# supplies the path. Passing it here mirrors what the phase doc does.
stage fix-plan implementation-plan.v1 "$A/implementation-plans/$TASK_ID.json" gh-fix-plan \
  "$BIN" fix-plan --output "$PROJ" --task-id "$TASK_ID" \
    --location-plan "$A/location-plans/$TASK_ID.json"

stage implement change-set.v1 "$A/change-sets/$TASK_ID.json" gh-implement \
  "$BIN" implement --output "$PROJ" --task-id "$TASK_ID" \
    --implementation-plan "$A/implementation-plans/$TASK_ID.json" \
    --location-plan "$A/location-plans/$TASK_ID.json"

stage validate validation-report.v1 "$A/validation-reports/$TASK_ID.json" gh-validate \
  "$BIN" validate --output "$PROJ" --task-id "$TASK_ID" \
    --change-set "$A/change-sets/$TASK_ID.json" --dtype bf16

stage report solution-report.v1 "$A/solution-reports/$TASK_ID.json" gh-publish \
  "$BIN" report --output "$PROJ" --task-id "$TASK_ID" \
    --validation-report "$A/validation-reports/$TASK_ID.json"

# --- 7. Skill-specific scripts ---------------------------------------------

head2 "7. Skill-specific scripts"

cat > "$WORK/weak.diff" <<'EOF'
--- a/tests/test_x.py
+++ b/tests/test_x.py
-    assert torch.allclose(a, b, rtol=1e-5)
+    assert torch.allclose(a, b, rtol=1e-1)
+@pytest.mark.skipif(is_rocm(), reason="flaky")
EOF
OUT="$(python3 "$REPO_ROOT/skills/gh-implement/scripts/check_test_integrity.py" \
        --diff "$WORK/weak.diff" 2>&1)"
if grep -q "tolerance widened" <<<"$OUT" && grep -q "skip added" <<<"$OUT"; then
  ok "check_test_integrity flags weakened tests"
else
  bad "check_test_integrity missed a weakened test"
fi

printf 'A normal fix with no test changes.\n' > "$WORK/clean.diff"
if python3 "$REPO_ROOT/skills/gh-implement/scripts/check_test_integrity.py" \
     --diff "$WORK/clean.diff" >/dev/null 2>&1; then
  ok "check_test_integrity quiet on a clean diff"
else
  bad "check_test_integrity false positive on a clean diff"
fi

printf 'This fixes the bug and was verified on real hardware with no regressions.\n' \
  > "$WORK/overclaim.md"
if python3 "$REPO_ROOT/skills/gh-publish/scripts/check_disclosure.py" \
     --body "$WORK/overclaim.md" --fix-confirmed null >/dev/null 2>&1; then
  bad "check_disclosure allowed an overstated claim"
else
  ok "check_disclosure blocks overstated claims"
fi

cat > "$WORK/honest.md" <<'EOF'
## Summary
Addresses the wavefront assumption in the fused MoE kernel.

## Validation
Unit tests pass. This change has not been verified on AMD hardware.

## Disclosure
This change was prepared with the assistance of an automated agent.
EOF
if python3 "$REPO_ROOT/skills/gh-publish/scripts/check_disclosure.py" \
     --body "$WORK/honest.md" --fix-confirmed null >/dev/null 2>&1; then
  ok "check_disclosure accepts an honest, disclosed body"
else
  bad "check_disclosure rejected an honest body"
fi

if [[ -f "$PROJ/data/phase0.db" ]]; then
  if "$PY" "$REPO_ROOT/skills/gh-screen/scripts/list_candidates.py" \
       --limit 3 > "$WORK/candidates.log" 2>&1; then
    ok "list_candidates reads the Phase 0 store"
  else
    bad "list_candidates failed" "$(tail -2 "$WORK/candidates.log")"
  fi
else
  skip "list_candidates" "no Phase 0 store at $PROJ/data/phase0.db"
fi

# --- 8. Summaries ----------------------------------------------------------

head2 "8. Artifact summaries"
if python3 "$SCRIPTS/summarize.py" --run-dir "$RUN_DIR" > "$WORK/summary.log" 2>&1; then
  RENDERED="$(grep -cE '^  (Intake handoff|Location plan|Reproduction report|Implementation plan|Change set|Validation report|Solution report)' "$WORK/summary.log")"
  ok "summarize rendered $RENDERED contract(s)"
else
  bad "summarize failed" "$(tail -3 "$WORK/summary.log")"
fi

python3 "$SCRIPTS/run_state.py" show --run-dir "$RUN_DIR" | sed 's/^/  /'

# --- 9. Not covered --------------------------------------------------------

head2 "9. Not covered by this test"
skip "fresh GitHub scan" "needs a token"
skip "armed reproduction" "needs Docker and executes third-party code"
skip "real patch application" "would modify a checkout"
skip "GPU evaluation" "needs a ROCm device"
skip "Draft PR publication" "needs a write token and would be public"

# --- summary ---------------------------------------------------------------

printf '\n===========================================================\n'
printf '  %d passed, %d failed, %d skipped\n' "$PASS" "$FAIL" "$SKIP"
printf '===========================================================\n'
if [[ $FAIL -gt 0 ]]; then
  printf 'Failures:\n'
  for item in "${FAILURES[@]}"; do printf '  - %s\n' "$item"; done
  printf '\n'
  exit 1
fi
printf 'The suite can drive github-agent end to end.\n\n'
exit 0
