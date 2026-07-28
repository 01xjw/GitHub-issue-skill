---
name: gh-screen
description: "Discover, classify, score, and triage AMD/ROCm GitHub issues, then emit a validated IntakeHandoff for the fix pipeline. Use when asked to find ROCm issues worth fixing, scan a repository for candidates, screen or triage GitHub issues, or produce a task for gh-locate."
compatibility: claude-code, opencode
metadata:
  workflow: github-agent
  module: phase-0-screen
  audience: maintainers
  distribution: standalone-skill-repo
---

# gh-screen — Phase 0: Discover and Triage

Turns a repository full of noise into one task worth working on:
collect issues, classify them, score them, and hand the chosen one downstream
as a validated `intake.v1` contract.

This is the entry point of the pipeline. Everything after it consumes what this
skill produces.

---

## The One Thing You Must Understand

**A high score is a triage signal, not an engineering conclusion.** Screening
reads issue text; it has not read the code. Measured on this project's own
bundled data:

| Claim from screening | Reality after review |
|---|---|
| 89 sampled issues auto-labelled | 42 needed manual correction |
| 12 marked `verified_fixed` | only 5 survived a strict evidence check |
| `gpu_required` on accepted issues | true for 74 of 74 — no discriminating power |

So: never present a candidate as "confirmed fixable". Present it as "worth
looking at", and let `gh-locate` decide once it has the code.

---

## Pipeline (4 phases)

```
Phase 0: preflight   — resolve the engine, token, and store; open the run dir
Phase 1: collect     — scan GitHub, enrich discussions  (skip to use bundled data)
Phase 2: analyze     — classify, score, build the SQLite store
Phase 3: select      — rank candidates, user picks one, emit intake.v1
```

Phases 1 and 2 are skipped in `review` mode, which reads the store that already
exists. That is the fast path and the default when data is present.

---

## Hard Constraints (non-negotiable)

1. **Never invent AMD relevance.** A candidate is only ROCm-relevant if the
   issue text, labels, or linked evidence says so. NV-only hardware mentions
   (RTX, H100, H200) are a signal *against*, not noise to ignore.
2. **Merged PR is not proof of a fix.** A merged closing PR lowers priority. It
   does not by itself justify dropping an open issue.
3. **No PR bodies or diffs.** Phase 0 evidence is issue text, comments, feature
   sources, and PR titles only. This discipline is what keeps the handoff
   honest.
4. **User picks in Mode A.** This skill ranks and explains. It never
   auto-selects. Selection is a `select` review event with an audit trail.
5. **Only `accepted` records can be selected.** `deferred` goes through the
   escalation flow, never a direct promotion.
6. **Emit a validated contract.** The `intake.v1` artifact is schema-checked
   before it is recorded. An unvalidated handoff is not a handoff.
7. **Report truncation.** If pagination limits were hit, say so. A partial scan
   presented as complete is a lie about coverage.

---

## Modes

- `review` (default): phases 0, 2 (store only), 3 — use bundled/existing data. No token needed, under a minute.
- `full`: phases 0-3 — fresh GitHub scan. Needs a token, 5-20 minutes.
- `select-only`: phases 0, 3 — the store is already current, just pick a task.

---

## Guided Intake

See [`INTAKE.md`](INTAKE.md).

**Round 1 questions** (all at once, first turn):
- `Run plan`: review / full / select-only
- `Repositories`: default whitelist / specific repo / all in store
- `Output`: new run directory / existing one

Then read [`RUNTIME.md`](RUNTIME.md), run preflight, and confirm the plan before
executing.

---

## Status Contract

- One short kickoff message before Round 1 questions.
- Print `=== Phase N/3: <name> — STARTING ===` before each phase.
- Print `=== Phase N/3: <name> — DONE ===` with a one-line metric after each.
- Print `=== Phase N/3: <name> — FAILED: <reason> ===` on error, then stop.
- Every phase pipes through `tee` to `{{LOGS_DIR}}/phase_N_<name>.log`. Never run silently.
- During a fresh scan, print a heartbeat every 30s with elapsed time and the last log line.
- Update `{{PROGRESS_FILE}}` at the start and end of each phase via `run_state.py`.

---

## Files

| File | Purpose |
|------|---------|
| [`INTAKE.md`](INTAKE.md) | Question sets and confirmation block |
| [`RUNTIME.md`](RUNTIME.md) | Variable map, bootstrap, execution rules |
| [`phases/00-preflight.md`](phases/00-preflight.md) | Engine, token, store, run dir |
| [`phases/01-collect.md`](phases/01-collect.md) | `scan` + `enrich-discussions` |
| [`phases/02-analyze.md`](phases/02-analyze.md) | `analyze-discussions` + `build-store` |
| [`phases/03-select.md`](phases/03-select.md) | Rank, pick, emit `intake.v1` |
| `scripts/list_candidates.py` | Ranked candidate table from the store |
| `scripts/select_candidate.py` | Record the selection, write the handoff |
| `scripts/gh_env.py` | Engine discovery and preflight (shared) |
| `scripts/run_state.py` | Run directory and contract state (shared) |
| `scripts/validate_handoff.py` | Schema validation (shared) |
| `scripts/summarize.py` | Artifact digests (shared) |

---

## Next Skill

On success this prints a task id and run directory. Continue with:

```
Use gh-locate for task <task_id> in run dir <run_dir>.
```

---

## First-Turn Rule

Do not read any file before sending the first visible reply. Send one short
kickoff status, then the Round 1 question form.
