---
name: gh-screen
description: "Thin standalone UX for the preflight, seven-day single-repository scan, RX 7900 hardware screening, and interactive candidate selection phases of radeon-issue. Use when asked to scan or triage recent Issues for a local gfx1100 workflow."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  module: scan-screen
  audience: maintainers
  distribution: standalone
---

# gh-screen — Radeon scan and screen

This skill does not implement a second pipeline. It guides the first three
phases of the installed `radeon-issue` standalone engine.

## Hard constraints

1. Require one explicit `owner/repo`; never fall back to a whitelist.
2. Default to open Issues created in the last seven UTC days.
3. Require exact local `gfx1100`.
4. Reject other AMD gfx, NVIDIA-only, non-Linux, multi-node/multi-GPU, and
   over-VRAM Issues.
5. Treat `exact`, `generic`, and `multi_arch` as classifications, not proof.

## Guided intake

Read [INTAKE.md](INTAKE.md), then [RUNTIME.md](RUNTIME.md). Ask for repository,
days, Issue number or interactive choice, and output directory.

## Status contract

Use the engine's `=== Phase N/8 ... ===` banners, full phase logs, 30-second
heartbeat, and atomic progress/result/history files. Never simulate completion
in chat.

## Phase files

- [Preflight](phases/00-preflight.md)
- [Collect](phases/01-collect.md)
- [Analyze](phases/02-analyze.md)
- [Select](phases/03-select.md)

## Command

```bash
radeon-issue run owner/repo --days 7 --stop-after screen
```

## Next skill

Continue the same run directory with `gh-locate` or
`radeon-issue resume <run-dir>`.

## First-turn rule

Send one kickoff sentence, then render the Round 1 form before doing work.
