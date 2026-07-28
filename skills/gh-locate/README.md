# gh-locate

Module 1: find the code behind an issue, and prove the issue is real.

## Invoke

```text
Use gh-locate for task gh-vllm-12345.
Use gh-locate and actually run the reproduction.
Use gh-locate with checkout /home/me/src/vllm.
```

## What it does

```
preflight -> locate -> reproduce
   intake.v1 -> location-plan.v1 + reproduction-report.v1
```

## Dry run versus armed

Default is `plan`: you get the ranked candidates, the matched container, and the
exact reproduction script — with nothing executed. Review it, then re-run with
`MODE=execute` to actually run.

Armed runs clone a third-party repository and execute a script built from issue
text. Use the Docker backend, and run from a shell with no tokens exported.

## The four reproduction outcomes

The engine distinguishes these and so should you:

- `reproduced` — the failure signature appeared. Continue.
- `not_reproduced_env` — wrong environment. Fix it and retry.
- `not_reproduced_fixed` — already fixed upstream. Stop.
- `error` — the harness broke. Nothing was learned.

## Known limits

- **Ranking is lexical.** Filename and content substring matching with symbol
  weighting. No AST, no call graph, no Python-to-C++/HIP binding resolution. A
  top-ranked file is a reading suggestion, not a diagnosis.
- **`cached` checkouts are not revision-checked.** If the issue is
  version-specific, pass an explicit commit.
- **`local` backend is CPU-only by design**, so a GPU-required reproduction can
  never falsely pass there.

## Next

```text
Use gh-fix-plan for task <task_id> in run dir <run_dir>.
```
