# Intake — gh-locate

## Round 1

Ask together: existing run directory, dry-run or local execution, and timeout.

Status 1/1: `Preparing Locate and Reproduce in the standalone run.`

## Rendering rule

Warn that `--execute` runs untrusted repository commands and that child
processes receive no configured API or GitHub secrets.

Plan summary:

```text
Run: <run-dir>
Phases: locate → reproduce
Execution: dry-run | local
Timeout: <seconds>
```

Ask for confirmation before resuming from Locate.
