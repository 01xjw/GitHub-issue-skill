# Phase 2: Reproduce

**Timeout**: 900s

## Objective

Persist a safe argv-based repro and, only when armed, capture a real baseline
without exposing API or GitHub secrets.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase reproduce --stop-after reproduce
```

Use the run's stored `--execute`/backend settings, or override them explicitly.
The engine owns complete stdout/stderr logs, heartbeat, banners, and results.

## Completion

Preserve `reproduced`, `not_reproduced`, `not_run`, or `no_command` exactly.
