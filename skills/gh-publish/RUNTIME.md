# Runtime Configuration — gh-publish

## Variable table

| Variable | Default | Source |
|---|---|---|
| `RUN_DIR` | required | existing standalone run |
| `PUBLISH` | `0` | separate explicit confirmation |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |

## Bootstrap

```bash
command -v radeon-issue >/dev/null
radeon-issue doctor
```

## Phase map

This thin skill executes terminal standalone phase `publish`.

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase publish
```

Add `--publish` only after showing the exact repo/fork/base boundary.

## Execution rules

- Publish timeout 600 seconds.
- Final report is local; GitHub writes require `fix_confirmed=true`.
- New branch, signed-off commit, token-free fork remote, no force push.
- The engine owns full logs, heartbeat, atomic outputs, resume, and rewind.

## Bundled scripts

`radeon_issue.py` is the engine. `gh_env.py`, `run_state.py`,
`validate_handoff.py`, and `summarize.py` are standalone helpers.
