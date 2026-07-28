# Runtime Configuration — gh-validate

## Variable table

| Variable | Default | Source |
|---|---|---|
| `RUN_DIR` | required | existing standalone run |
| `EXECUTE` | stored run value | must be true for evidence |
| `TIMEOUT` | `900` | validation command timeout |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |

## Bootstrap

```bash
command -v radeon-issue >/dev/null
radeon-issue doctor
```

## Phase map

This thin skill executes standalone phase `validate`.

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase validate --stop-after validate
```

## Execution rules

- Validation timeout 1800 seconds.
- Baseline and fixed commands must match; gfx1100 evidence is mandatory for true.
- Validate receives a fresh context and cannot change deterministic gates.
- The engine owns full logs, heartbeat, atomic outputs, resume, and rewind.

## Bundled scripts

`radeon_issue.py` is the engine. `gh_env.py`, `run_state.py`,
`validate_handoff.py`, and `summarize.py` are standalone helpers.
