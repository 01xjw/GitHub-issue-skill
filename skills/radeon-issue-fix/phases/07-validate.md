# Phase 7: Validate

**Phase name**: `validate`  **Phase number**: 7  **Timeout**: 1800s

## Objective

Re-run the baseline command against the fixed checkout, evaluate deterministic
gfx1100/test gates, then ask the separately configured Validate API to explain
that evidence in a fresh context.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase validate --stop-after validate
```

`fix_confirmed=true` requires: exact local gfx1100, an executed failing
baseline, the fixed reproduction passing, and implementation tests passing.
Incomplete evidence yields `null`; complete contrary evidence yields `false`.
The Validate model cannot override this value and never receives Implement
conversation history. Banners, heartbeat, and full logs are mandatory.

## Outputs

- `phases/07-validate/baseline.json`
- `phases/07-validate/fixed.json`
- `phases/07-validate/validation-report.v1.json`
- fixed-run stdout/stderr under `fixed-logs/`
- Validate-only traces under `llm-traces/validate/`
- `phases/07-validate/result.json` and `logs/phase_7_validate.log`

## Completion

DONE reports the tri-state `fix_confirmed` value. Publication is blocked unless
it is exactly `true`. Rewind to Reproduce for missing baseline evidence, Plan
for a wrong approach, or Implement for a patch defect.
