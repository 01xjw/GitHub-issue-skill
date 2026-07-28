# Phase 2: Review

**Timeout**: 120s

## Objective

Present the structured plan, target paths, risks, and baseline limitations
without turning hypotheses into claims.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase plan --stop-after plan
```

Read the generated JSON and phase log; do not create a second plan outside the
standalone engine.

## Completion

If the approach is rejected, rewind from Plan. Otherwise continue to Implement.
