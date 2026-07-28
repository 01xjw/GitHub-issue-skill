# Runtime Configuration — gh-publish

Read this after Round 1 answers and before executing any phase.

---

## Required Variables

| Variable | Default | Source |
|----------|---------|--------|
| `TASK_ID` | (required) | Intake Q1 |
| `RUN_DIR` | discovered | Intake Q1, or newest `gh_fix_<task>_*` in CWD |
| `RUN_DIR_FLAG` | `""` | `--run-dir <path>` when the user named one |
| `MODE` | `draft` | Intake Q2 |
| `TARGET_REMOTE` | `origin` | Intake Q3; a fork remote is safer than upstream |
| `BASE_BRANCH` | detected | the repository's default branch |
| `BRANCH_NAME` | `fix/<task_id>` | derived; never an existing branch |
| `DISCLOSURE_STYLE` | `standard` | Intake Q4 |
| `CHECKOUT` | from run config | set by `gh-implement` preflight |
| `SIGNOFF_NAME` | `git config user.name` | required for DCO |
| `SIGNOFF_EMAIL` | `git config user.email` | required for DCO |
| `SKILL_DIR` | `${HOME}/.claude/skills/gh-publish` | fixed installed path |
| `SCRIPTS_DIR` | `{{SKILL_DIR}}/scripts` | derived |
| `GH_PROJECT_ROOT` | auto-detected | `gh_env.py --print root` |
| `GH_BIN` | auto-detected | `gh_env.py --print bin` |
| `GH_PY` | auto-detected | `gh_env.py --print python` |
| `LOGS_DIR` | `{{RUN_DIR}}/logs` | derived |
| `PROGRESS_FILE` | `{{RUN_DIR}}/progress.json` | derived |
| `DEMO_MODE` | `1` | Intake Q5 |

---

## Bootstrap

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-publish"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check || {
    echo "Preflight failed. Fix the FAIL items above."
    exit 1
}

GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
PROGRESS_FILE="${RUN_DIR}/progress.json"
mkdir -p "$LOGS_DIR"
export RUN_DIR LOGS_DIR

echo "Task    : {{TASK_ID}}"
echo "Run dir : $RUN_DIR"
```

---

## Phase Map

| Mode | Phases executed |
|------|----------------|
| `draft` | 0 -> 1 |
| `publish` | 0 -> 1 -> 2 |
| `patch-only` | 0 -> 1, then export a `.patch` |

---

## Working Directory

Engine commands take `--output "$GH_PROJECT_ROOT"`. Git operations run in
`$CHECKOUT`, which is a different directory.

---

## Token Requirements

Publishing needs a token with write access to the target repository. Reading
alone is not enough.

```bash
gh auth status                          # scopes for the CLI path
echo "${GITHUB_TOKEN:+set}"             # presence only, never echo the value
```

Fine-grained tokens need `Contents: write` and `Pull requests: write` on the
target. Classic PATs are rejected by the ROCm organisation.

**Never print a token.** Not in a log, not in an error, not in a summary.

---

## Branch Safety

```bash
BRANCH_NAME="fix/{{TASK_ID}}"

# A colliding branch means a previous attempt exists. Do not reuse or force.
git -C "$CHECKOUT" rev-parse --verify "$BRANCH_NAME" >/dev/null 2>&1 && {
    BRANCH_NAME="fix/{{TASK_ID}}-$(date +%H%M%S)"
    echo "Branch existed; using $BRANCH_NAME"
}
```

Never `push --force`. Never commit onto an existing branch. Never touch the
default branch.

---

## DCO Sign-off

Most large projects require it, and CI enforces it:

```bash
SIGNOFF_NAME="$(git -C "$CHECKOUT" config user.name)"
SIGNOFF_EMAIL="$(git -C "$CHECKOUT" config user.email)"
[ -n "$SIGNOFF_NAME" ] && [ -n "$SIGNOFF_EMAIL" ] || {
    echo "git user.name and user.email must be set for DCO sign-off."
    exit 1
}
git -C "$CHECKOUT" commit -s -m "$COMMIT_MESSAGE"
```

The sign-off must be a real identity. Do not invent one.

---

## Demo Mode

When `DEMO_MODE=1`, pause after each numbered step with a one-line summary and
`Continue` / `Abort`. When `0`, run straight through — **except** the publish
confirmation in Phase 2, which is always interactive regardless of this setting.

---

## Execution Rules

1. Phases run in order. Phase 2 requires Phase 1's draft.
2. One bash call per phase, wrapped in `{ ... } 2>&1 | tee -a "$PHASE_LOG"`.
   - Phase 0: timeout 300s
   - Phase 1: timeout 600s
   - Phase 2: timeout 600s
3. **Phase 2 requires explicit confirmation**, every time, regardless of
   `DEMO_MODE`.
4. Never claim verification the validation report does not support.
5. Never remove the AI disclosure.
6. Draft PRs only.
7. Never force-push; never reuse a branch.
8. Never print a token.
9. On failure after the push: report the branch name so the work is not lost.

---

## Bundled Scripts

```
scripts/check_disclosure.py -- disclosure present, claims match the evidence
scripts/gh_env.py           -- engine discovery + preflight        (shared)
scripts/run_state.py        -- run dir, progress, contract state   (shared)
scripts/validate_handoff.py -- schema validation                   (shared)
scripts/summarize.py        -- artifact digests                    (shared)
references/PR_STYLE.md      -- writing a PR a maintainer will accept
```

If a script is missing:

```
ERROR: Required script missing: {{SCRIPTS_DIR}}/<name>.py
The skill installation is incomplete. Re-run install.sh.
```
