# Phase 1: Draft

**Timeout**: 120s

## Objective

Generate an evidence-matched PR title/body and final report with explicit
automation disclosure, regardless of whether network publication is requested.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase publish --stop-after publish
```

The standalone engine owns full logs, heartbeat, banners, `pr-body.md`, and the
final report.

## Completion

Validation wording must exactly match the tri-state evidence.
