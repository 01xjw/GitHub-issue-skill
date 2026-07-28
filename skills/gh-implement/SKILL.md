---
name: gh-implement
description: "Apply a chosen fix plan to the source tree, run static checks, build, and execute the affected tests. Produces a ChangeSet with the real diff and test results, or structured failure feedback for replanning. Use when asked to implement, apply, or land a fix that gh-fix-plan has designed."
compatibility: claude-code, opencode
metadata:
  workflow: github-agent
  module: module-3-code-edit-test
  audience: maintainers
  distribution: standalone-skill-repo
---

# gh-implement — Module 3: The Implementer

Builds what `gh-fix-plan` designed: applies the patch, runs static checks,
compiles if needed, and executes the affected tests. Produces a real diff and
real results, or a structured explanation of why it could not.

This is the first skill that writes to the source tree. Everything here is
snapshot-protected and reversible.

---

## The One Thing You Must Understand

**Green tests do not mean the bug is fixed.** A model optimizing for a passing
test suite has several ways to get there that are not fixes:

| Shortcut | What it looks like | Why it passes |
|---|---|---|
| Weakened assertion | `assertAlmostEqual(a, b, places=1)` | the wrong answer is now close enough |
| Widened tolerance | `rtol=1e-1` | numerical error is inside the new band |
| Skip added | `@pytest.mark.skipif(is_rocm)` | the failing case no longer runs |
| Narrowed test | fewer shapes, smaller inputs | the failing case is no longer covered |

This is why `gh-validate` exists as a separate skill, and why this one must
report exactly what it changed in the tests. Never edit a test to make a failure
disappear. If a test must change, say so explicitly and explain why the old
assertion was wrong.

---

## Pipeline (3 phases)

```
Phase 0: preflight   — engine, LLM, plan, clean tree, snapshot
Phase 1: apply       — generate and apply the patch, static checks
Phase 2: test        — build, run affected tests -> change-set.v1
```

---

## Hard Constraints (non-negotiable)

1. **Snapshot before touching anything.** A git snapshot must exist and be
   verified before the first edit, so any change is reversible.
2. **Structured edits, not rewrites.** The engine generates search/replace edits
   with uniqueness checks. Never regenerate a whole file to make one change.
3. **Stay inside the plan.** Only the paths in the chosen candidate's
   `modification_points`. Expanding scope needs a recorded reason.
4. **Never weaken a test to pass.** See above. Test changes must be justified
   and reported, and are surfaced to `gh-validate`.
5. **Dry run before arming.** Default produces the edit plan without touching
   the tree.
6. **Compile failures go back to the architect.** Emit
   `feedback.to_module = plan`, do not improvise a workaround.
7. **Report the quality gate honestly.** `passed: null` means not run, which is
   different from `passed: true`. Never present the first as the second.

---

## Modes

- `plan` (default): phases 0-1 dry — the edit plan, nothing applied
- `apply`: phases 0-2 — really patch, build, and test
- `test-only`: phases 0, 2 — the patch is already applied, just verify

---

## Guided Intake

See [`INTAKE.md`](INTAKE.md).

**Round 1 questions** (all at once, first turn):
- `Task`: task id and run directory
- `Run plan`: plan / apply / test-only
- `Backend`: docker / local
- `Test scope`: affected subset / named tests / none

Then read [`RUNTIME.md`](RUNTIME.md), run preflight, confirm, execute.

---

## Status Contract

- One short kickoff message before Round 1 questions.
- Print `=== Phase N/2: <name> — STARTING ===` before each phase.
- Print `=== Phase N/2: <name> — DONE ===` with a one-line metric after each.
- Print `=== Phase N/2: <name> — FAILED: <reason> ===` on error, then stop.
- Every phase pipes through `tee` to `{{LOGS_DIR}}/phase_N_<name>.log`.
- Builds and test runs are long: heartbeat every 30s with elapsed time and the
  last log line.
- Update `{{PROGRESS_FILE}}` at the start and end of each phase.

---

## Files

| File | Purpose |
|------|---------|
| [`INTAKE.md`](INTAKE.md) | Question sets and confirmation block |
| [`RUNTIME.md`](RUNTIME.md) | Variable map, bootstrap, execution rules |
| [`phases/00-preflight.md`](phases/00-preflight.md) | Engine, plan, clean tree, snapshot |
| [`phases/01-apply.md`](phases/01-apply.md) | Patch generation and application |
| [`phases/02-test.md`](phases/02-test.md) | Build, test, `change-set.v1` |
| `scripts/check_test_integrity.py` | Detect weakened assertions in the diff |
| `scripts/gh_env.py` | Engine discovery and preflight (shared) |
| `scripts/run_state.py` | Run directory and contract state (shared) |
| `scripts/validate_handoff.py` | Schema validation (shared) |
| `scripts/summarize.py` | Artifact digests (shared) |

---

## Consumes and Produces

- Consumes: `implementation-plan.v1`, `location-plan.v1`
- Produces: `change-set.v1`
- On failure: `change-set.v1` with `feedback.to_module = plan`

---

## Next Skill

On success:

```
Use gh-validate for task <task_id> in run dir <run_dir>.
```

On `feedback.to_module = plan`:

```
Use gh-fix-plan for task <task_id> in run dir <run_dir> with MODE=replan.
```

---

## First-Turn Rule

Do not read any file before sending the first visible reply. Send one short
kickoff status, then the Round 1 question form.
