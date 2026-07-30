# Runtime Configuration — gh-implement

## Variable table

| Variable | Default | Source |
|---|---|---|
| `RUN_DIR` | required | existing standalone run |
| `EXECUTE` | stored run value | explicit user choice |
| `BACKEND` | `local` | current active backend |
| `TIMEOUT` | `900` | test timeout |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |

## Bootstrap

```bash
command -v radeon-issue >/dev/null
radeon-issue doctor
```

## Phase map

This thin skill executes standalone phase `implement`.

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase implement --stop-after implement
```

## Execution rules

- Implement timeout 1800 seconds.
- Exact structured edits only; snapshot and real diff are mandatory.
- Test commands are argv arrays and run only when execution is armed.
- The engine owns full logs, heartbeat, atomic outputs, resume, and rewind.

## Bundled scripts

`radeon_issue.py` is the engine. `gh_env.py`, `run_state.py`,
`validate_handoff.py`, and `summarize.py` are standalone helpers.
