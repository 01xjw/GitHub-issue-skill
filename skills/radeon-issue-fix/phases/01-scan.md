# Phase 1: Scan

**Phase name**: `scan`  **Phase number**: 1  **Timeout**: 300s

## Objective

Collect open Issues from exactly one user-specified repository and retain only
records whose UTC `created_at` falls inside `[now-days, now]`.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase scan --stop-after scan
```

The banner is `=== Phase 1/8: scan — STARTING ===`. The engine uses authenticated
`gh api --paginate`; REST `since` only reduces traffic, while a second local
`created_at` check enforces the seven-day default precisely. Pull requests are
excluded.

## Outputs

- `phases/01-scan/issues.jsonl`: complete retained Issue objects.
- `phases/01-scan/scan-manifest.json`: repository, UTC bounds, window kind,
  count, malformed count, and completion state.
- `phases/01-scan/result.json`
- `logs/phase_1_scan.log` with heartbeat and full status.

## Completion

The DONE banner reports Issue count and days. Zero Issues is valid and lets
Screen produce an explicit no-candidate failure. Resume repeats only this
repository; no whitelist or second repository may be substituted.
