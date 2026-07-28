---
name: gh-publish
description: "Judge whether a fix is complete, draft an honest PR description with AI disclosure, follow the repository's contribution rules, and open a Draft PR after explicit confirmation. Use when asked to publish, open a PR, or write up a fix that gh-validate has assessed."
compatibility: claude-code, opencode
metadata:
  workflow: github-agent
  module: module-4b-publish
  audience: maintainers
  distribution: standalone-skill-repo
---

# gh-publish — Module 4b: Completeness and Publication

The last gate. Judges whether the work is finished, writes the PR description,
checks the repository's contribution rules, and opens a Draft PR — only after
you explicitly say so.

This is the only skill that touches a public repository. Everything before it
was reversible; this is not.

---

## The One Thing You Must Understand

**You are asking a maintainer to spend their time.** A PR that overstates its
evidence costs them more than no PR at all, and it costs the next automated
contribution its credibility.

Two rules follow, and they pull in the same direction:

1. **Never overstate validation.** If `fix_confirmed` is `null`, the PR says
   the change is unverified on hardware. It does not say "tested and working".
2. **Disclose that an agent wrote it.** Not buried, not omitted. Maintainers are
   entitled to know what they are reviewing, and many projects now require it.

"De-AI the writing" means removing the tells — the hedging, the bullet-point
padding, the throat-clearing. It never means hiding the origin.

---

## Pipeline (3 phases)

```
Phase 0: preflight   — completeness, git remote, token scope, CONTRIBUTING
Phase 1: draft       — PR title, body, risks -> solution-report.v1
Phase 2: publish     — branch, commit, push, Draft PR   (explicit confirmation)
```

---

## Hard Constraints (non-negotiable)

1. **Publishing needs its own confirmation.** Never implied by any other flag.
2. **Never claim unearned verification.** The PR's validation section must match
   `validation-report.v1` exactly, `null` included.
3. **Always disclose AI authorship.** Removing the disclosure is out of scope
   for style editing.
4. **Follow the repository's rules.** Read `CONTRIBUTING.md` and the PR
   template. DCO sign-off where required, real commit format, real checklist.
5. **Draft, never ready-for-review.** A human promotes it.
6. **Label a mitigation as a mitigation.** If the change works around the
   problem, the PR says so in the summary, not in a footnote.
7. **Never force-push, never touch an existing branch.** New branch only.

---

## Modes

- `draft` (default): phases 0-1 — completeness plus PR text, nothing pushed
- `publish`: phases 0-2 — creates a branch, commits, pushes, opens a Draft PR
- `patch-only`: phases 0-1, then export a `.patch` file instead of a PR

---

## Guided Intake

See [`INTAKE.md`](INTAKE.md).

**Round 1 questions** (all at once, first turn):
- `Task`: task id and run directory
- `Run plan`: draft / publish / patch-only
- `Target`: fork or upstream branch
- `Disclosure`: which wording the repository expects

Then read [`RUNTIME.md`](RUNTIME.md), run preflight, confirm, execute.

---

## Status Contract

- One short kickoff message before Round 1 questions.
- Print `=== Phase N/2: <name> — STARTING ===` before each phase.
- Print `=== Phase N/2: <name> — DONE ===` with a one-line metric after each.
- Print `=== Phase N/2: <name> — FAILED: <reason> ===` on error, then stop.
- Every phase pipes through `tee` to `{{LOGS_DIR}}/phase_N_<name>.log`.
- Before any network write, print the exact remote, branch, and base.
- Update `{{PROGRESS_FILE}}` at the start and end of each phase.

---

## Files

| File | Purpose |
|------|---------|
| [`INTAKE.md`](INTAKE.md) | Question sets and confirmation block |
| [`RUNTIME.md`](RUNTIME.md) | Variable map, bootstrap, execution rules |
| [`phases/00-preflight.md`](phases/00-preflight.md) | Completeness, remote, token, CONTRIBUTING |
| [`phases/01-draft.md`](phases/01-draft.md) | `report` -> `solution-report.v1` |
| [`phases/02-publish.md`](phases/02-publish.md) | Branch, commit, push, Draft PR |
| [`references/PR_STYLE.md`](references/PR_STYLE.md) | Writing a PR a maintainer will accept |
| `scripts/check_disclosure.py` | Verify the disclosure survived editing |
| `scripts/gh_env.py` | Engine discovery and preflight (shared) |
| `scripts/run_state.py` | Run directory and contract state (shared) |
| `scripts/validate_handoff.py` | Schema validation (shared) |
| `scripts/summarize.py` | Artifact digests (shared) |

---

## Consumes and Produces

- Consumes: `validation-report.v1`
- Produces: `solution-report.v1`, and optionally a Draft PR

---

## Next Skill

None. This is terminal. On success, report the PR URL and hand back to the user
for review.

---

## First-Turn Rule

Do not read any file before sending the first visible reply. Send one short
kickoff status, then the Round 1 question form.
