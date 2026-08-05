---
name: radeon-issue-fix
description: "Review AMD/ROCm GitHub issues across built-in or user repositories, solve selected issues on the local Radeon environment, or guide one user-specified issue phase by phase through a verified Draft PR. Use for Reviewer, End-to-End, and Interactive issue workflows."
compatibility: claude-code, opencode, cursor
metadata:
  workflow: radeon-issue
  audience: maintainers
  distribution: standalone
---

# Radeon Issue Workflow

This is the single guided entry point for three modes backed by the same
deterministic `radeon-issue` engine.

## Modes

1. **Reviewer** — target-scoped semantic review across a built-in preset and/or
   explicit `owner/repo` values. It defaults to the detected local GPU and ROCm
   major.minor, while keeping generic and same-family Issues. The user may
   replace the GPU target (for example with MI355) or choose all AMD hardware.
   It classifies AMD/ROCm relevance, bug/feature-gap/feature-new, difficulty,
   value and risk. The engine always writes `review-report.v1.json` plus
   Markdown. In Cursor, additionally render that JSON as a Canvas report.
2. **End-to-End** — consumes a Reviewer report, detects the current AMD GPU and
   annotates each row with local eligibility. The user chooses one or more
   Issues. Eligible bounded work gets one isolated Issue run; hard or locally
   unavailable work gets an explicitly unverified advisory plan and can never
   produce a patch or PR.
3. **Interactive** — the user supplies one Issue. Run Locate through Publish one
   phase at a time, show a review gate after each phase, and accept approve,
   structured supplement/edit, reject, or rewind. The outer host never edits
   files itself.

The Issue pipeline remains:

```text
preflight → scan/screen or supplied issue → locate → reproduce
→ plan → implement → validate → publish/report
```

## Configuration gate

Run this gate immediately when the Skill is loaded, before intake or project
inspection:

1. Send one short status saying that GitHub and the two independent model roles
   are being checked.
2. If `radeon-issue` is unavailable, ask the user to run `./install.sh` from
   this distribution and pause.
3. Run `radeon-issue doctor --mode setup`.
4. If it is not ready, explain that setup covers GitHub authentication,
   Implement API/model, and Validate API/model. Ask the user to run
   `radeon-issue setup` in an interactive terminal, then pause. Never ask for or
   accept an API key or GitHub token in chat.
5. After the user says setup completed, rerun
   `radeon-issue doctor --mode setup`. Do not continue until it reports
   `READY`.
6. Only then read [INTAKE.md](INTAKE.md), ask for the workflow mode and issue
   input, and start the mode-specific step-by-step flow.

OpenCode is the recommended backend when available. Setup creates isolated
Implement and Validate authentication stores; their providers and model
families must differ. Direct API configuration remains the fallback.

## Beginner path

Assume the user has never run this workflow. Do not ask them to choose a
backend, model family, or phase boundary unless they raise it first.

1. Complete the configuration gate before asking workflow questions.
2. Reviewer is always non-executing. Offer Local GPU + local ROCm as the target
   default, plus Another GPU and All AMD/ROCm hardware. End-to-End first reports
   real-local eligibility and waits for explicit Issue selection. Interactive
   advances one gate at a time.
3. Default every solving path to dry-run. Never silently clone/execute/modify.
4. Explain `--execute` and `--publish` by what they do, not by their names:
   `--execute` runs commands taken from the issue on this machine, and
   `--publish` can push a branch to their fork and open a Draft PR.
5. Before any executing run, restate the effect in one sentence and get an
   explicit yes. The CLI also confirms, so a hesitant answer costs nothing.
6. Report failures as cause plus next command, never as a raw field name.

## Hard constraints

1. Reviewer may use local inventory to scope discovery, but local availability
   is never semantic classification evidence or proof that an Issue can execute.
2. End-to-End eligibility is a separate artifact; it never mutates the portable
   semantic review record.
3. Implement and Validate use different endpoints, models, model families, and
   API key values. The validator receives evidence, never implementer context.
4. API keys never appear in YAML, logs, traces, run artifacts, or command lines.
5. Third-party commands run only with `--execute`; Draft publication additionally
   requires `--publish` and deterministic `fix_confirmed=true`.
6. No token-bearing Git remote URL, force push, or upstream push is allowed.
7. Every phase writes an atomic result, full logs, progress, and history.
8. An advisory plan is always `unverified`, cannot feed Implement, and cannot
   publish.
9. Cursor Canvas is a rendering of `review-report.v1.json`, not the source of
   truth. Non-Cursor hosts must present the Markdown fallback.

## Guided intake

After the configuration gate is ready, read [INTAKE.md](INTAKE.md), then
[RUNTIME.md](RUNTIME.md). Ask all Round 1 questions together, print the plan
summary, and obtain confirmation before starting.

For Interactive mode, additionally follow
[INTERACTIVE.md](INTERACTIVE.md) for the pause/review/action loop.

## Status contract

- Print `=== Phase N/8: <name> — STARTING ===` when a phase starts.
- Print `=== Phase N/8: <name> — DONE <metrics> ===` on success.
- Print `=== Phase N/8: <name> — FAILED: <reason> ===` and stop on failure.
- Keep `logs/phase_N_<name>.log` complete and emit a 30-second heartbeat.
- Update `progress.json`, `state.json`, and `phases/<phase>/result.json`
  atomically.
- Resume with `radeon-issue resume <run-dir>` or rewind with `--from-phase`.
- Interactive sessions additionally report
  `awaiting_input | running | paused_for_review | blocked | done | aborted`.

## Reviewer Canvas contract

When running in Cursor, read the generated `review-report.v1.json` and create a
single Canvas that includes:

- Total reviewed, accepted/deferred/dropped, issue types and difficulty counts.
- Repository completeness and collection errors.
- A table with repo/Issue link, classification, confidence/source, difficulty,
  value/risk/priority, decision and evidence.
- Clear indication when a classification fell back from an ungrounded LLM
  answer.

Do not omit JSON/Markdown output, and do not generate a Canvas on OpenCode or
Claude Code where the managed Cursor Canvas surface is unavailable.
Follow the exact standalone rendering contract in
[REVIEWER_CANVAS.md](references/REVIEWER_CANVAS.md).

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
radeon-issue setup
radeon-issue doctor --mode setup
radeon-issue doctor --mode reviewer
radeon-issue review --preset amd-ai --target-gpu local --target-rocm local
radeon-issue review --preset amd-ai --target-gpu MI355  # optional other GPU
radeon-issue solve <review-run> --select owner/repo#123
radeon-issue interactive owner/repo --issue 123
radeon-issue step <interactive-run>
radeon-issue approve <interactive-run>
radeon-issue run owner/repo --days 7  # legacy compatibility
radeon-issue resume ./radeon_issue_owner__repo_<timestamp>
radeon-issue resume <run-dir> --from-phase reproduce
radeon-issue opencode-run owner/repo --model <provider>/<model> --execute
```

When this Skill is loaded by OpenCode, the outer OpenCode session handles the
guided conversation and streams phase status. Internal Implement and Validate
calls use separate role-specific OpenCode auth/data directories, so they do not
share credentials, sessions, or the outer session database.

## Terminal outcome

Reviewer reports JSON/Markdown and, on Cursor, a Canvas. End-to-End reports
eligibility, selected child runs and advisory refs. Interactive reports the
current gate until terminal, then the run directory, `fix_confirmed`, Draft PR
URL (if created), final report path, and any incomplete evidence.

## First-turn rule

Send one short configuration-check status, then execute the Configuration gate.
Do not render the Round 1 form or inspect a target repository before the gate is
ready.
