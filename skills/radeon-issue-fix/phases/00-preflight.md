# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 120s

## Objective

Verify `git`, `gh`, GitHub auth, strict dual-API separation, execution backend,
and an exact local `gfx1100` device before any repository data is used.

## Execution

The standalone engine prints `=== Phase 0/8: preflight — STARTING ===`, writes
the full log, and emits a heartbeat every 30 seconds.

```bash
radeon-issue doctor
radeon-issue run "{{REPO}}" --days "{{DAYS}}" --run-dir "{{RUN_DIR}}" \
  --stop-after preflight
```

For an existing run:

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase preflight --stop-after preflight
```

## Outputs

- `env_info.json`: gfx architecture, GPU count/VRAM, tools, backend, GitHub user.
- `agents.runtime.yaml`: endpoint/key environment names and non-secret model IDs.
- `phases/00-preflight/result.json`
- `logs/phase_0_preflight.log`

## Completion

The DONE banner must name `gfx1100` and the authenticated GitHub account. A
missing GPU, another AMD architecture, reused API identity, or failed `gh api
user` is a hard failure. Resume after correction; do not bypass this phase.
