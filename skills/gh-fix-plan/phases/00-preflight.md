# Phase 0: Preflight

**Timeout**: 120s

## Objective

Verify the run contains Locate and Reproduce artifacts and that strict API role
isolation still passes.

## Execution

```bash
radeon-issue doctor
radeon-issue resume "{{RUN_DIR}}" --stop-after plan
```

The engine owns banners, heartbeat, full logs, and atomic consumption state.

## Completion

Do not plan from missing or malformed upstream evidence.
