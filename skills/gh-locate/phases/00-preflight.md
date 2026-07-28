# Phase 0: Preflight

**Timeout**: 120s

## Objective

Verify the existing run, selected Issue, configured backend, and exact gfx1100
before cloning or executing repository content.

## Execution

```bash
radeon-issue doctor
radeon-issue resume "{{RUN_DIR}}" --stop-after locate
```

The engine owns banners, heartbeat, full logs, and atomic result state.

## Completion

Stop if the run lacks a selected candidate or secure configuration.
