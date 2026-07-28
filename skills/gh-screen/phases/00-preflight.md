# Phase 0: Preflight

**Timeout**: 120s

## Objective

Validate standalone configuration, `gh api user`, and exact local `gfx1100`.

## Execution

```bash
radeon-issue doctor
radeon-issue run "{{REPO}}" --days "{{DAYS}}" --run-dir "{{RUN_DIR}}" --stop-after preflight
```

The engine writes the STARTING/DONE/FAILED banner, heartbeat, full log, and
atomic result.

## Completion

Require `env_info.json` and `phases/00-preflight/result.json`.
