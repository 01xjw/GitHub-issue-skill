# Runtime Configuration — gh-fix-plan

## Variable table

| Variable | Default | Source |
|---|---|---|
| `RUN_DIR` | required | existing standalone run |
| `FROM_PHASE` | `plan` | fixed for this skill |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |

## Bootstrap

```bash
command -v radeon-issue >/dev/null
radeon-issue doctor
```

## Phase map

This thin skill executes only standalone phase `plan`.

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase plan --stop-after plan
```

## Execution rules

- Plan timeout 300 seconds.
- Baseline execution status must be `reproduced`; difficulty never bypasses it.
- The Implement role may read evidence but may not edit during this phase.
- Keep the Implement trace separate from Validate.
- The engine owns full logs, heartbeat, atomic output, resume, and rewind.

## Bundled scripts

`radeon_issue.py` is the engine. `gh_env.py`, `run_state.py`,
`validate_handoff.py`, and `summarize.py` are standalone helpers.
