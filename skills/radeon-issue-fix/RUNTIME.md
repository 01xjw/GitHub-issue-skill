# Runtime Configuration — Radeon Issue Fix

Read after intake and before executing a phase.

## Variable table

| Variable | Default | Source |
|---|---|---|
| `MODE` | required | `reviewer`, `end-to-end`, or `interactive` |
| `REPOS` | mode-dependent | reviewer preset and/or explicit repositories |
| `REPO` | mode-dependent | one `owner/repo` for an Issue run |
| `ISSUE` | mode-dependent | one Issue number for interactive |
| `REVIEW_RUN` | mode-dependent | reviewer run/report for end-to-end |
| `DAYS` | `7` | intake |
| `REVIEW_TARGET_GPU` | `local` | local, all, gfx ID, or product such as MI355 |
| `REVIEW_TARGET_ROCM` | `local` | local, all, or ROCm major.minor |
| `RUN_DIR` | timestamped | `radeon_issue_<owner>__<repo>_<timestamp>` |
| `FROM_PHASE` | empty | optional rewind point |
| `STOP_AFTER` | empty | optional thin-skill boundary |
| `EXECUTE` | `0` | explicit `--execute` only |
| `REPEAT` | `1` | flaky reproduction attempts |
| `PUBLISH` | `0` | explicit `--publish` only |
| `TIMEOUT` | `900` | command wall-clock seconds |
| `LLM_BACKEND` | `opencode` | recommended; `direct` remains compatible |
| `IMPLEMENT_MODEL` | configured | strong coding model in isolated OpenCode auth |
| `VALIDATE_MODEL` | configured | different provider/family review model |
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
# OpenCode is optional: it is only required for roles routed through it, so a
# direct-API install must not be blocked here. `doctor` decides.
command -v opencode >/dev/null ||
  echo "note: opencode is not installed; the direct API backend will be used"
radeon-issue doctor --mode setup || {
  echo "configuration is incomplete; run: radeon-issue setup"
  exit 1
}
```

`radeon-issue setup` is the guided path for a first-time user: it authenticates
GitHub, configures both roles on whichever backend is available, and re-runs
the credential-only `doctor --mode setup` gate. It requires an interactive
terminal; in a non-interactive session use the individual
`radeon-issue configure ...` commands instead.

Start each mode:

```bash
radeon-issue doctor --mode "{{MODE}}"
radeon-issue review --preset amd-ai --repo "{{REPO}}" --days "{{DAYS}}" \
  --target-gpu "{{REVIEW_TARGET_GPU}}" --target-rocm "{{REVIEW_TARGET_ROCM}}"
radeon-issue solve "{{REVIEW_RUN}}"
radeon-issue interactive "{{REPO}}" --issue "{{ISSUE}}"
```

Add `--execute` only after the user accepts host execution risk. The active
product is local-only; deferred container orchestration is not installed or
tested.

## Phase map

Reviewer phases: `collect → classify → report`.

End-to-End parent phases:
`eligibility → selection → solve (child refs/advisories) → report`.

Issue/Interactive phases:
`preflight → scan/screen or supplied issue → locate → reproduce → plan →
implement → validate → publish`.

## Resume and from-phase

```bash
radeon-issue resume "{{RUN_DIR}}"
radeon-issue resume "{{RUN_DIR}}" --from-phase reproduce
```

`resume` starts at the failed or first incomplete phase. `--from-phase` keeps
old artifacts for audit, marks that phase and all later phases pending, and
appends a rewind event to history.

Interactive runs use:

```bash
radeon-issue step "{{RUN_DIR}}"
radeon-issue gate "{{RUN_DIR}}"
radeon-issue approve "{{RUN_DIR}}"
radeon-issue supplement "{{RUN_DIR}}" --set 'keywords=[\"symbol\"]'
radeon-issue reject "{{RUN_DIR}}" --to-phase plan
```

## Execution rules

1. Run mode-specific phases in order unless the user explicitly rewinds.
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
10. Reviewer uses target scope only to reduce discovery. Semantic classification
    remains issue-evidence based, and real-local eligibility stays a separate
    End-to-End artifact.
11. An advisory plan cannot feed Implement or Publish.
12. Cursor Canvas is rendered from `review-report.v1.json`; Markdown remains the
    portable fallback.

## Bundled scripts

- `radeon_issue.py` — standalone terminal engine entry point.
- `radeon_issue/config.py` — secure config and role isolation.
- `radeon_issue/reviewer.py` / `screening/` — semantic multi-repository review.
- `radeon_issue/coordinator.py` — local eligibility, selection, child/advisory split.
- `radeon_issue/hardware.py` / `gpu_requirements.py` — local inventory and eligibility.
- `radeon_issue/pipeline.py` — one-Issue execution pipeline.
- `radeon_issue/interactive.py` — persistent per-stage user gates.
- `run_state.py` — compatibility state CLI for thin skills.
