# Runtime Configuration — Radeon Issue Fix

Read after intake and before executing a phase.

## Variable table

| Variable | Default | Source |
|---|---|---|
| `REPO` | required | one `owner/repo` from intake |
| `DAYS` | `7` | intake |
| `RUN_DIR` | timestamped | `radeon_issue_<owner>__<repo>_<timestamp>` |
| `FROM_PHASE` | empty | optional rewind point |
| `STOP_AFTER` | empty | optional thin-skill boundary |
| `EXECUTE` | `0` | explicit `--execute` only |
| `BACKEND` | `local` | `local` or `docker` |
| `DOCKER_IMAGE` | empty | required for Docker execution |
| `PUBLISH` | `0` | explicit `--publish` only |
| `TIMEOUT` | `900` | command wall-clock seconds |
| `SKILL_DIR` | `~/.claude/skills/radeon-issue-fix` | installed location |
| `SCRIPTS_DIR` | standalone library path | installed with the CLI |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | engine-owned full logs |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | atomic progress |

## Bootstrap

```bash
command -v radeon-issue >/dev/null || {
  echo "radeon-issue is not installed; run ./install.sh"
  exit 1
}
radeon-issue doctor
```

Start a dry run:

```bash
radeon-issue run "{{REPO}}" --days "{{DAYS}}" --run-dir "{{RUN_DIR}}"
```

Add `--execute --backend local` only after the user accepts host execution risk.
For isolation use `--execute --backend docker --docker-image <image>`.

## Phase map

| Phase | Name | Primary output |
|---:|---|---|
| 0 | preflight | `env_info.json`, `agents.runtime.yaml` |
| 1 | scan | `issues.jsonl`, `scan-manifest.json` |
| 2 | screen | candidates and hardware gate |
| 3 | locate | checkout and location plan |
| 4 | reproduce | repro script and baseline |
| 5 | plan | implementation plan |
| 6 | implement | structured change set, diff, tests |
| 7 | validate | baseline/fixed evidence and independent verdict |
| 8 | publish | solution report, optional Draft PR, final report |

## Resume and from-phase

```bash
radeon-issue resume "{{RUN_DIR}}"
radeon-issue resume "{{RUN_DIR}}" --from-phase reproduce
```

`resume` starts at the failed or first incomplete phase. `--from-phase` keeps
old artifacts for audit, marks that phase and all later phases pending, and
appends a rewind event to history.

## Execution rules

1. Run phases in order unless the user explicitly rewinds.
2. Phase 0 timeout 120 seconds; scan/clone timeout 1200 seconds; LLM phases
   timeout 300 seconds; reproduce/test timeout `{{TIMEOUT}}`; publish timeout
   600 seconds.
3. Dry-run is default. Never silently turn it into execution.
4. API secrets are loaded in-process and removed from repro/test environments.
5. Structured edits require one exact `old_string` match and cannot escape the
   checkout.
6. Plan requires an executed `reproduced` baseline for every difficulty; dry-run
   stops at that gate rather than fabricating evidence.
7. Validate decides from deterministic evidence first. The independent model
   explains but cannot override `fix_confirmed`.
8. Full command output belongs under `{{LOGS_DIR}}` or a phase-owned log
   directory; never truncate it to a console tail.
9. Failure writes atomic phase state before returning non-zero.

## Bundled scripts

- `radeon_issue.py` — standalone terminal engine entry point.
- `radeon_issue/config.py` — secure config and role isolation.
- `radeon_issue/hardware.py` — local gfx1100 detector and issue gate.
- `radeon_issue/pipeline.py` — nine-phase orchestration.
- `run_state.py` — compatibility state CLI for thin skills.
