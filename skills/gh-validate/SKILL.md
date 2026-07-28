---
name: gh-validate
description: "Independently verify that a fix actually works: GPU numerical checks, baseline-versus-fixed comparison, and regression detection on real Radeon hardware. Judges the change without trusting the implementer's own report. Use when asked to validate, verify, or GPU-test a fix produced by gh-implement."
compatibility: claude-code, opencode
metadata:
  workflow: github-agent
  module: module-4a-gpu-eval
  audience: maintainers
  distribution: standalone-skill-repo
---

# gh-validate — Module 4a: The Independent Evaluator

Decides whether the fix actually works. Runs the change on real hardware,
compares against a baseline, and looks for regressions the implementer had no
incentive to find.

**This skill does not trust `gh-implement`'s conclusions.** It reads the change
set as evidence, not as a verdict. Separating the two is the only structural
defence against a model grading its own work.

---

## The One Thing You Must Understand

**`fix_confirmed: null` is the correct answer far more often than `true`.**

Three states, three meanings, and collapsing them destroys the value of this
stage:

| Value | Means |
|---|---|
| `true` | ran on the target environment, the original failure is gone, no regression |
| `false` | ran, and the failure persists or a regression appeared |
| `null` | **no evidence**, because the GPU was unavailable or evaluation was reserved |

`null` is not a soft pass. A fix with `null` has not been shown to work. Report
it as unverified and let the human decide whether to publish anyway.

---

## Pipeline (3 phases)

```
Phase 0: preflight   — detect GPU, load change-set.v1, decide the trigger
Phase 1: baseline    — measure the pre-fix behavior for comparison
Phase 2: verify      — run the fix, compare, judge -> validation-report.v1
```

---

## Hard Constraints (non-negotiable)

1. **Never claim confirmation without target-environment evidence.** No GPU run
   means `fix_confirmed: null`, no exceptions.
2. **Baseline and fixed must use identical conditions.** Same input, dtype,
   shapes, container, and GPU. A comparison across differing conditions measures
   the difference in conditions.
3. **Tolerance must be justified.** State the dtype and where the numbers came
   from. `source: heuristic` means default values, not values chosen for this
   operator.
4. **Look for regressions, not just the fix.** The original issue being resolved
   is necessary, not sufficient.
5. **Re-check test integrity.** Read the diff independently. Do not rely on the
   implementer's own integrity report.
6. **Performance needs repetition.** A single timing run on a shared GPU is
   noise. Multiple runs and a stated statistic, or no performance claim at all.
7. **Record the environment fingerprint.** ROCm version, gfx arch, container
   digest, driver. Without them the result cannot be reproduced or contested.

---

## Modes

- `plan` (default): phases 0-2 dry — the evaluation plan, nothing executed
- `execute`: phases 0-2 armed — real GPU runs, baseline and fixed
- `cpu-only`: phases 0, 2 — numerical checks against a CPU reference, no GPU

---

## Guided Intake

See [`INTAKE.md`](INTAKE.md).

**Round 1 questions** (all at once, first turn):
- `Task`: task id and run directory
- `Run plan`: plan / execute / cpu-only
- `dtype`: the dtype the tolerance should be chosen for
- `Repetitions`: how many runs for the performance statistic

Then read [`RUNTIME.md`](RUNTIME.md), run preflight, confirm, execute.

---

## Status Contract

- One short kickoff message before Round 1 questions.
- Print `=== Phase N/2: <name> — STARTING ===` before each phase.
- Print `=== Phase N/2: <name> — DONE ===` with a one-line metric after each.
- Print `=== Phase N/2: <name> — FAILED: <reason> ===` on error, then stop.
- Every phase pipes through `tee` to `{{LOGS_DIR}}/phase_N_<name>.log`.
- GPU runs are long: heartbeat every 30s with elapsed time and the last log line.
- Update `{{PROGRESS_FILE}}` at the start and end of each phase.

---

## Files

| File | Purpose |
|------|---------|
| [`INTAKE.md`](INTAKE.md) | Question sets and confirmation block |
| [`RUNTIME.md`](RUNTIME.md) | Variable map, bootstrap, execution rules |
| [`phases/00-preflight.md`](phases/00-preflight.md) | GPU detection, trigger decision |
| [`phases/01-baseline.md`](phases/01-baseline.md) | Pre-fix measurement |
| [`phases/02-verify.md`](phases/02-verify.md) | Post-fix run, comparison, verdict |
| [`references/TOLERANCE.md`](references/TOLERANCE.md) | Choosing tolerances that mean something |
| `scripts/gh_env.py` | Engine discovery and preflight (shared) |
| `scripts/run_state.py` | Run directory and contract state (shared) |
| `scripts/validate_handoff.py` | Schema validation (shared) |
| `scripts/summarize.py` | Artifact digests (shared) |

---

## Consumes and Produces

- Consumes: `change-set.v1`
- Produces: `validation-report.v1`

---

## Next Skill

```
Use gh-publish for task <task_id> in run dir <run_dir>.
```

---

## First-Turn Rule

Do not read any file before sending the first visible reply. Send one short
kickoff status, then the Round 1 question form.
