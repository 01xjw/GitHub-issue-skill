# Phase 2: Publish

**Phase name**: `publish`  **Phase number**: 2  **Timeout**: 600s
**Only when** `MODE=publish`.

## Objective

1. Get explicit, informed confirmation.
2. Create a branch, commit with sign-off, push.
3. Open a Draft PR and report the URL.

## This Phase Is Not Reversible

Everything before this was a git reset away. A pushed branch and an open PR are
public and visible to the maintainers.

## Execution — Step 1: Confirmation (mandatory)

Not skippable by `DEMO_MODE=0`. Print exactly this, filled in, and wait:

```
About to publish to a public repository.

  Repository : <owner/name>
  Remote     : <remote> (<url>)
  Base       : <base_branch>
  New branch : <branch_name>
  Commits    : 1, signed off by <name> <email>
  PR state   : Draft
  Files      : <n> changed, +<a>/-<d>

  Validation : fix_confirmed=<value>
  The PR body states: "<the exact validation sentence from the draft>"

This creates a public branch and a public pull request. It cannot be undone
from here -- closing a PR leaves it visible in the repository history.
```

Ask `Publish now` / `Show me the body again` / `Cancel`.

When `fix_confirmed` is not `true`, add before the question:

```
Note: this fix has not been verified on target hardware. The PR says so
plainly. Maintainers accept unverified contributions when they are labelled;
they do not accept unlabelled ones.
```

## Execution — Step 2: Branch, commit, push

```bash
PHASE_LOG="${LOGS_DIR}/phase_2_publish.log"
python3 "$SCRIPTS_DIR/run_state.py" phase-start --run-dir "$RUN_DIR" --phase publish

{
set -uo pipefail
echo "[$(date +%T)] === Phase 2/2: publish — STARTING ==="

# ── Step 1: A fresh branch, never an existing one ──────────────────────────
BRANCH_NAME="fix/{{TASK_ID}}"
if git -C "$CHECKOUT" rev-parse --verify "$BRANCH_NAME" >/dev/null 2>&1; then
    BRANCH_NAME="fix/{{TASK_ID}}-$(date +%H%M%S)"
    echo "  branch existed; using $BRANCH_NAME"
fi

echo "[$(date +%T)] [Step 1] Creating $BRANCH_NAME..."
git -C "$CHECKOUT" checkout -b "$BRANCH_NAME" || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase publish --reason "cannot create branch"
    echo "[$(date +%T)] === Phase 2/2: publish — FAILED: branch ==="
    exit 1
}

# ── Step 2: Commit with DCO sign-off ───────────────────────────────────────
echo "[$(date +%T)] [Step 2] Committing..."
COMMIT_MSG="$("$GH_PY" -c "
import json
sol = json.load(open('$RUN_DIR/handoffs/solution-report.v1.json'))
print((sol.get('pr_draft') or {}).get('title', 'fix: automated fix'))
")"

git -C "$CHECKOUT" add -A
git -C "$CHECKOUT" commit -s -m "$COMMIT_MSG" || {
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase publish --reason "commit failed"
    echo "[$(date +%T)] === Phase 2/2: publish — FAILED: commit ==="
    exit 1
}
COMMIT_SHA="$(git -C "$CHECKOUT" rev-parse HEAD)"
echo "  commit: $COMMIT_SHA"
git -C "$CHECKOUT" --no-pager log -1 --format='    %s%n    %b' | head -5

# ── Step 3: Push ───────────────────────────────────────────────────────────
# Plain push only. Never --force: a force push can destroy someone else's work.
echo "[$(date +%T)] [Step 3] Pushing to {{TARGET_REMOTE}}..."
git -C "$CHECKOUT" push -u "{{TARGET_REMOTE}}" "$BRANCH_NAME" 2>&1 | tail -5 || {
    echo "  Push failed. Common causes: no write access to {{TARGET_REMOTE}},"
    echo "  token missing Contents:write, or the remote rejected the ref."
    echo "  The commit is safe locally on branch $BRANCH_NAME."
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase publish --reason "push rejected"
    echo "[$(date +%T)] === Phase 2/2: publish — FAILED: push ==="
    exit 1
}
} 2>&1 | tee -a "$PHASE_LOG"
```

## Execution — Step 3: Open the Draft PR

```bash
{
set -uo pipefail
echo "[$(date +%T)] [Step 4] Opening the Draft PR..."

"$GH_PY" -c "
import json
sol = json.load(open('$RUN_DIR/handoffs/solution-report.v1.json'))
open('$RUN_DIR/pr_body.md', 'w').write((sol.get('pr_draft') or {}).get('body_markdown', ''))
"

# --draft is not optional. A human promotes it after review.
PR_URL="$(gh pr create \
    --repo "$TARGET_REPO" \
    --base "$BASE_BRANCH" \
    --head "$BRANCH_NAME" \
    --title "$COMMIT_MSG" \
    --body-file "$RUN_DIR/pr_body.md" \
    --draft 2>&1 | tail -1)" || {
    echo "  PR creation failed: $PR_URL"
    echo "  The branch is pushed, so you can open it manually:"
    echo "    https://github.com/$TARGET_REPO/compare/$BASE_BRANCH...$BRANCH_NAME"
    python3 "$SCRIPTS_DIR/run_state.py" phase-fail --run-dir "$RUN_DIR" \
        --phase publish --reason "pr creation failed"
    exit 1
}

echo "  PR: $PR_URL"

python3 "$SCRIPTS_DIR/run_state.py" init \
    --task-id "{{TASK_ID}}" --run-dir "$RUN_DIR" \
    --set "pr_url=$PR_URL" \
    --set "branch=$BRANCH_NAME" \
    --set "commit_sha=$COMMIT_SHA" >/dev/null

python3 "$SCRIPTS_DIR/run_state.py" phase-done --run-dir "$RUN_DIR" \
    --phase publish --metric "$PR_URL"
echo "[$(date +%T)] === Phase 2/2: publish — DONE ($PR_URL) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Print exactly this:

```
Published.

  PR:      <pr_url>  (Draft)
  Branch:  <branch_name>
  Commit:  <commit_sha>
  Base:    <owner/name>:<base_branch>

  Validation stated in the PR: fix_confirmed=<value>

Next:
  1. Review the PR yourself before promoting it out of draft.
  2. Watch CI; a lint or DCO failure is common on a first contribution.
  3. Promote to ready-for-review when you are satisfied.

Nothing further is automated. The PR is yours now.
```

## Failure Recovery

| Failure | State | Recovery |
|---|---|---|
| branch creation | nothing pushed | free to retry |
| commit | branch exists, nothing committed | check for staged changes, retry |
| push | commit is local | fix the token or remote, `git push -u <remote> <branch>` |
| PR creation | branch is pushed | open it manually via the compare URL printed above |

The work is never lost. After a push failure the commit is still on the local
branch, and after a PR failure the branch is already on the remote.

## Idempotency

Re-running this phase creates a *new* timestamped branch rather than reusing the
old one. That avoids force-pushing over a branch a maintainer may already be
looking at, at the cost of leaving a stale branch behind. Delete the unused one
manually.

Never `git push --force`, and never reuse a branch that already has a PR.
