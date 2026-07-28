# Intake — gh-implement

## Round 1

Ask together: existing run directory, whether to rewind Implement, execution
backend, and test timeout.

Status 1/1: `Preparing transactional structured edits and tests.`

## Rendering rule

Explain that the checkout will be modified but originals are snapshotted.
`--execute` controls third-party tests; dry-run still applies model-proposed
edits to the isolated run checkout but does not run repository commands.

Plan summary:

```text
Run: <run-dir>
Phase: implement
Backend: local | Docker
Tests: not run | execute
Timeout: <seconds>
```

Ask for confirmation before rewinding or applying edits.
