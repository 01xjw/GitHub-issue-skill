# Intake — gh-locate

## Goal

1. User names a task (usually straight from `gh-screen`).
2. Agent asks one batched round of setup questions.
3. Agent runs preflight and confirms the plan.
4. Execution begins after confirmation.

---

## Rendering Rule (IMPORTANT)

Never use an interactive choice widget for these questions — some runtimes
render pickers at a tiny column width and break every word onto its own line.
Present each question as plain markdown: the question, then a numbered option
list. Ask for a number in reply.

```
Q2. What should I run?
  1) Plan only (Recommended) — locate + reproduction plan, nothing executed
  2) Plan and execute — actually run the reproduction
  3) Locate only — skip reproduction entirely
Reply with a number (e.g. 1).
```

Batch a round into one plain-text block.

---

## Status Messages (use exactly these labels)

```
Status 1/4: task identified — sending setup form.
Status 2/4: setup received — running preflight.
Status 3/4: preflight complete — plan ready, awaiting confirmation.
Status 4/4: confirmed — starting execution.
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

The task id looks like `gh-vllm-12345`. If neither is given and no run
directory exists, stop and say `gh-screen` has to run first.

### Q2: Run plan
- header: `Run plan`
- question: `What should I run?`
- options:
  - `Plan only (Recommended)` — both contracts, nothing executed
  - `Plan and execute` — actually run the reproduction
  - `Locate only` — skip reproduction

Map to `MODE=plan` / `execute` / `locate-only`.

### Q3: Checkout
- header: `Checkout`
- question: `Where should the source come from?`
- options:
  - `Let the engine clone it (Recommended)` — shallow + sparse into the cache
  - `Use a checkout I already have` — ask for the path
  - `Do not clone` — cache only; the plan is reserved if nothing is cached

Map to `CHECKOUT`, `CHECKOUT_FLAG`, `NO_CLONE_FLAG`.

### Q4 (only when Q2 = execute): Backend
- header: `Backend`
- question: `Where should the reproduction run?`
- options:
  - `Docker (Recommended)` — isolates the cloned repository
  - `Local subprocess` — faster, but runs untrusted code on this host
  - `SSH / One-Click` — remote GPU; needs credentials already exported

### Q5: Demo mode
- header: `Demo mode`
- question: `Pause after each step for confirmation?`
- options:
  - `Yes — pause after each step (Recommended)` -> `DEMO_MODE=1`
  - `No — run to completion` -> `DEMO_MODE=0`

---

## Follow-ups (only when needed)

- `Name a task id` -> ask for it.
- `Use a checkout I already have` -> ask for the absolute path. With the Docker
  backend the engine only accepts paths under `data/checkouts/`.
- `Plan and execute` with tokens in the environment -> warn before proceeding
  (see the safety note below).

---

## After Round 1 — Preflight

1. Read [`RUNTIME.md`](RUNTIME.md).
2. Run `gh_env.py --check`.
3. Resolve `intake.v1` via `run_state.py resolve --contract intake.v1`.
4. Print the issue and problem type from that contract so the user can confirm
   this is the task they meant.
5. Do not clone yet.

---

## Confirmation

```
Plan summary:
  Task:        {{TASK_ID}}
  Issue:       <repo>#<number>
  Type:        <bug | feature_gap | feature_new>
  Mode:        {{MODE}}
  Checkout:    {{CHECKOUT}} (or: engine will clone)
  Backend:     {{BACKEND}}
  Repeats:     {{FLAKY_REPEAT}}
  Run dir:     {{RUN_DIR}}
  Demo mode:   {{DEMO_MODE}}
```

Then ask as plain text:
- header: `Confirm`
- question: `Start with these settings?`
- options: `Start now`, `Edit choices`, `Cancel`

---

## Safety Note for Armed Runs

Before confirming `MODE=execute`, state this plainly:

```
An armed run clones a third-party repository and executes a reproduction
script built from the issue text. The engine passes the ambient environment
into that subprocess, so any GITHUB_TOKEN or API key exported in this shell
is readable by the code being run.

Recommended: use the Docker backend, and run armed stages from a shell with
no tokens exported.
```

Get an explicit yes. Do not fold this into the general confirmation.
