# Phase 1: Locate

**Timeout**: 1200s

## Objective

Recheck the Issue hardware gate, shallow-clone with a token-free URL, and rank
real source paths from Issue paths, symbols, and keywords.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase locate --stop-after locate
```

The standalone engine writes full clone/search logs, heartbeat, banners,
`hardware-gate.json`, and `location-plan.v1.json`.

## Completion

DONE reports candidate-file count; zero grounded candidates is a failure.
