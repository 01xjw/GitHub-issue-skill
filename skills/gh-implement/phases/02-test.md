# Phase 2: Test

**Timeout**: 1800s

## Objective

Run the model-proposed argv test commands when execution is armed and preserve
complete stdout, stderr, return codes, and tri-state test status.

## Execution

Testing is integrated into standalone Implement:

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase implement --stop-after implement
```

Secrets are removed from child environments. The engine owns logs, heartbeat,
banners, `test-report.json`, and `change-set.v1.json`.

## Completion

`passed=null` means not run and must not be reported as success.
