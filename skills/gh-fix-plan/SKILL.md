---
name: gh-fix-plan
description: "Thin standalone UX for the radeon-issue Plan phase. Uses the isolated Implement API to produce an evidence-grounded root-cause plan without editing code. Use for an existing run after Locate and Reproduce."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  module: plan
  audience: maintainers
  distribution: standalone
---

# gh-fix-plan — Plan only

Guide phase 5 of the standalone engine.

## Hard constraints

1. Plan only; never modify the checkout.
2. Use only the Implement API role.
3. Require an executed `reproduced` RX 7900 baseline before planning, for every
   difficulty level.
4. Distinguish root-cause changes from mitigations.

## Guided intake

Read [INTAKE.md](INTAKE.md) and [RUNTIME.md](RUNTIME.md). Confirm the run
directory and whether to reuse or rewind the current plan.

## Status contract

Use the global STARTING/DONE/FAILED banners, Implement-only traces, complete
phase log, heartbeat, and atomic state.

## Phase files

- [Preflight](phases/00-preflight.md)
- [Plan](phases/01-plan.md)
- [Review](phases/02-review.md)

## Command

```bash
radeon-issue resume <run-dir> --from-phase plan --stop-after plan
```

## Next skill

Continue with `gh-implement`.

## First-turn rule

Send one kickoff sentence, then render Round 1.
