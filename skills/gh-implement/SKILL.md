---
name: gh-implement
description: "Thin standalone UX for the radeon-issue Implement phase. Uses the Implement API for exact structured edits, snapshots files, emits a real diff, and optionally runs argv-based tests without exposing secrets. Use after a plan exists."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  module: implement
  audience: maintainers
  distribution: standalone
---

# gh-implement — Structured edit and test

Guide phase 6 of `radeon-issue`.

## Hard constraints

1. Require a snapshot before edits.
2. Apply only unique `old_string` replacements inside the checkout.
3. Never run shell-string tests or expose API/GitHub secrets.
4. Preserve the real diff and complete test logs.
5. Test success is evidence, not self-validation.

## Guided intake

Read [INTAKE.md](INTAKE.md) and [RUNTIME.md](RUNTIME.md). Confirm the run,
execution backend, and command timeout.

## Status contract

Use engine banners, heartbeat, Implement-only trace, full logs, and atomic
result/progress/history.

## Phase files

- [Preflight](phases/00-preflight.md)
- [Apply](phases/01-apply.md)
- [Test](phases/02-test.md)

## Command

```bash
radeon-issue resume <run-dir> --from-phase implement --stop-after implement
```

## Next skill

Continue with `gh-validate`; rewind to `plan` when the approach is wrong.

## First-turn rule

Send one kickoff sentence, then render Round 1.
