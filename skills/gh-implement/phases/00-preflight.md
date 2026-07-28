# Phase 0: Preflight

**Timeout**: 120s

## Objective

Verify a real checkout and plan exist, API separation passes, and the execution
boundary is explicit before any edit.

## Execution

```bash
radeon-issue doctor
radeon-issue resume "{{RUN_DIR}}" --stop-after implement
```

The engine owns banners, heartbeat, complete logs, and atomic state.

## Completion

Do not proceed from a missing plan or checkout.
