# Phase 3: Select

**Timeout**: 120s

## Objective

Let the user choose one compatible candidate and persist the raw Issue and gate
decision to atomic state/history.

## Execution

Selection is integrated into standalone Screen:

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase screen --stop-after screen
```

Pass `--issue NUMBER` on a new run for non-interactive selection. The engine
owns banners, heartbeat, and full logs.

## Completion

Require selected Issue number and task ID in `config.redacted.json`.
