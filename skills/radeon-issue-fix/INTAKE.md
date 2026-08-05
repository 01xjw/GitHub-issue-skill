# Guided Intake — Radeon Issue Fix

Enter this intake only after `radeon-issue doctor --mode setup` reports
`READY`. Credentials are configured by the Skill-level Configuration gate, not
as intake answers.

## Round 1

Ask the mode first and then only the fields that mode needs. Present defaults
inline and ask everything in one message.

1. **Mode** — Reviewer, End-to-End, or Interactive.
2. **Reviewer repositories** — built-in preset (`amd-ai`, `inference`, `rocm`)
   and/or one or more explicit `owner/repo`; default window `7` days.
3. **Reviewer target scope** — default to detected Local GPU + local ROCm.
   Offer Another GPU (common choices plus free text such as MI355) and All
   AMD/ROCm hardware. A selected GPU replaces the local GPU scope for that run.
   Reviewer never asks for execution or publication.
4. **End-to-End input** — an existing Reviewer run/report. After local
   eligibility is displayed, ask the user to select one or more record IDs.
   Execution remains off until the user explicitly approves it.
5. **Interactive issue** — one required `owner/repo#number` or Issue URL.
   Default to one phase at a time and report-only publication.
6. **Execution** — for solving modes only: default dry-run; the current product
   executes locally after explicit approval.
7. **Publication** — default report only. A Draft PR is opt-in and still needs
   deterministic validation to confirm the fix.
8. **Run storage** — default timestamped directory.

A first-time Reviewer user only needs to choose a preset and may accept the
detected local target default. A first-time Interactive user only needs to
provide an Issue URL.

Status 1/2: `Checking the selected mode, evidence source, and output boundary.`

## Round 2

Run `radeon-issue doctor --mode <mode>` to check the selected workflow's tools
and hardware. If credential checks have become unready, return to the
Skill-level Configuration gate. Never ask the user to paste an API key or
GitHub token into chat.

Reviewer requires GitHub plus the Implement model for ambiguous semantic
classification; `--deterministic-only` removes that model requirement.
End-to-End and Interactive require both models. The two solving roles exist to
keep one model from approving its own patch: Implement writes the fix, Validate
independently reviews it, and they must use different providers and families.

Status 2/2: `Mode-specific configuration and evidence gates are ready.`

## Rendering rule

Use a compact form. Show defaults inline so the whole form can be accepted as
is. Describe the two risky options by effect: `--execute` runs commands taken
from the issue on this machine, and `--publish` may create a branch, signed-off
commit, fork push, and Draft PR.

## Plan summary:

```text
Plan summary:
  Mode:             reviewer | end-to-end | interactive
  Repository input: <preset and/or owner/repo> | <review-run> | <issue URL>
  Created window:   <days> days
  Reviewer target:  local GPU + ROCm | another GPU | all AMD/ROCm
  Local hardware:   discovery scope | detected eligibility | required target
  Selection:        all review rows | explicit record IDs | specified Issue
  Execution:        none | dry-run | local
  Publication:      report only | Draft PR after evidence pass
  Output:           <run-dir>
  Resume command:   radeon-issue resume <run-dir>
```

Ask for one confirmation after this block. A publication request is not proof
that publication will occur: Phase 8 still requires `fix_confirmed=true`.
