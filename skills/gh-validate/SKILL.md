---
name: gh-validate
description: "Thin standalone UX for independent radeon-issue validation. Re-runs baseline commands on the fixed gfx1100 checkout, applies deterministic evidence gates, and uses a separately configured Validate API only to explain the result. Use after implementation."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  module: validate
  audience: maintainers
  distribution: standalone
---

# gh-validate — Independent evidence gate

Guide phase 7 of `radeon-issue`.

## Hard constraints

1. Validate endpoint, model, family, key value, and context differ from Implement.
2. `true` requires baseline failure, fixed success, passing tests, and gfx1100.
3. Complete contrary evidence is `false`; missing evidence is `null`.
4. The model explains evidence and cannot override the deterministic verdict.

## Guided intake

Read [INTAKE.md](INTAKE.md) and [RUNTIME.md](RUNTIME.md). Confirm execution is
armed if a real verdict is expected.

## Status contract

Use global banners, heartbeat, Validate-only traces, complete baseline/fixed
logs, and atomic result/progress/history.

## Phase files

- [Preflight](phases/00-preflight.md)
- [Baseline](phases/01-baseline.md)
- [Verify](phases/02-verify.md)

## Command

```bash
radeon-issue resume <run-dir> --from-phase validate --stop-after validate
```

## Next skill

Continue with `gh-publish` only when evidence supports it.

## First-turn rule

Send one kickoff sentence, then render Round 1.
