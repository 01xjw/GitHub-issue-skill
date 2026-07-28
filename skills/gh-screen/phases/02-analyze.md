# Phase 2: Analyze

**Phase name**: `analyze`  **Phase number**: 2  **Timeout**: 900s
**Skipped when** `MODE=select-only`.

## Objective

1. Classify enriched discussions and build the `screening-record.v1` set.
2. Import everything into the SQLite store the selection phase queries.
3. Report the classification distribution, with its known error rate attached.

## Execution

Single bash call.

```bash
PHASE_LOG="${LOGS_DIR}/phase_2_analyze.log"

{
set -uo pipefail

echo "[$(date +%T)] === Phase 2/3: analyze — STARTING ==="

# ── Step 1: Discussion analysis (only meaningful after a fresh scan) ───────
if [ "{{MODE}}" = "full" ]; then
    echo "[$(date +%T)] [Step 1] Analyzing discussions and building contracts..."
    "$GH_BIN" analyze-discussions --output "$GH_PROJECT_ROOT" || {
        echo "[$(date +%T)] === Phase 2/3: analyze — FAILED: analyze-discussions ==="
        exit 1
    }
else
    echo "[$(date +%T)] [Step 1] Reusing existing analysis (MODE={{MODE}})."
fi

# ── Step 2: Build the store ────────────────────────────────────────────────
# Idempotent: safe to re-run, and the only way the selection phase sees new data.
echo "[$(date +%T)] [Step 2] Importing artifacts into SQLite..."
"$GH_BIN" build-store --output "$GH_PROJECT_ROOT" || {
    echo "[$(date +%T)] === Phase 2/3: analyze — FAILED: build-store ==="
    exit 1
}

# ── Step 3: Distribution ───────────────────────────────────────────────────
echo "[$(date +%T)] [Step 3] Classification distribution..."
"$GH_PY" - <<PYEOF
import sqlite3
c = sqlite3.connect("$DB_PATH")
c.row_factory = sqlite3.Row

rows = c.execute("""
    SELECT decision, difficulty, COUNT(*) AS n
    FROM screening_records GROUP BY decision, difficulty
    ORDER BY decision, difficulty
""").fetchall()
print(f"  {'decision':<12} {'difficulty':<12} {'count':>7}")
print("  " + "-" * 33)
for r in rows:
    print(f"  {r['decision']:<12} {r['difficulty'] or '?':<12} {r['n']:>7}")

total = c.execute("SELECT COUNT(*) FROM screening_records").fetchone()[0]
accepted = c.execute(
    "SELECT COUNT(*) FROM screening_records WHERE decision='accepted'"
).fetchone()[0]
available = c.execute(
    "SELECT COUNT(*) FROM screening_records "
    "WHERE decision='accepted' AND review_status='candidate'"
).fetchone()[0]
print()
print(f"  total {total}, accepted {accepted}, still unselected {available}")

types = c.execute("""
    SELECT issue_type, COUNT(*) AS n FROM screening_records
    WHERE decision != 'dropped' GROUP BY issue_type ORDER BY n DESC
""").fetchall()
print("  types (non-dropped): " + ", ".join(f"{r['issue_type']}={r['n']}" for r in types))
PYEOF

echo ""
echo "  Accuracy caveat: on this project's own 89-issue review sample, 42"
echo "  auto-labels needed correction. Treat the table as triage, not truth."

echo "[$(date +%T)] === Phase 2/3: analyze — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the decision/difficulty distribution and how many accepted candidates
remain unselected. That last number is what Phase 3 has to work with.

## Interpretation

Two patterns show up in this data and both matter when you present results:

- **`feature_new` is almost never detected.** The release-notes comparison is
  weak, so a near-zero count means "not detected", not "does not exist".
- **A large `deferred` pool is expected.** Only `easy` plus a score above the
  threshold auto-accepts. Medium issues are parked, not rejected, and can be
  escalated deliberately.

If the user wants a different bar, re-run selection with `--difficulty medium`
rather than editing the gate. The gate is conservative on purpose.
