# Intake — gh-validate

## Round 1

Ask together: existing run directory, whether execution is armed, timeout, and
whether to rewind Validate.

Status 1/1: `Preparing fresh-context independent validation.`

## Rendering rule

Explain the tri-state result: true needs complete gfx1100 evidence, false means
executed contrary evidence, and null means evidence is missing. The Validate
model cannot override deterministic gates.

Plan summary:

```text
Run: <run-dir>
Phase: validate
Execution evidence: armed | unavailable
Expected verdict: true | false | null
```

Ask for confirmation before running fixed commands.
