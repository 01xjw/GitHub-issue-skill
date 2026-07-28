# Runtime Configuration — gh-locate

Read this after Round 1 answers and before executing any phase.

---

## Required Variables

| Variable | Default | Source |
|----------|---------|--------|
| `TASK_ID` | (required) | Intake Q1 |
| `RUN_DIR` | discovered | Intake Q1, or newest `gh_fix_<task>_*` in CWD |
| `MODE` | `plan` | Intake Q2 |
| `EXECUTE_FLAG` | `""` | `--execute` when `MODE=execute` |
| `CHECKOUT` | `""` | Intake Q3; empty means let the engine clone |
| `CHECKOUT_FLAG` | `""` | `--checkout <path>` when `CHECKOUT` is set |
| `NO_CLONE_FLAG` | `""` | `--no-clone` when the user forbids cloning |
| `COMMIT` | `""` | optional pinned revision |
| `COMMIT_FLAG` | `""` | `--commit <sha>` when `COMMIT` is set |
| `RUN_DIR_FLAG` | `""` | `--run-dir <path>` when the user named one |
| `BACKEND` | `docker` | Intake Q4; `docker`, `local`, `ssh`, `oneclick` |
| `FLAKY_REPEAT` | `1` | repetitions used to compute the repro rate |
| `TIMEOUT` | `900` | per-reproduction wall clock, seconds |
| `SKILL_DIR` | `${HOME}/.claude/skills/gh-locate` | fixed installed path |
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
SKILL_DIR="${HOME}/.claude/skills/gh-locate"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check || {
    echo "Preflight failed. Fix the FAIL items above."
    exit 1
}

GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

# Attach to the run directory gh-screen opened. Without --run-dir it picks the
# newest gh_fix_<task>_* in the current directory.
RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" \
             {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
PROGRESS_FILE="${RUN_DIR}/progress.json"
mkdir -p "$LOGS_DIR"

echo "Task     : {{TASK_ID}}"
echo "Run dir  : $RUN_DIR"
echo "Engine   : $GH_BIN"
```

`{{RUN_DIR_FLAG}}` is `--run-dir <path>` when the user named one, otherwise
empty.

---

## Phase Map

| Mode | Phases executed |
|------|----------------|
| `plan` | 0 -> 1 -> 2 (dry) |
| `execute` | 0 -> 1 -> 2 (armed) |
| `locate-only` | 0 -> 1 |

---

## Working Directory

Every engine command takes `--output "$GH_PROJECT_ROOT"`. The engine resolves
artifact paths relative to that root.

---

## Backend Selection

| Backend | GPU | When |
|---|---|---|
| `docker` | via device passthrough | default for armed runs; isolates untrusted code |
| `local` | no (CPU only) | fast, but runs cloned code directly on the host |
| `ssh` | yes | remote GPU box; needs `PHASE1_SSH_*` |
| `oneclick` | yes | Radeon Cloud; needs `PHASE1_ONECLICK_*` |

`local` is treated as CPU-only by design, so a GPU-required reproduction will
never falsely "pass" on a machine without a GPU.

If the required backend is unconfigured, the engine returns
`execution.status = reserved` with the plan intact. That is a correct outcome,
not a failure.

---

## Demo Mode

When `DEMO_MODE=1`, pause after each numbered step: print a one-line summary,
then ask `Continue` / `Abort`. When `0`, run straight through. The pause never
splits a bash block.

---

## Execution Rules

1. Phases run in order. Phase 2 needs Phase 1's plan.
2. One bash call per phase, wrapped in `{ ... } 2>&1 | tee -a "$PHASE_LOG"`.
   - Phase 0: timeout 180s
   - Phase 1: timeout 1800s (a shallow clone of pytorch or vllm is slow)
   - Phase 2: timeout 3600s when armed, 120s when dry
3. **Never arm without showing the dry-run plan first.** The user must see the
   commands before they run.
4. Before an armed run, re-check `secret-hygiene` in `gh_env.py --check`. The
   engine passes the ambient environment into reproduction subprocesses, so any
   exported token is readable by the code being run.
5. Record both contracts through `run_state.py record`. Unvalidated output does
   not move forward.
6. On failure: `run_state.py phase-fail`, print the log path, stop.

---

## Bundled Scripts

```
scripts/gh_env.py            -- engine discovery + preflight        (shared)
scripts/run_state.py         -- run dir, progress, contract state   (shared)
scripts/validate_handoff.py  -- schema validation                   (shared)
scripts/summarize.py         -- artifact digests                    (shared)
```

If a script is missing:

```
ERROR: Required script missing: {{SCRIPTS_DIR}}/<name>.py
The skill installation is incomplete. Re-run install.sh.
```
