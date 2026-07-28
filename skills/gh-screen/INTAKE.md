# Intake — gh-screen

Controls the interaction before execution starts.

## Goal

1. User asks to find or triage issues.
2. Agent asks one batched round of setup questions.
3. Agent runs preflight, then summarizes the plan.
4. Execution begins after confirmation.

---

## Rendering Rule (IMPORTANT)

Some runtimes render interactive pickers at a tiny column width, breaking every
word onto its own line. **Never use an interactive choice widget for these
questions.** Present each as plain markdown: the question on one line, then a
numbered list of options. Ask the user to reply with a number.

```
Q1. What should I run?
  1) Review existing data (Recommended) — no token, under a minute
  2) Fresh scan from GitHub — needs a token, 5-20 min
  3) Select only — store is current, just pick a task
Reply with a number (e.g. 1).
```

Batch a whole round into one plain-text block. Do not open a picker component.

---

## Status Messages (use exactly these labels)

```
Status 1/4: request understood — sending setup form.
Status 2/4: setup received — running preflight.
Status 3/4: preflight complete — plan ready, awaiting confirmation.
Status 4/4: confirmed — starting execution.
```

---

## Round 1 — Send on First Turn

Ask all four as one plain-text block.

### Q1: Run plan
- header: `Run plan`
- question: `What should I run?`
- options:
  - `Review existing data (Recommended)` — use the bundled store, no token
  - `Fresh scan from GitHub` — re-collect, needs a token
  - `Select only` — the store is current, go straight to picking

Map to: `MODE=review` / `MODE=full` / `MODE=select-only`.

### Q2: Repositories
- header: `Repos`
- question: `Which repositories?`
- options:
  - `Default whitelist (Recommended)` — whatever `repositories.yaml` declares
  - `One specific repo` — ask follow-up for `owner/name`
  - `Everything already in the store` — review mode only

Map to `REPOS`. For a single repo the engine takes a repeatable `--repo`.

### Q3: Candidate filter
- header: `Filter`
- question: `Which candidates should I show?`
- options:
  - `Easy and accepted (Recommended)` — the auto-release bar
  - `Include medium` — wider net, more manual judgement needed
  - `Locally reproducible only` — matches this machine's GPU architecture

Map to `DIFFICULTY` and the Phase 3 filter flags.

### Q4: Demo mode
- header: `Demo mode`
- question: `Pause after each step for confirmation?`
- options:
  - `Yes — pause after each step (Recommended)` -> `DEMO_MODE=1`
  - `No — run to completion` -> `DEMO_MODE=0`

---

## Follow-ups (only when needed)

- `One specific repo` -> ask for `owner/name`.
- `Fresh scan` with no token -> ask whether to export `GITHUB_TOKEN` or fall
  back to review mode. Do not start a scan that will fail on auth.
- Existing run directory to continue -> ask for the path.

---

## After Round 1 — Preflight

1. Read [`RUNTIME.md`](RUNTIME.md).
2. Run `gh_env.py --check`.
3. Report the resolved project root, engine, and store size.
4. Do not scan yet.

---

## Confirmation

Print exactly this block, filled in:

```
Plan summary:
  Mode:        {{MODE}}
  Repos:       {{REPOS}}
  Filter:      {{DIFFICULTY}}
  Project:     {{GH_PROJECT_ROOT}}
  Store:       {{DB_PATH}}
  Work dir:    {{WORK_DIR}}
  Token:       present / absent
  Demo mode:   {{DEMO_MODE}}
```

Then ask as plain text:
- header: `Confirm`
- question: `Start with these settings?`
- options: `Start now`, `Edit choices`, `Cancel`

---

## Selection Is Always Manual

Phase 3 presents a ranked table and stops. Never auto-select, even when one
candidate scores far above the rest — the score reflects issue text, not code.
The user picks; the skill records the choice as an auditable `select` event.
