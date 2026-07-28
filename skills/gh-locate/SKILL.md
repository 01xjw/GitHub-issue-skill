---
name: gh-locate
description: "Thin standalone UX for the radeon-issue Locate and Reproduce phases: recheck the gfx1100 gate, clone one repository, rank source files, extract a safe repro command, and optionally capture a real baseline. Use for an existing radeon-issue run after screening."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  module: locate-reproduce
  audience: maintainers
  distribution: standalone
---

# gh-locate — Locate and reproduce

Guide phases 3 and 4 of `radeon-issue`; do not implement a parallel workflow.

## Hard constraints

1. Re-run the RX 7900 gate before consuming the selected Issue.
2. Treat ranked files as search evidence, not a proven root cause.
3. Dry-run by default. `--execute` runs untrusted repository commands.
4. Reject shell operators and strip secrets from child environments.
5. Preserve `reproduced`, `not_reproduced`, `not_run`, and `no_command`.

## Guided intake

Read [INTAKE.md](INTAKE.md) and [RUNTIME.md](RUNTIME.md). Ask for the run
directory, dry-run versus execution, local versus Docker, and timeout.

## Status contract

Use the engine's global phase banners, complete logs, heartbeat, atomic phase
results, progress, and history.

## Phase files

- [Preflight](phases/00-preflight.md)
- [Locate](phases/01-locate.md)
- [Reproduce](phases/02-reproduce.md)

## Command

```bash
radeon-issue resume <run-dir> --from-phase locate --stop-after reproduce
```

## Next skill

Continue with `gh-fix-plan` in the same run directory.

## First-turn rule

Send one kickoff sentence, then render the Round 1 form.
