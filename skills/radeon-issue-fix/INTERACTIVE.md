# Interactive mode contract

Interactive mode is a user-driven view over the deterministic IssuePipeline.
The host Agent displays evidence and routes commands; it never edits files or
runs repository code itself.

## Loop

1. Start with `radeon-issue interactive owner/repo --issue N`.
2. Run exactly one phase with `radeon-issue step <run-dir>`.
3. Display `radeon-issue gate <run-dir>`.
4. Accept one action:
   - `approve` — advance the cursor; the next `step` runs the next phase.
   - `supplement --set KEY=JSON` — add typed paths, symbols, keywords, commands,
     constraints or tests, then rerun the current phase.
   - `edit --edits edits.json` — Implement only; edits are exact
     old_string/new_string objects and pass the same path/snapshot/integrity
     gates as model edits.
   - `reject --to-phase PHASE` — rewind while retaining append-only history.
5. Repeat through Publish.

## Phase panels

- Locate: candidate paths, scores, project profile; supplements may add
  `priority_paths`, `symbols`, or `keywords`.
- Reproduce: argv command arrays and baseline evidence; supplements may replace
  `commands`. Shell strings are forbidden.
- Plan: root cause, approaches, risks, selected approach and validation.
- Implement: structured edits, diff, static checks, build and test reports.
- Validate: baseline/fixed evidence, specialized numerical/performance evidence
  when required, independent explanation and immutable `fix_confirmed`.
- Publish: PR body, changed files and contribution checklist. Publication still
  needs explicit arming and `fix_confirmed=true`.

The session file is `interactive-session.v1.json`. Its history is append-only,
and every state write is atomic. A process can exit at any gate and continue
later with `gate`/`step`.
