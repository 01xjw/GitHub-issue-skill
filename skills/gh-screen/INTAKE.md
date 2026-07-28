# Intake — gh-screen

## Round 1

Ask together: one `owner/repo`, days (default 7), optional Issue number,
timestamped or explicit run directory, and whether to stop after Screen.

Status 1/1: `Preparing the standalone RX 7900 scan and screen boundary.`

## Rendering rule

Never offer a whitelist, multiple repositories, another GPU, or token pasted in
chat. Tell the user that local `gfx1100` and `gh` authentication are mandatory.

Plan summary:

```text
Repository: <owner/repo>
Created window: <days>
Selection: interactive | #number
Output: <run-dir>
Stops after: screen
```

Ask for confirmation, then use `radeon-issue`; do not recreate its logic.
