# Writing a PR a Maintainer Will Accept

An automated PR starts with negative credibility. The way to overcome that is
not better prose — it is verifiable claims and visible limits.

---

## What a maintainer checks first

In roughly this order:

1. Is this a real problem? (link the issue)
2. Does the change address the cause, or hide the symptom?
3. How was it verified?
4. What might it break?
5. Does it follow our conventions?

Answer these in this order and the review is easy. Bury them and the PR gets
closed regardless of correctness.

---

## Structure

```markdown
## Summary
One or two sentences: what was broken, and what this changes. Link the issue.

## Root cause
What actually went wrong, at the level of the code. Not a restatement of the
symptom.

## Change
What the patch does. Name the files and the mechanism.

## Validation
Exactly what was run and what happened. Include what was NOT run.

## Risk
Scope, what could break, what is not covered.

## Disclosure
Prepared with agent assistance.
```

Skip a section only when it genuinely does not apply. An empty Validation
section is itself information — bad information, but honest.

---

## Writing the validation section

This is the section that decides whether the PR is trusted. Match it to
`fix_confirmed` exactly.

**`fix_confirmed: true`**

```markdown
## Validation
Reproduced the failure on gfx942 (ROCm 6.2, rocm/vllm-dev@sha256:abc123) at
10/10 runs before the change; 0/10 after.

Numerical comparison against a CPU fp64 reference over the shapes from the
issue: max relative error 3.2e-3 (bf16, rtol 1e-2). No element exceeded
tolerance.

Affected tests: 47 passed, 0 failed. Throughput within noise of baseline
(median 1,242 vs 1,238 tok/s over 10 runs).
```

**`fix_confirmed: null`**

```markdown
## Validation
Unit tests pass locally (47 passed, 0 failed).

**This change has not been verified on AMD hardware.** No GPU was available,
so the numerical comparison and the before/after reproduction were not run.
The change is consistent with the root cause described above, but a reviewer
with hardware should confirm it before merging.
```

Do not soften that. "Limited testing performed" reads as "some testing on
hardware", which is false.

**`fix_confirmed: false`** — do not open the PR. Go back and fix it.

---

## De-AI-ing without dishonesty

Remove the tells. Keep the facts.

| Replace | With |
|---|---|
| "It is important to note that X" | "X" |
| "This comprehensive fix" | "This fix" |
| "leverages the existing dispatch" | "uses the existing dispatch" |
| "seamlessly integrates" | "integrates" |
| "Additionally, ... Furthermore, ..." | just the sentences |
| "In conclusion" | delete |
| "robust solution" | say what makes it correct |

Structural tells matter as much as words: three-item bullet lists everywhere,
every section the same length, an em-dash in every paragraph, a summary that
restates the headings.

**What never gets removed:** the disclosure, the limits, the unverified status.
Those are the content, not the tells.

---

## Labelling a mitigation

If the change works around the problem rather than fixing it, say so in the
summary, not in a footnote:

```markdown
## Summary
Works around #1234 by falling back to the reference path when the fused
kernel would be selected on gfx1201. This does not fix the underlying kernel
bug; it avoids the path that triggers it.
```

A maintainer who discovers this in review, after being told it was a fix, will
distrust everything else in the PR.

---

## Contribution conventions

Read `CONTRIBUTING.md` before writing anything. Common requirements:

- **DCO sign-off** — `Signed-off-by: Name <email>` in the commit. Enforced by CI
  in most large projects; a missing sign-off blocks the merge.
- **Commit format** — Conventional Commits in some projects, plain imperative in
  others. Do not assume.
- **PR template** — fill it in properly. Deleting the checklist is a common
  automated-PR tell.
- **Issue linkage** — `Fixes #1234` closes on merge; `Refs #1234` does not.
  Use `Refs` when the fix is partial.
- **Test requirement** — many projects require a regression test with a bug fix.
  A fix without one may be rejected on process grounds alone.

---

## Draft, always

Open as a draft. It signals that a human has not yet reviewed it, which is true,
and it keeps the PR out of review queues until someone promotes it.

Never mark it ready-for-review from automation.
