# Phase 1: Apply

**Timeout**: 300s

## Objective

Generate and transactionally apply minimal exact structured edits inside the
checkout, preserving original files and a real Git diff.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase implement --stop-after implement
```

Ambiguous replacements, traversal, `.git` edits, and empty diffs fail. The
engine owns Implement traces, full log, heartbeat, banners, and result.

## Completion

Require `snapshot/`, `patch.diff`, and changed-file evidence.
