---
name: gh-fix-plan
description: "Turn a located and reproduced GitHub issue into a ranked set of fix proposals with root-cause analysis, risk assessment, and NV-to-ROCm porting notes. Produces a plan only; writes no code. Use when asked how to fix an issue, for a fix strategy, or to plan an implementation."
compatibility: claude-code, opencode
metadata:
  workflow: github-agent
  module: module-2-fix-plan
  audience: maintainers
  distribution: standalone-skill-repo
---

# gh-fix-plan — Module 2: The Fix Architect

Reads the evidence and proposes how to fix it. Ranked candidates, explicit
risks, and an honest label on whether each one addresses the root cause or just
suppresses the symptom.

**This skill writes no code.** That separation is the point: the architect who
proposes and the engineer who implements are different roles, so the
implementation cannot quietly redefine the plan to match what was easy to
write.

---

## The One Thing You Must Understand

**An LLM's ROCm knowledge is shallower than its confidence suggests.** The
plausible-looking kernel change is the dangerous one. Recurring traps:

| Assumption from CUDA | Reality on ROCm |
|---|---|
| wavefront is 32 | 64 on CDNA, 32 on RDNA — a hardcoded 32 silently corrupts results |
| `__shfl_*` maps 1:1 | width semantics differ; masks do not translate |
| shared memory layout carries over | LDS banking differs, so conflict-free CUDA becomes conflicted |
| atomics have the same guarantees | support and ordering vary by dtype and generation |

So: a plan that touches a kernel is a hypothesis needing GPU evidence, never a
conclusion. Mark it as such, and let `gh-validate` decide.

---

## Pipeline (3 phases)

```
Phase 0: preflight   — resolve engine + LLM config, load upstream contracts
Phase 1: plan        — root cause + ranked candidates -> implementation-plan.v1
Phase 2: review      — present candidates, user picks the one to implement
```

---

## Hard Constraints (non-negotiable)

1. **Never edit code.** This skill reads and proposes. Any file modification
   belongs to `gh-implement`.
2. **Distinguish root cause from mitigation.** Every candidate carries an
   `approach` field. A workaround presented as a fix is the failure mode this
   whole pipeline exists to prevent.
3. **Rank by change size and risk, smallest first.** The recommended candidate
   should be the least invasive one consistent with the evidence.
4. **No PR bodies or diffs as evidence.** Same discipline as Phase 0. Issue
   text, comments, code read from the checkout, and PR titles only.
5. **Semantic porting, not transcription.** For feature gaps, NV behavior is a
   reference for what *should* happen, never a source to copy line by line.
6. **State the confidence honestly.** If reproduction did not succeed or the
   location plan was weak, say the plan is speculative. Do not launder weak
   inputs into a confident recommendation.
7. **User picks the candidate.** The skill ranks and explains; the human
   chooses what gets built.

---

## Modes

- `plan` (default): phases 0-2 — generate candidates and pick one
- `replan`: phases 0-2 with failure feedback from a previous `change-set.v1`
- `plan-only`: phases 0-1 — generate, do not ask for a choice

---

## Guided Intake

See [`INTAKE.md`](INTAKE.md).

**Round 1 questions** (all at once, first turn):
- `Task`: task id and run directory
- `Run plan`: plan / replan / plan-only
- `Evidence`: require a successful reproduction, or proceed without one

Then read [`RUNTIME.md`](RUNTIME.md), run preflight, confirm, execute.

---

## Status Contract

- One short kickoff message before Round 1 questions.
- Print `=== Phase N/2: <name> — STARTING ===` before each phase.
- Print `=== Phase N/2: <name> — DONE ===` with a one-line metric after each.
- Print `=== Phase N/2: <name> — FAILED: <reason> ===` on error, then stop.
- Every phase pipes through `tee` to `{{LOGS_DIR}}/phase_N_<name>.log`.
- LLM calls can take a minute; print a heartbeat every 30s while waiting.
- Update `{{PROGRESS_FILE}}` at the start and end of each phase.

---

## Files

| File | Purpose |
|------|---------|
| [`INTAKE.md`](INTAKE.md) | Question sets and confirmation block |
| [`RUNTIME.md`](RUNTIME.md) | Variable map, bootstrap, execution rules |
| [`phases/00-preflight.md`](phases/00-preflight.md) | Engine, LLM config, upstream contracts |
| [`phases/01-plan.md`](phases/01-plan.md) | `fix-plan` -> `implementation-plan.v1` |
| [`phases/02-review.md`](phases/02-review.md) | Present candidates, record the choice |
| [`references/ROCM_PORTING.md`](references/ROCM_PORTING.md) | NV-to-ROCm differences to check every plan against |
| `scripts/gh_env.py` | Engine discovery and preflight (shared) |
| `scripts/run_state.py` | Run directory and contract state (shared) |
| `scripts/validate_handoff.py` | Schema validation (shared) |
| `scripts/summarize.py` | Artifact digests (shared) |

---

## Consumes and Produces

- Consumes: `location-plan.v1`, `reproduction-report.v1`, `intake.v1`
- Produces: `implementation-plan.v1`

---

## Next Skill

```
Use gh-implement for task <task_id> in run dir <run_dir>.
```

---

## First-Turn Rule

Do not read any file before sending the first visible reply. Send one short
kickoff status, then the Round 1 question form.
