# Phase 0: Preflight

**Timeout**: 120s

## Objective

Verify exact gfx1100, strict Validate/Implement identity separation, and the
presence of baseline, change set, patch, and test evidence.

## Execution

```bash
radeon-issue doctor
radeon-issue resume "{{RUN_DIR}}" --stop-after validate
```

The engine owns full logs, heartbeat, banners, and atomic consumption state.

## Completion

Missing executed evidence is allowed only as a future `fix_confirmed=null`.
