---
name: gh-locate
description: "Locate the code behind a GitHub issue and build a reproduction for it. Clones the repository, ranks candidate files, matches a ROCm container, and runs a minimal reproduction. Use when asked to locate, reproduce, or investigate an issue that gh-screen has already selected."
compatibility: claude-code, opencode
metadata:
  workflow: github-agent
  module: module-1-locate-reproduce
  audience: maintainers
  distribution: standalone-skill-repo
---

# gh-locate — Module 1: Locate and Reproduce

The only stage that both reads the code and runs it. Takes an `intake.v1` and
produces two contracts: where the problem probably lives, and whether it
actually reproduces.

Everything downstream is built on this. A confident fix plan on top of an
unverified reproduction is a guess with better formatting.

---

## The One Thing You Must Understand

**"Did not reproduce" has three different meanings, and confusing them poisons
every later stage.**

| Outcome | Means | Correct next move |
|---|---|---|
| `reproduced` | the failure signature appeared | continue to gh-fix-plan |
| `not_reproduced_env` | the environment is wrong | fix the environment, retry |
| `not_reproduced_fixed` | already fixed upstream | stop, close the task |
| `error` | the harness itself broke | fix the script, retry |

The engine distinguishes these. Preserve the distinction when you report. Never
compress them into "it didn't reproduce".

---

## Pipeline (3 phases)

```
Phase 0: preflight   — resolve engine, load intake.v1, check backend
Phase 1: locate      — shallow+sparse clone, rank candidates -> location-plan.v1
Phase 2: reproduce   — match container, build script, run -> reproduction-report.v1
```

---

## Hard Constraints (non-negotiable)

1. **Dry run first.** Phase 2 produces a full plan without executing. Review it,
   then arm with `--execute`. Never arm on the first pass.
2. **Armed runs execute untrusted code.** A clone plus a reproduction script is
   third-party code running on your machine. Use the Docker backend. Never arm
   in a shell that has tokens exported.
3. **Static ranking is recall, not truth.** Candidate files come from filename
   and content substring matching, not AST or call-graph analysis. Treat the
   list as "worth reading", not "the bug is here".
4. **Report the clone status.** `provided`, `cached`, `shallow_cloned`, and
   `reserved` mean different things. `cached` in particular may be a stale
   revision.
5. **Never claim reproduction without a signature match.** `reproduced: null`
   means no evidence, not success.
6. **Record the environment fingerprint.** ROCm version, gfx arch, and container
   digest are what make the result reproducible later.
7. **Escalate low confidence.** If the plan has `uncertainty.level = high` and
   `clarifications_needed`, surface those questions instead of proceeding
   quietly.

---

## Modes

- `plan` (default): phases 0-2 dry — both contracts, nothing executed
- `execute`: phases 0-2 with `--execute` on reproduce — really runs
- `locate-only`: phases 0-1 — just the location plan

---

## Guided Intake

See [`INTAKE.md`](INTAKE.md).

**Round 1 questions** (all at once, first turn):
- `Task`: task id and run directory
- `Run plan`: plan / execute / locate-only
- `Checkout`: clone fresh / use an existing path / no clone

Then read [`RUNTIME.md`](RUNTIME.md), run preflight, confirm, execute.

---

## Status Contract

- One short kickoff message before Round 1 questions.
- Print `=== Phase N/2: <name> — STARTING ===` before each phase.
- Print `=== Phase N/2: <name> — DONE ===` with a one-line metric after each.
- Print `=== Phase N/2: <name> — FAILED: <reason> ===` on error, then stop.
- Every phase pipes through `tee` to `{{LOGS_DIR}}/phase_N_<name>.log`.
- Heartbeat every 30s during clone and container pull; print elapsed time and
  the last log line.
- Update `{{PROGRESS_FILE}}` at the start and end of each phase.

---

## Files

| File | Purpose |
|------|---------|
| [`INTAKE.md`](INTAKE.md) | Question sets and confirmation block |
| [`RUNTIME.md`](RUNTIME.md) | Variable map, bootstrap, execution rules |
| [`phases/00-preflight.md`](phases/00-preflight.md) | Engine, intake, backend |
| [`phases/01-locate.md`](phases/01-locate.md) | `locate` -> `location-plan.v1` |
| [`phases/02-reproduce.md`](phases/02-reproduce.md) | `reproduce` -> `reproduction-report.v1` |
| `scripts/gh_env.py` | Engine discovery and preflight (shared) |
| `scripts/run_state.py` | Run directory and contract state (shared) |
| `scripts/validate_handoff.py` | Schema validation (shared) |
| `scripts/summarize.py` | Artifact digests (shared) |

---

## Consumes and Produces

- Consumes: `intake.v1` from `gh-screen`
- Produces: `location-plan.v1`, `reproduction-report.v1`

---

## Next Skill

```
Use gh-fix-plan for task <task_id> in run dir <run_dir>.
```

---

## First-Turn Rule

Do not read any file before sending the first visible reply. Send one short
kickoff status, then the Round 1 question form.
