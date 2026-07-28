# gh-publish

Module 4b: judge completeness, write the PR, and open it as a draft.

## Invoke

```text
Use gh-publish for task gh-vllm-12345.
Use gh-publish and actually open the PR.
Use gh-publish patch-only — I'll submit it myself.
```

## What it does

```
preflight -> draft -> publish
   validation-report.v1 -> solution-report.v1 [-> Draft PR]
```

Default is `draft`: you get the full PR text, risk notes, and compliance
checklist without anything being pushed. Publishing takes its own explicit
confirmation, which `DEMO_MODE=0` does not skip.

## Two rules that are not negotiable

**The PR never claims more than the evidence supports.** If `fix_confirmed` is
`null`, the body says the change is unverified on hardware.
`check_disclosure.py` blocks the draft when a claim outruns the verdict.

**The AI disclosure stays.** De-AI-ing means removing hedging, padding, and
marketing tone. It never means removing the statement that an agent wrote it.
Maintainers are entitled to know what they are reviewing.

## Publishing unverified work is allowed

A `fix_confirmed: null` PR is legitimate when it is labelled as such. Many
useful contributions come from people without the hardware to verify them. What
is not acceptable is presenting unverified work as tested.

## Safety

- Draft PRs only. A human promotes them.
- New branch every time. Never force-push, never reuse a branch with an open PR.
- DCO sign-off from a real git identity, required by most large projects.
- Tokens are never printed, not even in error paths.
- Reads the target repository's `CONTRIBUTING.md` and PR template first.

## If something fails

The work is never lost. A failed push leaves the commit on the local branch; a
failed PR leaves the branch on the remote with a compare URL printed so you can
open it by hand.

## Terminal

This is the last skill. On success it prints the PR URL and hands back to you.
