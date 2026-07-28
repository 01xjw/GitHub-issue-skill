# Phase 5: Plan

**Phase name**: `plan`  **Phase number**: 5  **Timeout**: 300s

## Objective

Use only the Implement API to turn Issue, Locate, and Reproduce evidence into a
bounded root-cause plan. This phase must not edit code and will not start
without an executed `reproduced` baseline.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase plan --stop-after plan
```

The Implement client receives the ranked real paths and baseline evidence. It
must return structured JSON with root cause, candidate approaches, selected
approach, target files, risks, and validation steps. Its trace goes only to
`llm-traces/implement/`. STARTING/DONE/FAILED and heartbeat are written to the
full phase log.

## Outputs

- `phases/05-plan/implementation-plan.v1.json`
- Implement-only request/response trace under `llm-traces/implement/`
- `phases/05-plan/result.json`
- `logs/phase_5_plan.log`

## Completion

DONE reports the target-file count. Missing required fields or ungrounded paths
fail closed. To request a new plan while retaining the old one for audit, use
`radeon-issue resume "{{RUN_DIR}}" --from-phase plan`.
