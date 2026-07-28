# Phase 1: Collect

**Phase name**: `collect`  **Phase number**: 1  **Timeout**: 2400s
**Skipped unless** `MODE=full`.

## Objective

1. Scan the target repositories for open issues and PR evidence.
2. Enrich a stratified sample with full discussion threads.
3. Report coverage honestly, including pagination truncation.

## Before You Start

This hits the GitHub API hard. Tell the user what it will cost:

```
Fresh scan of {{REPOS}}, {{MONTHS}}-month window.
Expect 5-20 minutes and several thousand API calls.
Existing data will be overwritten unless --merge is passed.
```

## Execution

Single bash call.

```bash
PHASE_LOG="${LOGS_DIR}/phase_1_collect.log"

{
set -uo pipefail

echo "[$(date +%T)] === Phase 1/3: collect — STARTING ==="

# ── Step 1: Scan ───────────────────────────────────────────────────────────
# --repo is repeatable. With none given the engine uses the active whitelist
# from modules/phase0/config/repositories.yaml.
echo "[$(date +%T)] [Step 1] Scanning repositories..."
T_START=$(date +%s)

"$GH_BIN" scan \
    --output "$GH_PROJECT_ROOT" \
    --months {{MONTHS}} \
    {{REPO_FLAGS}} \
    | tee "${LOGS_DIR}/scan_manifest.json"

SCAN_RC=${PIPESTATUS[0]}
T_END=$(date +%s)
echo "[$(date +%T)] [Step 1] Scan finished in $(( T_END - T_START ))s (rc=$SCAN_RC)"

# rc=2 means the scan completed but at least one repo failed. Keep going and
# report it; rc=1 or other is a hard failure.
if [ "$SCAN_RC" -ne 0 ] && [ "$SCAN_RC" -ne 2 ]; then
    echo "[$(date +%T)] === Phase 1/3: collect — FAILED: scan exited $SCAN_RC ==="
    exit 1
fi

# ── Step 2: Truncation and coverage ────────────────────────────────────────
echo "[$(date +%T)] [Step 2] Coverage report..."
"$GH_PY" - <<'PYEOF'
import json, os, sys
path = os.path.join(os.environ["GH_PROJECT_ROOT"], "artifacts", "scan-manifest.json")
try:
    m = json.load(open(path))
except Exception as e:
    print(f"  could not read manifest: {e}"); sys.exit(0)

totals = m.get("totals", {})
print(f"  complete      : {m.get('complete')}")
print(f"  issues        : {totals.get('issues', 0)}")
print(f"  accepted      : {totals.get('accepted', 0)}")
print(f"  deferred      : {totals.get('deferred', 0)}")
print(f"  dropped       : {totals.get('dropped', 0)}")

for repo, state in (m.get("repositories") or {}).items():
    if not state.get("complete"):
        print(f"  [FAILED] {repo}: {state.get('error', 'unknown')}")
        continue
    hit = [k for k, v in (state.get("truncated") or {}).items() if v]
    if hit:
        print(f"  [TRUNCATED] {repo}: {', '.join(hit)} hit the page cap "
              f"-- coverage is partial")
PYEOF

# ── Step 3: Enrich discussions ─────────────────────────────────────────────
echo "[$(date +%T)] [Step 3] Enriching a stratified discussion sample..."
"$GH_BIN" enrich-discussions --output "$GH_PROJECT_ROOT" || {
    echo "  Enrichment reported failures; analysis will use what landed."
}

echo "[$(date +%T)] === Phase 1/3: collect — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

`{{REPO_FLAGS}}` is empty for the default whitelist, or `--repo owner/name`
repeated once per requested repository.

## Completion

Report issue counts by decision, plus any repository that failed or truncated.

State the truncation explicitly. "1,200 issues scanned" reads as complete
coverage when the real story is "1,200 of an unknown larger number, because
three repos hit the page cap".

## Notes

- The engine caches by ETag, so a re-scan shortly after is much cheaper.
- `--merge` folds in previously scanned repos instead of replacing them.
- Classic PATs get 403 from the ROCm org. Fine-grained tokens work.
