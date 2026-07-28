# Phase 1: Baseline

**Timeout**: 900s

## Objective

Consume the immutable baseline captured before edits and copy its complete
structured evidence into the validation boundary.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase validate --stop-after validate
```

Validation reuses the identical argv and backend. The engine owns logs,
heartbeat, banners, and `baseline.json`.

## Completion

A baseline that did not fail cannot support `fix_confirmed=true`.
