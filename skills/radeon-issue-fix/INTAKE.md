# Guided Intake — Radeon Issue Fix

## Round 1

Ask these questions together:

1. **Repository** — one required `owner/repo`.
2. **Window** — days of newly created open issues; default `7`.
3. **Execution** — dry-run or `--execute`; if executing, local or Docker.
4. **Selection** — interactive candidate choice or a known Issue number.
5. **Publication** — report only, or allow a Draft PR after validation passes.
6. **Run storage** — default timestamped directory or an explicit path.

Status 1/2: `Checking the requested repository, execution boundary, and output.`

## Round 2

Run `radeon-issue doctor`. Never ask the user to paste an API key or GitHub
token into chat. If configuration is missing, direct them to:

```bash
radeon-issue configure implement-api
radeon-issue configure validate-api
radeon-issue configure github
```

Status 2/2: `Configuration and the local gfx1100 gate are ready.`

## Rendering rule

Use a compact form. Show defaults inline, explain that `--execute` runs
untrusted repository commands, and explain that `--publish` may create a branch,
signed-off commit, fork push, and Draft PR.

## Plan summary:

```text
Plan summary:
  Repository:       <owner/repo>
  Created window:   <days> days
  Local hardware:   RX 7900 / gfx1100 required
  Candidate:        interactive | #<number>
  Execution:        dry-run | local | Docker <image>
  Publication:      report only | Draft PR after evidence pass
  Output:           <run-dir>
  Resume command:   radeon-issue resume <run-dir>
```

Ask for one confirmation after this block. A publication request is not proof
that publication will occur: Phase 8 still requires `fix_confirmed=true`.
