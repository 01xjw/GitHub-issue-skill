# Phase 6: Implement

**Phase name**: `implement`  **Phase number**: 6  **Timeout**: 1800s

## Objective

Use the Implement API to propose exact structured edits, apply them
transactionally inside the checkout, generate a diff, and run argv-based tests
when execution is armed.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase implement --stop-after implement
```

Each edit requires one relative path and one uniquely matching `old_string`.
Traversal, `.git` edits, whole-shell test strings, and ambiguous replacements
are rejected. Original files are saved in `snapshot/`; child environments do
not receive API or GitHub credentials. The engine owns full logs, phase banners,
and heartbeat.

## Outputs

- `phases/06-implement/change-set.v1.json`
- `phases/06-implement/patch.diff`
- `phases/06-implement/test-report.json`
- `snapshot/`, `test-logs/`, and `phases/06-implement/result.json`
- `logs/phase_6_implement.log`

## Completion

DONE reports changed-file count and test status. An empty diff or invalid edit
is a failure. Resume from Implement to regenerate edits; rewind to Plan when the
approach rather than the patch is wrong.
