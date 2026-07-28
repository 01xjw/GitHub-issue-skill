# Phase 0: Preflight

**Timeout**: 120s

## Objective

Verify `fix_confirmed=true`, GitHub identity, checkout diff, and the explicit
publication boundary before any network write.

## Execution

```bash
radeon-issue doctor
radeon-issue resume "{{RUN_DIR}}" --stop-after publish
```

The engine owns complete logs, heartbeat, banners, and atomic state.

## Completion

Without `--publish`, continue only to local report generation.
