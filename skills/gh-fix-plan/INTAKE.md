# Intake — gh-fix-plan

## Goal

1. User names a task that has been located and ideally reproduced.
2. Agent asks one batched round of setup questions.
3. Agent runs preflight, including the LLM gateway check.
4. Execution begins after confirmation.

---

## Rendering Rule (IMPORTANT)

Never use an interactive choice widget — some runtimes render pickers at a tiny
column width and break every word onto its own line. Present each question as
plain markdown: the question, then a numbered option list. Ask for a number.

```
Q2. What should I run?
  1) Plan (Recommended) — generate candidates and pick one
  2) Replan — a previous implementation failed; regenerate with that feedback
  3) Plan only — generate candidates, do not ask me to choose
Reply with a number (e.g. 1).
```

Batch a round into one plain-text block.

---

## Status Messages (use exactly these labels)

```
Status 1/4: task identified — sending setup form.
Status 2/4: setup received — checking engine and LLM gateway.
Status 3/4: preflight complete — plan ready, awaiting confirmation.
Status 4/4: confirmed — generating fix candidates.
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
  - `Plan (Recommended)` — generate candidates, then pick one
  - `Replan` — a previous implementation failed; use that feedback
  - `Plan only` — generate, do not ask for a choice

Map to `MODE=plan` / `replan` / `plan-only`.

### Q3: Evidence bar
- header: `Evidence`
- question: `Require a confirmed reproduction before planning?`
- options:
  - `Yes — require it (Recommended)` -> `REQUIRE_REPRO=1`
  - `No — plan from the issue text alone` -> `REQUIRE_REPRO=0`

Planning without a reproduction is legitimate for feature gaps, where there is
no failure to reproduce, only absent behavior. It is a much weaker basis for a
bug fix.

### Q4: Demo mode
- header: `Demo mode`
- question: `Pause after each step for confirmation?`
- options:
  - `Yes — pause after each step (Recommended)` -> `DEMO_MODE=1`
  - `No — run to completion` -> `DEMO_MODE=0`

---

## Follow-ups (only when needed)

- `Name a task id` -> ask for it.
- `Replan` -> confirm which `change-set.v1` carries the failure feedback;
  default to the one recorded in the run directory.
- LLM check fails -> ask whether to fix the gateway config or stop. Do not
  proceed with a broken gateway.

---

## After Round 1 — Preflight

1. Read [`RUNTIME.md`](RUNTIME.md).
2. Run `gh_env.py --check --llm`.
3. Resolve `location-plan.v1` and `reproduction-report.v1`.
4. Print the location confidence and reproduction outcome, so the user can see
   what the plan will rest on.
5. Do not call the model yet.

---

## Confirmation

```
Plan summary:
  Task:         {{TASK_ID}}
  Issue:        <repo>#<number>
  Type:         <bug | feature_gap | feature_new>
  Mode:         {{MODE}}
  Location:     <n> candidates, confidence <weak|strong>
  Reproduction: <outcome>
  Evidence bar: {{REQUIRE_REPRO}}
  Run dir:      {{RUN_DIR}}
  Demo mode:    {{DEMO_MODE}}
```

Then ask as plain text:
- header: `Confirm`
- question: `Generate fix candidates with these settings?`
- options: `Start now`, `Edit choices`, `Cancel`

---

## Be Honest About Weak Inputs

If the location plan has `confidence: weak`, or the reproduction did not
succeed, say so in the confirmation instead of hiding it:

```
Note: the location plan matched on keywords only, with no symbol-level hits,
and the reproduction was not executed. Candidates will be correspondingly
speculative — treat them as directions to investigate, not as designs to
implement unmodified.
```

The plan is only as good as what it was built from. A confident-sounding plan
built on weak evidence is the most expensive failure mode in this pipeline.
