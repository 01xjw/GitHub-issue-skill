# Phase 2: Publish

**Timeout**: 600s

## Objective

After explicit `--publish`, create a new branch and signed-off commit, push to
the authenticated user's fork, and open a Draft PR.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase publish --publish
```

Use only token-free remotes and ordinary push. The engine owns complete logs,
heartbeat, banners, `publish.json`, and `solution-report.v1.json`.

## Completion

Return the Draft PR URL. On failure, preserve branch and evidence for resume;
never force push.
