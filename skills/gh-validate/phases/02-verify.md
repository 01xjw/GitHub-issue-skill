# Phase 2: Verify

**Timeout**: 1800s

## Objective

Run the fixed reproduction, calculate deterministic gates, and ask only the
separate Validate API for an explanation in a fresh context.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase validate --stop-after validate
```

The model cannot change the tri-state verdict. The engine owns fixed-run logs,
Validate-only traces, heartbeat, banners, and `validation-report.v1.json`.

## Completion

True requires gfx1100 + baseline fail + fixed pass + tests pass; contrary
complete evidence is false and missing evidence is null.
