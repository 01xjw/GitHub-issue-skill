# Phase 4: Reproduce

**Phase name**: `reproduce`  **Phase number**: 4  **Timeout**: 900s

## Objective

Extract a minimal safe argv-based reproduction command, persist it, and—only
with `--execute`—capture baseline stdout, stderr, return codes, and gfx1100
environment evidence.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase reproduce --stop-after reproduce
```

Dry-run writes the plan as `not_run`. Local execution strips API/GitHub secrets
from the child environment. Shell operators and non-allowlisted executables are
rejected. Container execution is deferred and not part of current validation.
The phase log uses STARTING/DONE/FAILED banners and 30-second heartbeat.

## Outputs

- `phases/04-reproduce/repro.sh`
- `phases/04-reproduce/baseline.json`
- `phases/04-reproduce/reproduction-report.v1.json`
- complete stdout/stderr under `baseline-logs/`
- `phases/04-reproduce/result.json` and `logs/phase_4_reproduce.log`

## Completion

DONE reports `reproduced`, `not_reproduced`, `not_run`, or `no_command`.
Plan is blocked unless the executed baseline is `reproduced`, regardless of
difficulty. Resume with `--from-phase reproduce` after changing execution mode
or backend.
