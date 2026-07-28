# Runtime Configuration — gh-validate

Read this after Round 1 answers and before executing any phase.

---

## Required Variables

| Variable | Default | Source |
|----------|---------|--------|
| `TASK_ID` | (required) | Intake Q1 |
| `RUN_DIR` | discovered | Intake Q1, or newest `gh_fix_<task>_*` in CWD |
| `RUN_DIR_FLAG` | `""` | `--run-dir <path>` when the user named one |
| `MODE` | `plan` | Intake Q2 |
| `DTYPE` | from the change set | Intake Q3; drives tolerance selection |
| `DTYPE_FLAG` | `""` | `--dtype <value>` when `DTYPE` is known |
| `REPEATS` | `10` | Intake Q4; runs per side for the performance statistic |
| `WARMUP` | `3` | discarded iterations before timing |
| `PERF_THRESHOLD` | `5` | percent slowdown that counts as a regression |
| `CHECKOUT` | from `location-plan.v1` | `source_ref.checkout` |
| `SNAPSHOT_REF` | from run config | pre-fix revision, for the baseline |
| `GPU_ARCH` | detected | `rocminfo` in preflight |
| `BACKEND` | `docker` | execution backend for GPU runs |
| `TIMEOUT` | `3600` | per-side wall clock, seconds |
| `SKILL_DIR` | `${HOME}/.claude/skills/gh-validate` | fixed installed path |
| `SCRIPTS_DIR` | `{{SKILL_DIR}}/scripts` | derived |
| `GH_PROJECT_ROOT` | auto-detected | `gh_env.py --print root` |
| `GH_BIN` | auto-detected | `gh_env.py --print bin` |
| `GH_PY` | auto-detected | `gh_env.py --print python` |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |
| `DEMO_MODE` | `1` | Intake Q5 |

---

## Bootstrap

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-validate"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check || {
    echo "Preflight failed. Fix the FAIL items above."
    exit 1
}

GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
PROGRESS_FILE="${RUN_DIR}/progress.json"
mkdir -p "$LOGS_DIR"
export RUN_DIR LOGS_DIR

echo "Task    : {{TASK_ID}}"
echo "Run dir : $RUN_DIR"
```

---

## Phase Map

| Mode | Phases executed |
|------|----------------|
| `plan` | 0 -> 1 (dry) -> 2 (dry) |
| `execute` | 0 -> 1 (armed) -> 2 (armed) |
| `cpu-only` | 0 -> 2 (numerical checks against a CPU reference) |

`cpu-only` skips the baseline phase because there is no GPU timing to compare.

---

## Working Directory

Every engine command takes `--output "$GH_PROJECT_ROOT"`.

---

## GPU Detection

```bash
if [ -e /dev/kfd ]; then
    GPU_ARCH="$(rocminfo 2>/dev/null | awk '/Name:.*gfx/{print $2; exit}')"
    GPU_COUNT="$(ls /sys/class/kfd/kfd/topology/nodes 2>/dev/null | wc -l)"
    echo "ROCm GPU: ${GPU_ARCH:-unknown} (${GPU_COUNT} topology nodes)"
else
    echo "No ROCm device. GPU evaluation will be reserved."
fi
```

No GPU is not a failure. It produces `gpu_eval.status = reserved` and
`verdict.fix_confirmed = null`, which is the honest result.

---

## Baseline Strategy

The comparison needs two runs of the same thing under the same conditions.

```bash
# Baseline: the tree as it was before the fix.
git -C "$CHECKOUT" stash push -u -m "gh-validate-fixed"
git -C "$CHECKOUT" checkout "$SNAPSHOT_REF"
#   ... run baseline ...
git -C "$CHECKOUT" checkout -
git -C "$CHECKOUT" stash pop
```

Always restore the fixed state afterwards, including on failure. A run that
leaves the tree on the baseline revision silently invalidates everything after
it. Use a trap:

```bash
trap 'git -C "$CHECKOUT" checkout - 2>/dev/null; \
      git -C "$CHECKOUT" stash pop 2>/dev/null' EXIT
```

---

## Tolerance

Defaults come from the dtype. See
[`references/TOLERANCE.md`](references/TOLERANCE.md) for why the default is
often wrong — reduction length, operator class, and quantization all move it.

`tolerance.source: heuristic` in the report means a default was used, not a
value chosen for this operator. Say so when reporting.

---

## Demo Mode

When `DEMO_MODE=1`, pause after each numbered step with a one-line summary and
`Continue` / `Abort`. When `0`, run straight through.

---

## Execution Rules

1. Phases run in order. Phase 2 needs Phase 1's baseline for any comparison.
2. One bash call per phase, wrapped in `{ ... } 2>&1 | tee -a "$PHASE_LOG"`.
   - Phase 0: timeout 300s
   - Phase 1: timeout 3600s
   - Phase 2: timeout 3600s
3. Never set `fix_confirmed: true` without target-environment evidence.
4. Baseline and fixed runs must share input, dtype, shape, container, and GPU.
5. Restore the fixed tree state after the baseline, including on failure.
6. Record `validation-report.v1` through `run_state.py record`.
7. On failure: `run_state.py phase-fail`, print the log path, stop.

---

## Bundled Scripts

```
scripts/gh_env.py            -- engine discovery + preflight        (shared)
scripts/run_state.py         -- run dir, progress, contract state   (shared)
scripts/validate_handoff.py  -- schema validation                   (shared)
scripts/summarize.py         -- artifact digests                    (shared)
references/TOLERANCE.md      -- choosing tolerances that mean something
```

If a script is missing:

```
ERROR: Required script missing: {{SCRIPTS_DIR}}/<name>.py
The skill installation is incomplete. Re-run install.sh.
```
