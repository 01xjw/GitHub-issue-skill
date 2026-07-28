# gh-implement

Module 3: build what the plan designed. The first skill that writes code.

## Invoke

```text
Use gh-implement for task gh-vllm-12345.
Use gh-implement and actually apply the patch.
Use gh-implement test-only — the patch is already applied.
```

## What it does

```
preflight -> apply -> test
   implementation-plan.v1 + location-plan.v1 -> change-set.v1
```

## Everything is reversible

Preflight refuses to start on a dirty tree and records a snapshot ref before the
first edit. To undo everything:

```bash
git -C <checkout> reset --hard <snapshot_ref> && git -C <checkout> clean -fd
```

The command is printed at the end of preflight, so you never have to look it up.

## Green is not the same as fixed

A model optimizing for a passing suite can weaken an assertion, widen a
tolerance, add a skip, or shrink an input. Each leaves a trace, and
`check_test_integrity.py` flags all four — once after applying, once after the
full build-and-test cycle, because build steps can modify files too.

Flagged patterns are surfaced for review, not auto-rejected. Some test changes
are legitimate. The point is that a human sees them.

## Reading the quality gate

- `true` — build and tests passed.
- `false` — something failed; read `feedback`.
- `null` — **not run**. Not a pass. Usually means execution was reserved.

And one case worth naming: gate `true` with zero tests selected means nothing
verified the change. Selection comes from the location plan's `test_targets`;
when those are empty, so is the run. Use `TEST_SCOPE=named` to fix that.

## On failure

A failed change set is still a valid contract, and it is what replanning
consumes:

```text
Use gh-fix-plan for task <task_id> in run dir <run_dir> with MODE=replan.
```

Roll back first so the retry starts clean.

## Next

```text
Use gh-validate for task <task_id> in run dir <run_dir>.
```
