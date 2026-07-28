# Handoff Contracts

The six skills are independent. They communicate **only** through versioned JSON
artifacts whose schemas live in the full project at
`$GH_PROJECT_ROOT/schemas/`. Nothing else is shared — no in-memory state, no
imports, no implicit ordering.

This file is the single source of truth for that wiring.

---

## The chain

```
gh-screen     --intake.v1-------------------> gh-locate
gh-locate     --location-plan.v1------------> gh-fix-plan
              --reproduction-report.v1------>
gh-fix-plan   --implementation-plan.v1------> gh-implement
gh-implement  --change-set.v1---------------> gh-validate
gh-validate   --validation-report.v1--------> gh-publish
gh-publish    --solution-report.v1----------> (done)

gh-implement  --change-set.v1.feedback------> gh-fix-plan   (failure path)
```

---

## Contract table

| Contract | `schema_version` value | Schema file | Written to | Produced by | Consumed by |
|---|---|---|---|---|---|
| Intake handoff | `intake.v1` | `intake-handoff.v1.schema.json` | `artifacts/intake-handoffs/<task_id>.json` | `gh-screen` | `gh-locate`, `gh-fix-plan` |
| Location plan | `location-plan.v1` | `location-plan.v1.schema.json` | `artifacts/location-plans/<task_id>.json` | `gh-locate` | `gh-fix-plan`, `gh-implement` |
| Reproduction report | `reproduction-report.v1` | `reproduction-report.v1.schema.json` | `artifacts/reproduction-reports/<task_id>.json` | `gh-locate` | `gh-fix-plan`, `gh-validate` |
| Implementation plan | `implementation-plan.v1` | `implementation-plan.v1.schema.json` | `artifacts/implementation-plans/<task_id>.json` | `gh-fix-plan` | `gh-implement` |
| Change set | `change-set.v1` | `change-set.v1.schema.json` | `artifacts/change-sets/<task_id>.json` | `gh-implement` | `gh-validate` |
| Validation report | `validation-report.v1` | `validation-report.v1.schema.json` | `artifacts/validation-reports/<task_id>.json` | `gh-validate` | `gh-publish` |
| Solution report | `solution-report.v1` | `solution-report.v1.schema.json` | `artifacts/solution-reports/<task_id>.json` | `gh-publish` | terminal |

`pipeline-run.v1` is written only by the full project's own `github-agent
pipeline` orchestrator. The skills do not produce it; `progress.json` plays that
role here.

> Note the asymmetry: the intake contract file is named `intake-handoff.v1` but
> its `schema_version` string is `intake.v1`. `validate_handoff.py` holds the
> mapping so callers never have to remember this.

---

## Run directory

Every skill reads and writes one run directory. This is what makes six
independent skills behave like one pipeline.

```
gh_fix_<task_id>_<timestamp>/
  config.json      # frozen intake answers: task id, backend, execute flags
  progress.json    # phase-level status, appended by every skill
  state.json       # contract name -> absolute artifact path
  handoffs/        # copies of each artifact at the moment it was accepted
  logs/            # full stdout+stderr per phase, never truncated
```

### `state.json`

```json
{
  "task_id": "gh-vllm-12345",
  "run_dir": "/abs/path/gh_fix_gh-vllm-12345_20260728_143000",
  "artifacts": {
    "intake.v1": "/abs/path/handoffs/intake.v1.json",
    "location-plan.v1": "/abs/path/handoffs/location-plan.v1.json"
  },
  "history": [
    {"contract": "intake.v1", "skill": "gh-screen", "at": "2026-07-28T14:31:02Z"}
  ]
}
```

`history` is append-only. Re-running a skill adds a new entry and repoints
`artifacts`, so the previous handoff copy stays on disk for comparison.

---

## Input resolution order

When a skill needs an upstream contract it asks
`run_state.py resolve --contract <name>`, which tries, in order:

1. An explicit path passed by the user (`--input`).
2. `state.json` -> `artifacts[<contract>]`.
3. `$GH_PROJECT_ROOT/artifacts/<kind>/<task_id>.json` (the full project's own
   output location, so a skill can pick up after a bare CLI run).

If none resolve, the skill stops and names the skill that produces the missing
contract. It never fabricates an input.

---

## Validation rule

Every artifact is validated against its real schema **twice**: once when a skill
emits it, once when the next skill consumes it. Emitting an off-spec artifact is
a hard failure, not a warning.

```bash
python3 "$SCRIPTS_DIR/validate_handoff.py" --file <artifact> --contract change-set.v1
```

This is deliberate. In the full project the 19 schemas under `schemas/` are only
exercised by the test suite; nothing validates them at runtime. The skill layer
closes that gap at every boundary.
