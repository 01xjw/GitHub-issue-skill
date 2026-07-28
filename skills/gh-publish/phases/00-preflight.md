# Phase 0: Preflight

**Phase name**: `preflight`  **Phase number**: 0  **Timeout**: 300s

## Objective

1. Read the validation verdict and decide what the PR is allowed to claim.
2. Check the remote, the token, and the DCO identity.
3. Read the repository's contribution rules before writing anything.

## Execution

```bash
SKILL_DIR="${HOME}/.claude/skills/gh-publish"
SCRIPTS_DIR="${SKILL_DIR}/scripts"

python3 "$SCRIPTS_DIR/gh_env.py" --check || exit 1
GH_PROJECT_ROOT="$(python3 "$SCRIPTS_DIR/gh_env.py" --print root)"
GH_BIN="$(python3 "$SCRIPTS_DIR/gh_env.py" --print bin)"
GH_PY="$(python3 "$SCRIPTS_DIR/gh_env.py" --print python)"

RUN_DIR="$(python3 "$SCRIPTS_DIR/run_state.py" init --task-id "{{TASK_ID}}" {{RUN_DIR_FLAG}})"
LOGS_DIR="${RUN_DIR}/logs"
mkdir -p "$LOGS_DIR"
export RUN_DIR LOGS_DIR
PHASE_LOG="${LOGS_DIR}/phase_0_preflight.log"

{
set -uo pipefail
echo "[$(date +%T)] === Phase 0/2: preflight — STARTING ==="

# ── Step 1: What is the PR allowed to claim? ───────────────────────────────
echo "[$(date +%T)] [Step 1] Validation verdict..."
VALIDATION="$(python3 "$SCRIPTS_DIR/run_state.py" resolve \
    --run-dir "$RUN_DIR" --task-id "{{TASK_ID}}" --contract validation-report.v1)" || {
    echo "  validation-report.v1 is missing. Run gh-validate first."
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no validation report ==="
    exit 1
}
python3 "$SCRIPTS_DIR/summarize.py" --file "$VALIDATION"

FIX_CONFIRMED="$("$GH_PY" -c "
import json
v = (json.load(open('$VALIDATION')).get('verdict') or {}).get('fix_confirmed')
print('true' if v is True else 'false' if v is False else 'null')
")"
echo "  fix_confirmed = $FIX_CONFIRMED"

case "$FIX_CONFIRMED" in
  true)  echo "  The PR may state the fix is verified on target hardware." ;;
  false) echo "  Validation FAILED. Do not publish. Return to gh-fix-plan."
         echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: validation says not fixed ==="
         exit 1 ;;
  null)  echo "  No hardware evidence. The PR MUST say the change is unverified." ;;
esac

# ── Step 2: Git identity and remote ────────────────────────────────────────
echo "[$(date +%T)] [Step 2] Repository and identity..."
CHECKOUT="$("$GH_PY" -c "
import json
print(json.load(open('$RUN_DIR/config.json')).get('checkout', ''))
")"
[ -n "$CHECKOUT" ] && [ -d "$CHECKOUT" ] || {
    echo "  No checkout recorded. Was gh-implement run for this task?"
    echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no checkout ==="
    exit 1
}

echo "  checkout : $CHECKOUT"
echo "  remotes  :"
git -C "$CHECKOUT" remote -v | sed 's/^/    /'
BASE_BRANCH="$(git -C "$CHECKOUT" symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null \
               | sed 's|^origin/||')"
BASE_BRANCH="${BASE_BRANCH:-main}"
echo "  base     : $BASE_BRANCH"

SIGNOFF_NAME="$(git -C "$CHECKOUT" config user.name || true)"
SIGNOFF_EMAIL="$(git -C "$CHECKOUT" config user.email || true)"
if [ -z "$SIGNOFF_NAME" ] || [ -z "$SIGNOFF_EMAIL" ]; then
    echo "  DCO identity is not set. Most projects reject unsigned commits."
    echo "    git -C $CHECKOUT config user.name  'Your Name'"
    echo "    git -C $CHECKOUT config user.email 'you@example.com'"
    [ "{{MODE}}" = "publish" ] && {
        echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no DCO identity ==="
        exit 1
    }
else
    echo "  sign-off : $SIGNOFF_NAME <$SIGNOFF_EMAIL>"
fi

# ── Step 3: Token, only when publishing ────────────────────────────────────
if [ "{{MODE}}" = "publish" ]; then
    echo "[$(date +%T)] [Step 3] Write access..."
    if gh auth status >/dev/null 2>&1; then
        gh auth status 2>&1 | grep -iE 'account|scopes' | sed 's/^/    /'
    elif [ -n "${GITHUB_TOKEN:-}${GH_TOKEN:-}" ]; then
        echo "    token present in the environment (value not shown)"
    else
        echo "  No token. Publishing needs Contents:write and Pull requests:write."
        echo "  Use MODE=draft or MODE=patch-only instead."
        echo "[$(date +%T)] === Phase 0/2: preflight — FAILED: no write token ==="
        exit 1
    fi
else
    echo "[$(date +%T)] [Step 3] Not publishing; skipping the token check."
fi

# ── Step 4: The project's own rules ────────────────────────────────────────
echo "[$(date +%T)] [Step 4] Contribution rules..."
for candidate in CONTRIBUTING.md CONTRIBUTING.rst .github/CONTRIBUTING.md docs/CONTRIBUTING.md; do
    if [ -f "$CHECKOUT/$candidate" ]; then
        echo "  found: $candidate"
        grep -inE 'sign-?off|DCO|conventional commit|commit message|pull request template|squash|rebase|test.*required' \
            "$CHECKOUT/$candidate" | head -12 | sed 's/^/    /'
        break
    fi
done
for tpl in .github/PULL_REQUEST_TEMPLATE.md .github/pull_request_template.md; do
    [ -f "$CHECKOUT/$tpl" ] && { echo "  PR template: $tpl"; break; }
done

python3 "$SCRIPTS_DIR/run_state.py" init \
    --task-id "{{TASK_ID}}" --run-dir "$RUN_DIR" \
    --set "fix_confirmed=$FIX_CONFIRMED" \
    --set "base_branch=$BASE_BRANCH" >/dev/null

echo "[$(date +%T)] === Phase 0/2: preflight — DONE (fix_confirmed=$FIX_CONFIRMED) ==="
} 2>&1 | tee -a "$PHASE_LOG"
```

## Completion

Report the verdict, what the PR may therefore claim, the remote and base branch,
the sign-off identity, and anything `CONTRIBUTING.md` requires.

If `fix_confirmed` is `null`, state now that the PR will say the change is
unverified. The user should know that before the draft is written, not after.

## Failure Modes

| Symptom | Cause | Fix |
|---|---|---|
| `no validation report` | `gh-validate` has not run | Run it for this task |
| `validation says not fixed` | `fix_confirmed: false` | Do not publish; return to `gh-fix-plan` |
| `no checkout` | run config incomplete | Was `gh-implement` run in this run directory? |
| `no DCO identity` | git user unset | Set `user.name` and `user.email` in the checkout |
| `no write token` | read-only or absent token | Use `draft` or `patch-only`, or export a write token |
