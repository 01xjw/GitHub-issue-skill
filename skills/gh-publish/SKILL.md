---
name: gh-publish
description: "Thin standalone UX for radeon-issue final reporting and optional Draft PR publication. Requires deterministic fix confirmation, uses gh credential storage, pushes a new branch to the authenticated user's fork, and preserves disclosure. Use after independent validation."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  module: publish-report
  audience: maintainers
  distribution: standalone
---

# gh-publish — Draft PR and final report

Guide terminal phase 8 of `radeon-issue`.

## Hard constraints

1. Report generation is always local; network publication needs `--publish`.
2. Publication requires `fix_confirmed=true`.
3. Use a new branch, signed-off commit, personal fork, and Draft PR.
4. Never embed tokens in remotes, force push, or hide automation disclosure.

## Guided intake

Read [INTAKE.md](INTAKE.md) and [RUNTIME.md](RUNTIME.md). Show repository,
fork, base, branch intent, verdict, and exact write boundary before confirmation.

## Status contract

Use global banners, full log, heartbeat, and atomic publication/final-report
artifacts.

## Phase files

- [Preflight](phases/00-preflight.md)
- [Draft](phases/01-draft.md)
- [Publish](phases/02-publish.md)

## Command

```bash
radeon-issue resume <run-dir> --from-phase publish --publish
```

## Next skill

Terminal. Return the Draft PR URL or the precise reason publication did not run.

## First-turn rule

Send one kickoff sentence, then render Round 1.
