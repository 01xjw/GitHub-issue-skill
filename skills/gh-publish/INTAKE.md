# Intake — gh-publish

## Round 1

Ask together: existing run directory, report-only or Draft PR, and confirmation
of the upstream repository/fork/base boundary.

Status 1/1: `Preparing the final report and optional Draft PR boundary.`

## Rendering rule

Show `fix_confirmed`, changed files, authenticated user, target repo, and that
publication creates a new branch, signed-off commit, fork push, and Draft PR.
Never ask for a token in chat.

Plan summary:

```text
Run: <run-dir>
Verdict: <true|false|null>
Action: local report | Draft PR
Remote: <user fork> → <upstream base>
Force push: never
```

Ask for a separate publication confirmation.
