# Intake — gh-publish

## Goal

1. User names a task that has been validated.
2. Agent asks one batched round of setup questions.
3. Agent runs preflight: completeness, remote, token, contribution rules.
4. Drafting begins after confirmation. Publishing takes a second, separate
   confirmation.

---

## Rendering Rule (IMPORTANT)

Never use an interactive choice widget — some runtimes render pickers at a tiny
column width and break every word onto its own line. Present each question as
plain markdown: the question, then a numbered option list. Ask for a number.

```
Q2. What should I do?
  1) Draft only (Recommended) — write the PR text, push nothing
  2) Publish — create a branch, commit, push, open a Draft PR
  3) Patch only — export a .patch file instead of opening a PR
Reply with a number (e.g. 1).
```

Batch a round into one plain-text block.

---

## Status Messages (use exactly these labels)

```
Status 1/4: task identified — sending setup form.
Status 2/4: setup received — checking completeness, remote, and token.
Status 3/4: preflight complete — plan ready, awaiting confirmation.
Status 4/4: confirmed — drafting.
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
- question: `What should I do?`
- options:
  - `Draft only (Recommended)` — write the PR text, push nothing
  - `Publish` — branch, commit, push, open a Draft PR
  - `Patch only` — export a `.patch` file instead

Map to `MODE=draft` / `publish` / `patch-only`.

### Q3 (only when Q2 = publish): Target
- header: `Target`
- question: `Where should the branch be pushed?`
- options:
  - `My fork (Recommended)` — ask for the remote name if ambiguous
  - `Upstream directly` — needs write access; unusual for a contribution

Pushing a branch to a large upstream repository is rarely appropriate and often
not permitted. Default to the fork.

### Q4: Disclosure wording
- header: `Disclosure`
- question: `How should the AI authorship be disclosed?`
- options:
  - `Standard (Recommended)` — a short paragraph in the PR body
  - `Standard plus commit trailer` — also `Co-authored-by` in the commit
  - `Repository-specific` — ask; some projects mandate exact wording

There is no "none" option. Disclosure is not optional.

### Q5: Demo mode
- header: `Demo mode`
- question: `Pause after each step for confirmation?`
- options:
  - `Yes — pause after each step (Recommended)` -> `DEMO_MODE=1`
  - `No — run to completion` -> `DEMO_MODE=0`

Note that `DEMO_MODE=0` does not skip the publish confirmation.

---

## Follow-ups (only when needed)

- `Name a task id` -> ask for it.
- `Publish` with `fix_confirmed != true` -> see the warning below before
  confirming.
- No write token -> say publishing is not possible and offer `draft` or
  `patch-only`.
- `git user.name` / `user.email` unset -> ask for them; DCO needs a real
  identity.
- `CONTRIBUTING.md` demands something unmet (a regression test, an issue
  template) -> report it and ask whether to proceed.

---

## After Round 1 — Preflight

1. Read [`RUNTIME.md`](RUNTIME.md).
2. Run `gh_env.py --check`.
3. Resolve `validation-report.v1` and read `fix_confirmed`.
4. Read the target repository's `CONTRIBUTING.md` and PR template.
5. Check the remote, the token, and the DCO identity.
6. Push nothing yet.

---

## Confirmation

```
Plan summary:
  Task:        {{TASK_ID}}
  Issue:       <repo>#<number>
  Validation:  fix_confirmed=<true|false|null>
  Completeness:<complete|needs_more_validation|incomplete>
  Mode:        {{MODE}}
  Target:      {{TARGET_REMOTE}} -> {{BASE_BRANCH}}
  Branch:      {{BRANCH_NAME}}
  Sign-off:    {{SIGNOFF_NAME}} <{{SIGNOFF_EMAIL}}>
  Disclosure:  {{DISCLOSURE_STYLE}}
  Run dir:     {{RUN_DIR}}
  Demo mode:   {{DEMO_MODE}}
```

Then ask as plain text:
- header: `Confirm`
- question: `Draft the PR with these settings?`
- options: `Start now`, `Edit choices`, `Cancel`

---

## Warning When Validation Is Incomplete

If `fix_confirmed` is not `true` and the user asked to publish, say this before
confirming:

```
This fix has NOT been verified on target hardware (fix_confirmed=<value>).

You can still open a Draft PR -- unverified contributions are acceptable when
they are labelled as such. The PR body will state plainly that the change is
unverified, and that wording is not negotiable.

If you would rather get evidence first, run gh-validate with MODE=execute on
a machine with a GPU.
```

Then ask whether to publish unverified, or stop and validate first. Do not
default to publishing.

---

## Publishing Is Irreversible

Everything before this skill was undoable with a git reset. A pushed branch and
an open PR are public. The Phase 2 confirmation is separate, mandatory, and not
skippable by `DEMO_MODE=0`.
