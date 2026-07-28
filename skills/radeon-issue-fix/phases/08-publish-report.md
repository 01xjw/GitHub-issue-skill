# Phase 8: Publish and Report

**Phase name**: `publish`  **Phase number**: 8  **Timeout**: 600s

## Objective

Always write the final evidence report and PR body. Only with explicit
`--publish` plus `fix_confirmed=true`, create a new branch, signed-off commit,
personal fork push, and Draft PR.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase publish --stop-after publish
```

Without `--publish`, status is `not_requested` and no Git/GitHub write occurs.
Publication uses `gh` credential storage, a token-free `fork` remote, a new
branch, and ordinary push—never force push. The phase emits STARTING/DONE/FAILED,
heartbeat, and a complete log.

## Outputs

- `phases/08-publish/pr-body.md`
- `phases/08-publish/publish.json`
- `phases/08-publish/solution-report.v1.json`
- `report/final-report.md`
- `phases/08-publish/result.json`
- `logs/phase_8_publish.log`

## Completion

DONE reports publication status, `fix_confirmed`, and the Draft PR URL when
present. FAILED publication leaves the branch and evidence intact for a normal
resume. The final user response must include the run directory, report path,
validation verdict, PR URL or reason not published, and unresolved limitations.
