---
name: radeon-issue-fix
description: "Run a standalone RX 7900/gfx1100 workflow that scans one GitHub repository, gates recent issues by local hardware, locates and reproduces a bug, plans and applies structured edits, independently validates evidence with a separate model, and optionally opens a Draft PR. Use when asked to solve a recent Radeon RX 7900 issue end to end."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  audience: maintainers
  distribution: standalone
---

# Radeon Issue Fix

This is the single guided entry point for the local `radeon-issue` engine. It
handles one explicit `owner/repo`, defaults to issues created in the last seven
days, and runs only when the local AMD architecture is exactly `gfx1100`.

## Pipeline

```text
0 preflight → 1 scan → 2 screen → 3 locate → 4 reproduce
→ 5 plan → 6 implement → 7 validate → 8 publish/report
```

## Hard constraints

1. The local startup gate must detect `gfx1100`; another AMD architecture is a
   hard failure, not a warning.
2. The user names exactly one repository. There is no whitelist fallback.
3. Implement and Validate use different endpoints, models, model families, and
   API key values. The validator receives evidence, never implementer context.
4. API keys never appear in YAML, logs, traces, run artifacts, or command lines.
5. Third-party commands run only with `--execute`; Draft publication additionally
   requires `--publish` and deterministic `fix_confirmed=true`.
6. No token-bearing Git remote URL, force push, or upstream push is allowed.
7. Every phase writes an atomic result, full logs, progress, and history.

## Guided intake

Read [INTAKE.md](INTAKE.md), then [RUNTIME.md](RUNTIME.md). Ask all Round 1
questions together, print the plan summary, and obtain confirmation before
starting.

## Status contract

- Print `=== Phase N/8: <name> — STARTING ===` when a phase starts.
- Print `=== Phase N/8: <name> — DONE <metrics> ===` on success.
- Print `=== Phase N/8: <name> — FAILED: <reason> ===` and stop on failure.
- Keep `logs/phase_N_<name>.log` complete and emit a 30-second heartbeat.
- Update `progress.json`, `state.json`, and `phases/<phase>/result.json`
  atomically.
- Resume with `radeon-issue resume <run-dir>` or rewind with `--from-phase`.

## Phase references

- [Phase 0 — preflight](phases/00-preflight.md)
- [Phase 1 — scan](phases/01-scan.md)
- [Phase 2 — screen](phases/02-screen.md)
- [Phase 3 — locate](phases/03-locate.md)
- [Phase 4 — reproduce](phases/04-reproduce.md)
- [Phase 5 — plan](phases/05-plan.md)
- [Phase 6 — implement](phases/06-implement.md)
- [Phase 7 — validate](phases/07-validate.md)
- [Phase 8 — publish/report](phases/08-publish-report.md)

## Terminal engine

```bash
radeon-issue doctor
radeon-issue run owner/repo --days 7
radeon-issue resume ./radeon_issue_owner__repo_<timestamp>
radeon-issue resume <run-dir> --from-phase reproduce
```

## Terminal outcome

Phase 8 is terminal. Report the run directory, `fix_confirmed`, Draft PR URL (if
created), final report path, and any limitation that kept evidence incomplete.

## First-turn rule

Send one short kickoff status before reading project files, then render the
Round 1 form from [INTAKE.md](INTAKE.md).
