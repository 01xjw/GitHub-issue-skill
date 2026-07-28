# Intake — gh-fix-plan

## Round 1

Ask together: existing run directory, reuse current Plan or rewind Plan, and
whether Reproduce has an executed `reproduced` baseline.

Status 1/1: `Preparing an evidence-grounded plan with the Implement role.`

## Rendering rule

State that this phase does not edit code. Plan is blocked when baseline status
is `not_run`, `no_command`, or `not_reproduced`, regardless of difficulty.

Plan summary:

```text
Run: <run-dir>
Phase: plan only
Evidence policy: executed reproduced baseline required
Output: implementation-plan.v1.json
```

Ask for confirmation before rewinding or resuming.
