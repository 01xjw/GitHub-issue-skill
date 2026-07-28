# Intake — gh-validate

## Goal

1. User names a task with an applied change set.
2. Agent asks one batched round of setup questions.
3. Agent runs preflight, including GPU detection.
4. Execution begins after confirmation.

---

## Rendering Rule (IMPORTANT)

Never use an interactive choice widget — some runtimes render pickers at a tiny
column width and break every word onto its own line. Present each question as
plain markdown: the question, then a numbered option list. Ask for a number.

```
Q2. What should I run?
  1) Plan only (Recommended) — show the evaluation plan, run nothing
  2) Execute — real GPU runs, baseline and fixed
  3) CPU only — numerical checks against a CPU reference
Reply with a number (e.g. 1).
```

Batch a round into one plain-text block.

---

## Status Messages (use exactly these labels)

```
Status 1/4: task identified — sending setup form.
Status 2/4: setup received — detecting GPU and reading the change set.
Status 3/4: preflight complete — plan ready, awaiting confirmation.
Status 4/4: confirmed — validating.
```

---

## Round 1 — Send on First Turn

### Q1: Task
- header: `Task`
- question: `Which task, and which run directory?`
- options:
  - `Continue the most recent run (Recommended)` — newest `gh_fix_*` in CWD
  - `Name a task id` — ask for the id
  - `Name a run directory` — ask for the path

### Q2: Run plan
- header: `Run plan`
- question: `What should I run?`
- options:
  - `Plan only (Recommended)` — show the evaluation plan, run nothing
  - `Execute` — real GPU runs, baseline and fixed
  - `CPU only` — numerical checks against a CPU reference

Map to `MODE=plan` / `execute` / `cpu-only`.

### Q3: dtype
- header: `dtype`
- question: `Which dtype should the tolerance be chosen for?`
- options:
  - `Infer from the change set (Recommended)`
  - `bf16` — rtol 1e-2
  - `fp16` — rtol 1e-3
  - `fp32` — rtol 1e-5
  - `fp8` — rtol 5e-2

### Q4 (only when Q2 = execute): Repetitions
- header: `Repeats`
- question: `How many runs per side for the performance statistic?`
- options:
  - `10 (Recommended)` — median plus p90, reasonable against noise
  - `3` — quick, wide error bars
  - `30` — tight, but three times the GPU time

### Q5: Demo mode
- header: `Demo mode`
- question: `Pause after each step for confirmation?`
- options:
  - `Yes — pause after each step (Recommended)` -> `DEMO_MODE=1`
  - `No — run to completion` -> `DEMO_MODE=0`

---

## Follow-ups (only when needed)

- `Name a task id` -> ask for it.
- No GPU detected and `MODE=execute` -> say GPU evaluation will be reserved and
  offer `cpu-only` or `plan` instead. Do not pretend a CPU run validates a
  kernel change.
- Change set shows `execution.status: reserved` -> the patch was never applied,
  so there is nothing to validate. Point back to `gh-implement`.

---

## After Round 1 — Preflight

1. Read [`RUNTIME.md`](RUNTIME.md).
2. Run `gh_env.py --check`.
3. Detect the GPU and record the architecture.
4. Resolve `change-set.v1` and report what it actually changed.
5. Decide whether GPU evaluation is triggered, and say why.
6. Run nothing yet.

---

## Confirmation

```
Plan summary:
  Task:        {{TASK_ID}}
  Issue:       <repo>#<number>
  Change set:  <n> edits, quality gate <true|false|null>
  GPU eval:    <triggered|not triggered> — <reason>
  GPU:         <gfx arch or "none detected">
  Mode:        {{MODE}}
  dtype:       {{DTYPE}} (rtol <x>, atol <y>, source <heuristic|explicit>)
  Repeats:     {{REPEATS}} (+ {{WARMUP}} warmup)
  Perf thresh: {{PERF_THRESHOLD}}%
  Run dir:     {{RUN_DIR}}
  Demo mode:   {{DEMO_MODE}}
```

Then ask as plain text:
- header: `Confirm`
- question: `Start validation with these settings?`
- options: `Start now`, `Edit choices`, `Cancel`

---

## Set Expectations About the Verdict

Before starting, state plainly what the outcome can be:

```
The verdict will be one of:
  true  — the original failure is gone and no regression appeared, on this GPU
  false — the failure persists, or a regression appeared
  null  — no target-environment evidence was gathered

null is the honest result when there is no GPU or evaluation is reserved.
It is not a pass, and it will keep gh-publish from marking the work complete.
```

Users who expect a yes/no should hear this before spending GPU time, not after.
