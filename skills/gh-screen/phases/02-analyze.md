# Phase 2: Analyze

**Timeout**: 120s

## Objective

Apply deterministic `exact`, `generic`, `multi_arch`, and `rejected` RX 7900
classification to every scanned Issue.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase screen --stop-after screen
```

The engine writes `hardware-gate.json`, Chinese Markdown report, complete log,
heartbeat, banners, and result.

## Completion

Report all four class counts and every rejection reason.
