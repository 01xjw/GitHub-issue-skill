# Runtime Configuration — gh-fix-plan

Read this after Round 1 answers and before executing any phase.

---

## Required Variables

| Variable | Default | Source |
|----------|---------|--------|
| `TASK_ID` | (required) | Intake Q1 |
| `RUN_DIR` | discovered | Intake Q1, or newest `gh_fix_<task>_*` in CWD |
| `RUN_DIR_FLAG` | `""` | `--run-dir <path>` when the user named one |
| `MODE` | `plan` | Intake Q2 |
| `REQUIRE_REPRO` | `1` | Intake Q3; `0` allows planning without a reproduction |
| `REPRO_FLAG` | `""` | `--reproduction-report <path>` when one was resolved |
| `CHOSEN_CANDIDATE` | (set in Phase 2) | the candidate id the user picked |
| `SKILL_DIR` | `${HOME}/.claude/skills/gh-fix-plan` | fixed installed path |
| `SCRIPTS_DIR` | `{{SKILL_DIR}}/scripts` | derived |
| `GH_PROJECT_ROOT` | auto-detected | `gh_env.py --print root` |
| `GH_BIN` | auto-detected | `gh_env.py --print bin` |
| `GH_PY` | auto-detected | `gh_env.py --print python` |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |
| `DEMO_MODE` | `1` | Intake Q4 |

---

## Bootstrap

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-fix-plan"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

# --llm adds the LLM gateway check; this skill cannot work without it.
python3 "$SCRIPTS_DIR/gh_env.py" --check --llm || {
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

echo "Task    : {{TASK_ID}}"
echo "Run dir : $RUN_DIR"
```

---

## Phase Map

| Mode | Phases executed |
|------|----------------|
| `plan` | 0 -> 1 -> 2 |
| `replan` | 0 -> 1 (with feedback) -> 2 |
| `plan-only` | 0 -> 1 |

---

## Working Directory

Every engine command takes `--output "$GH_PROJECT_ROOT"`.

---

## LLM Dependency

This is the first skill that genuinely needs a model. The engine reads its
per-agent LLM configuration and calls the gateway during `fix-plan`.

Verify before planning:

```bash
"$GH_BIN" llm-check --output "$GH_PROJECT_ROOT"           # config only
"$GH_BIN" llm-check --output "$GH_PROJECT_ROOT" --ping    # one live call per agent
```

If `llm-check` fails, stop. A `fix-plan` run without a working gateway either
errors out or falls back to template output, and template output presented as
analysis is worse than no plan.

---

## Replan Feedback

In `replan` mode, a previous `change-set.v1` carries structured failure
feedback:

```json
{"feedback": {"to_module": "plan", "failed_stage": "tests", "reason": "..."}}
```

Read it and put it in front of the user before regenerating. The engine does not
yet consume this feedback automatically, so a plain re-plan produces the same
candidates. Naming the failure explicitly, and asking the user to exclude the
failed candidate, is what makes the retry different from the first attempt.

---

## Demo Mode

When `DEMO_MODE=1`, pause after each numbered step with a one-line summary and
`Continue` / `Abort`. When `0`, run straight through.

---

## Execution Rules

1. Phases run in order.
2. One bash call per phase, wrapped in `{ ... } 2>&1 | tee -a "$PHASE_LOG"`.
   - Phase 0: timeout 180s
   - Phase 1: timeout 600s (LLM latency plus retries)
   - Phase 2: timeout 120s
3. Never modify files under the target checkout. This skill is read-only with
   respect to source code.
4. Record `implementation-plan.v1` through `run_state.py record`.
5. If `reproduction-report.v1` shows the issue was not reproduced and
   `REQUIRE_REPRO=1`, stop and say so rather than planning against a
   hypothetical failure.
6. On failure: `run_state.py phase-fail`, print the log path, stop.

---

## Bundled Scripts

```
scripts/gh_env.py            -- engine discovery + preflight        (shared)
scripts/run_state.py         -- run dir, progress, contract state   (shared)
scripts/validate_handoff.py  -- schema validation                   (shared)
scripts/summarize.py         -- artifact digests                    (shared)
references/ROCM_PORTING.md   -- NV-to-ROCm differences to check plans against
```

If a script is missing:

```
ERROR: Required script missing: {{SCRIPTS_DIR}}/<name>.py
The skill installation is incomplete. Re-run install.sh.
```
