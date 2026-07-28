# gh-validate

Module 4a: decide whether the fix actually works, without trusting the
implementer.

## Invoke

```text
Use gh-validate for task gh-vllm-12345.
Use gh-validate and actually run it on the GPU.
Use gh-validate cpu-only — no GPU here.
```

## What it does

```
preflight -> baseline -> verify
   change-set.v1 -> validation-report.v1
```

## Why it is a separate skill

`gh-implement` is rewarded by tests passing. That is a bad incentive for the
same context to also judge whether the fix is real. This skill reads the change
set as evidence, re-reads the test diff independently, and forms its own
verdict.

## Three verdicts

- `true` — ran on target hardware, the original failure is gone, no regression.
- `false` — the failure persists, or a regression appeared.
- `null` — **no evidence gathered**. Not a pass.

`null` is the correct answer whenever there is no GPU or evaluation was
reserved. It does not block publishing, but it does make `gh-publish` mark the
work as needing more validation, which is accurate.

## The baseline matters

Phase 1 checks out the pre-fix revision and reproduces the original failure
there. Without it, two claims are unsupportable: "the failure is gone" and "no
performance regression".

It also catches a common false positive: if the issue does not reproduce
*before* the fix, then a pass afterwards proves nothing.

The tree is always restored to the fixed revision afterwards, including on
failure, via an exit trap.

## Tolerance

Defaults come from the dtype, and `source: heuristic` means exactly that — a
default, not a value chosen for this operator. Reduction length, operator class,
and quantization all move the right answer.

See [`references/TOLERANCE.md`](references/TOLERANCE.md), which also covers
performance measurement: warm up, repeat, report median and p90, and treat
anything under about 5 percent as noise.

## Next

```text
Use gh-publish for task <task_id> in run dir <run_dir>.
```
