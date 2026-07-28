# Intake — gh-implement

## Goal

1. User names a task with an approved fix plan.
2. Agent asks one batched round of setup questions.
3. Agent runs preflight, including a clean-tree check.
4. Execution begins after confirmation, and after a separate confirmation for
   arming.

---

## Rendering Rule (IMPORTANT)

Never use an interactive choice widget — some runtimes render pickers at a tiny
column width and break every word onto its own line. Present each question as
plain markdown: the question, then a numbered option list. Ask for a number.

```
Q2. What should I run?
  1) Plan only (Recommended) — show the edits, change nothing
  2) Apply and test — really patch, build, and run tests
  3) Test only — the patch is already applied, just verify
Reply with a number (e.g. 1).
```

Batch a round into one plain-text block.

---

## Status Messages (use exactly these labels)

```
Status 1/4: task identified — sending setup form.
Status 2/4: setup received — checking engine, plan, and working tree.
Status 3/4: preflight complete — plan ready, awaiting confirmation.
Status 4/4: confirmed — implementing.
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
  - `Plan only (Recommended)` — show the edits, change nothing
  - `Apply and test` — really patch, build, and run tests
  - `Test only` — the patch is applied already, just verify

Map to `MODE=plan` / `apply` / `test-only`.

### Q3: Backend
- header: `Backend`
- question: `Where should the build and tests run?`
- options:
  - `Docker (Recommended)` — matched ROCm container, isolated
  - `Local` — faster, but builds and tests run directly on this host

### Q4: Test scope
- header: `Tests`
- question: `Which tests should run?`
- options:
  - `Affected subset (Recommended)` — tests mapped from the changed files
  - `Specific tests` — ask for paths or node ids
  - `None` — apply and build only

Map to `TEST_SCOPE=affected` / `named` / `none`.

### Q5: Demo mode
- header: `Demo mode`
- question: `Pause after each step for confirmation?`
- options:
  - `Yes — pause after each step (Recommended)` -> `DEMO_MODE=1`
  - `No — run to completion` -> `DEMO_MODE=0`

---

## Follow-ups (only when needed)

- `Name a task id` -> ask for it.
- `Specific tests` -> ask for paths or pytest node ids.
- No chosen candidate in the run config -> ask which candidate id to implement,
  listing them from `implementation-plan.v1`.
- Dirty working tree -> ask whether to stash, commit, or abort. Never patch on
  top of uncommitted user work.

---

## After Round 1 — Preflight

1. Read [`RUNTIME.md`](RUNTIME.md).
2. Run `gh_env.py --check --llm`.
3. Resolve `implementation-plan.v1` and `location-plan.v1`.
4. Print the chosen candidate: approach, risk, files it will touch.
5. Check the checkout is clean and record the snapshot ref.
6. Change nothing yet.

---

## Confirmation

```
Plan summary:
  Task:       {{TASK_ID}}
  Issue:      <repo>#<number>
  Candidate:  <id> (<approach>, risk <level>)
  Files:      <n> to modify
  Mode:       {{MODE}}
  Backend:    {{BACKEND}}
  Tests:      {{TEST_SCOPE}}
  Checkout:   {{CHECKOUT}}
  Snapshot:   {{SNAPSHOT_REF}}
  Run dir:    {{RUN_DIR}}
  Demo mode:  {{DEMO_MODE}}
```

Then ask as plain text:
- header: `Confirm`
- question: `Start with these settings?`
- options: `Start now`, `Edit choices`, `Cancel`

---

## Second Confirmation Before Arming

`MODE=apply` gets its own gate, after the dry-run edit plan has been shown.
Never fold this into the Round 1 confirmation.

```
About to modify <n> files in <checkout>.

  <path>  (<change_kind>)
  <path>  (<change_kind>)

Snapshot <snapshot_ref> is recorded; everything is reversible with:
  git -C <checkout> reset --hard <snapshot_ref> && git -C <checkout> clean -fd

Build and tests will then run in the <backend> backend.
```

Ask `Apply` / `Show me the diff first` / `Cancel`. Honour "show me the diff
first" — it is the whole point of the dry run.
