# Phase 1: Plan

**Timeout**: 300s

## Objective

Use the Implement API to produce a structured root-cause plan grounded in real
Locate and baseline evidence, without editing code.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase plan --stop-after plan
```

The engine writes Implement-only traces, full logs, heartbeat, banners, and
`implementation-plan.v1.json`.

## Completion

Require root cause, approaches, selected approach, real target files, and
validation steps.
