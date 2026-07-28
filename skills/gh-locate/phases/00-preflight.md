# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 180s

## Objective

1. Resolve the engine and attach to the run directory.
2. Load `intake.v1` and confirm it is the task the user meant.
3. Check the backend can do what the mode asks for.

## Execution

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-locate"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check || exit 1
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

# ── Step 1: Locate the upstream contract ───────────────────────────────────
echo "[$(date +%T)] [Step 1] Resolving intake.v1..."
INTAKE="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" --contract intake.v1)" || {
    echo "  intake.v1 is not available for {{TASK_ID}}."
    echo "  Run gh-screen first, or pass --input <path> to an existing handoff."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no intake.v1 ==="
    exit 1
}
echo "  intake: $INTAKE"

# ── Step 2: Show what we are about to work on ──────────────────────────────
echo "[$(date +%T)] [Step 2] Task summary..."
python3 "$SCRIPTS_DIR/summarize.py" --file "$INTAKE"

# ── Step 3: Backend readiness for the requested mode ───────────────────────
echo "[$(date +%T)] [Step 3] Backend check for MODE={{MODE}}, BACKEND={{BACKEND}}..."
if [ "{{MODE}}" = "execute" ]; then
    case "{{BACKEND}}" in
      docker)
        docker info >/dev/null 2>&1 || {
            echo "  Docker daemon unreachable. Start it, or choose another backend."
            echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: docker unavailable ==="
            exit 1
        }
        echo "  Docker reachable."
        ;;
      local)
        echo "  WARNING: the local backend runs cloned repository code directly"
        echo "           on this host, with this shell's environment."
        ;;
      ssh|oneclick)
        echo "  Remote backend selected; the engine will report 'reserved' if"
        echo "  the PHASE1_* credentials are not exported."
        ;;
    esac

    # Armed runs expose the ambient environment to third-party code.
    python3 "$SCRIPTS_DIR/gh_env.py" --check --json \
        | "$GH_PY" -c "
import json, sys
checks = json.load(sys.stdin)['checks']
hygiene = next((c for c in checks if c['name'] == 'secret-hygiene'), None)
if hygiene and hygiene['state'] != 'OK':
    print('  SECRET WARNING: ' + hygiene['detail'])
    print('  ' + hygiene['remedy'])
"
else
    echo "  Dry run: nothing will be executed."
fi

echo "[$(date +%T)] === Phase 0/2: preflight — DONE ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the issue, problem type, GPU requirement, and repro readiness from the
intake summary, plus the resolved run directory.

Ask the user to confirm this is the intended task before Phase 1 clones
anything. A wrong task id here wastes a long clone.

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `no intake.v1` | `gh-screen` has not run for this task | Run `gh-screen`, or pass an existing handoff path |
| `docker unavailable` | daemon down | Start Docker, or re-run with `MODE=plan` |
| wrong task in summary | picked up the newest run dir | Re-run with an explicit `--run-dir` |
