# Runtime Configuration — gh-screen

## Variable table

| Variable | Default | Source |
|---|---|---|
| `REPO` | required | one explicit `owner/repo` |
| `DAYS` | `7` | intake |
| `RUN_DIR` | timestamped | intake or engine |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |

## Bootstrap

```bash
command -v radeon-issue >/dev/null
radeon-issue doctor
```

## Phase map

This thin skill covers standalone phases `preflight → scan → screen`.

```bash
radeon-issue run "{{REPO}}" --days "{{DAYS}}" --run-dir "{{RUN_DIR}}" \
  --stop-after screen
```

## Execution rules

- Preflight timeout 120 seconds; scan timeout 300 seconds; screen timeout 120 seconds.
- One repository only; no fallback.
- The engine owns banners, heartbeat, full logs, atomic results, and selection.
- Resume with `radeon-issue resume "{{RUN_DIR}}"`; rewind with `--from-phase`.

## Bundled scripts

`radeon_issue.py` is the engine. `run_state.py`, `validate_handoff.py`, and
`summarize.py` are local compatibility/reporting helpers; `gh_env.py` only finds
the standalone CLI.
