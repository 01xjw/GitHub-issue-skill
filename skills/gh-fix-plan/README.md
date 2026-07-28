# gh-fix-plan

Module 2: propose how to fix the issue. Writes no code.

## Invoke

```text
Use gh-fix-plan for task gh-vllm-12345.
Use gh-fix-plan to replan — the last implementation failed its tests.
```

## What it does

```
preflight -> plan -> review
   location-plan.v1 + reproduction-report.v1 -> implementation-plan.v1
```

## Why it does not write code

Proposing a fix and implementing one are different jobs. Kept separate, the
implementer must build what was designed, and a failure comes back as structured
feedback rather than a quiet redefinition of the goal. Merged, the model
gravitates to whatever is easiest to write and calls that the plan.

## Requires a working LLM gateway

Unlike the earlier stages this genuinely needs a model. Preflight runs
`llm-check` and stops if it fails, because a broken gateway produces template
output that reads like analysis.

## Reading a candidate

- `approach: root_cause_fix` — addresses the defect.
- `approach: mitigation` — guards around it. Legitimate, but must be disclosed
  as a workaround in the PR.
- `risk.level` — driven by kernel involvement, file count, and build-system
  reach.
- `validation.gpu_required` — if a kernel change says `false` here, the plan is
  unverifiable and should be challenged.

## Kernel changes get an extra pass

Any candidate touching `.cu`, `.hip`, `csrc/`, or kernel paths is cross-checked
against [`references/ROCM_PORTING.md`](references/ROCM_PORTING.md): wavefront
width, ballot width, LDS banking, atomic dtype support, hipify-generated files,
and library substitutions.

These are the differences that produce code which compiles, runs, and returns
wrong answers.

## Next

```text
Use gh-implement for task <task_id> in run dir <run_dir>.
```
