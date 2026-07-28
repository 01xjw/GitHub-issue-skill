# Phase 1: Collect

**Timeout**: 300s

## Objective

Collect open Issues created inside the exact UTC `{{DAYS}}`-day window for
`{{REPO}}`; exclude pull requests and old-but-recently-updated Issues.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase scan --stop-after scan
```

The standalone engine owns full logs, banners, heartbeat, and atomic progress.

## Completion

Require `issues.jsonl`, `scan-manifest.json`, and a DONE metric with Issue count.
