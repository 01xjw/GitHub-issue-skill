# gh-screen

Phase 0 of the GitHub issue-fix pipeline: find issues, triage them, and hand one
downstream as a validated `intake.v1` contract.

## Invoke

```text
Use gh-screen to find ROCm issues worth fixing.
Use gh-screen on vllm-project/vllm.
Use gh-screen to pick a task I can reproduce on this machine.
```

## What it does

```
preflight -> collect -> analyze -> select -> intake.v1
```

`collect` and `analyze` are skipped in the default `review` mode, which reads
the store that already exists. That path needs no token and takes under a
minute.

## Output

- `intake.v1` recorded in a new run directory under `./gh_fix_<task_id>_<ts>/`
- The same handoff in the engine at `artifacts/intake-handoffs/<task_id>.json`
- A `select` review event in the store, so the choice is auditable

## What it will not do

- Auto-select. It ranks and explains; you choose.
- Promote a `deferred` record. That needs the escalation flow.
- Claim an issue is fixable. It has not read the code.

## Reading the candidate table

```
 #  repo                     issue  score  type         hw       title
 1  sgl-project/sglang       29312   0.62  bug          yes      [ROCm/MI300X] Kimi-K2 FP8 MoE ...
```

- `score` — weighted relevance, feasibility, value, and risk. Text-derived only.
- `hw` — whether this machine's GPU architecture matches the issue's target.
  `?` means unknown, not "no".
- `NV` — NVIDIA-only hardware is named in the issue. Often means it is not a
  ROCm bug.

Prefer `hw=yes` when you intend to reproduce locally. A high score with `hw=no`
means a real fix will need hardware you do not have.

## Next

```text
Use gh-locate for task <task_id> in run dir <run_dir>.
```
