# Runtime Configuration — gh-locate

## Variable table

| Variable | Default | Source |
|---|---|---|
| `RUN_DIR` | required | existing standalone run |
| `EXECUTE` | `0` | explicit confirmation |
| `BACKEND` | `local` | `local` or `docker` |
| `DOCKER_IMAGE` | empty | required for Docker |
| `TIMEOUT` | `900` | command timeout |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |

## Bootstrap

```bash
command -v radeon-issue >/dev/null
radeon-issue doctor
```

## Phase map

This thin skill covers `locate → reproduce`.

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase locate --stop-after reproduce
```

## Execution rules

- Clone timeout 1200 seconds; reproduction timeout `{{TIMEOUT}}`.
- Dry-run unless `--execute` is explicit.
- Prefer Docker for untrusted commands; API and GitHub secrets are stripped.
- The engine owns full logs, heartbeat, atomic outputs, resume, and rewind.

## Bundled scripts

Use `radeon_issue.py` for execution. `gh_env.py`, `run_state.py`,
`validate_handoff.py`, and `summarize.py` are standalone helpers only.
