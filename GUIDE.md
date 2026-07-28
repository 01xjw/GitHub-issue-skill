# Guide

How to actually run the suite, what each stage costs, and what to do when a
stage stops.

---

## One-time setup

```bash
# 1. The engine must work on its own first.
cd github-agent-project
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/github-agent --help

# 2. Install the skills.
cd ../github-agent-skill
./install.sh

# 3. Verify the skills can reach the engine.
python3 shared/scripts/gh_env.py --check
```

`gh_env.py --check` is the single command that tells you whether the suite is
drivable. It reports the resolved project root, the `github-agent` binary, the
schema directory, token presence, Docker, and GPU. Fix anything it marks
`FAIL` before invoking a skill.

---

## A full loop

Each step is a separate skill invocation. They share one run directory, so you
can stop after any step and resume later.

```text
1.  Use gh-screen to find ROCm issues in vllm-project/vllm.
       -> pick a candidate, get task_id + run_dir

2.  Use gh-locate for task <task_id> in run dir <run_dir>.
       -> location-plan.v1, reproduction-report.v1

3.  Use gh-fix-plan for task <task_id> in run dir <run_dir>.
       -> implementation-plan.v1, you choose a candidate

4.  Use gh-implement for task <task_id> in run dir <run_dir>.
       -> change-set.v1 with a real patch and test results

5.  Use gh-validate for task <task_id> in run dir <run_dir>.
       -> validation-report.v1

6.  Use gh-publish for task <task_id> in run dir <run_dir>.
       -> solution-report.v1 and, after confirmation, a Draft PR
```

Every skill after the first prints the run directory it picked up and the
contracts it found, so you can tell immediately whether it wired itself to the
right upstream state.

---

## Dry run versus armed run

Every execution stage has two levels.

**Dry run (default).** Produces the full plan artifact — commands, container
choice, test selection, tolerances — without running anything from the target
repository. Fast, safe, and enough to review the approach. Artifacts carry
`execution.status = "reserved"`.

**Armed run (`--execute`).** Actually runs. Requires Docker for `gh-locate`,
`gh-implement`, and `gh-validate`.

Review the dry run before arming. The plan artifact shows exactly which commands
would run.

---

## Cost and duration

| Stage | Typical duration | Cost driver |
|---|---|---|
| `gh-screen` fresh scan | 5-20 min | GitHub API pagination across repos |
| `gh-screen` from bundled data | under 1 min | local only |
| `gh-locate` dry | seconds | static file ranking |
| `gh-locate` armed | 2-15 min | shallow clone plus container start |
| `gh-fix-plan` | 1-3 min | LLM calls |
| `gh-implement` dry | seconds | planning only |
| `gh-implement` armed | 5-40 min | patch, build, affected tests |
| `gh-validate` armed | 10-60 min | GPU baseline and fixed runs |
| `gh-publish` | 1-2 min | reads CONTRIBUTING, drafts PR |

Set a wall-clock budget with `--deadline <seconds>` on the armed stages. The
engine's default is 1800s.

---

## When a stage stops

Skills stop rather than guess. Four outcomes, each actionable.

**`BLOCKED — missing upstream contract`**
The named contract was not found. Run the skill that produces it. `CONTRACTS.md`
has the mapping.

**`BLOCKED — execution reserved`**
Expected in a dry run. Re-invoke with `--execute` when you are ready.

**`FAILED — <reason>`**
Something ran and did not work. The full log is at
`<run_dir>/logs/phase_N_<name>.log` — not truncated, unlike the 2000-character
tails the engine inlines into its JSON. Read it before retrying.

**`NEEDS DECISION`**
The skill has candidates but will not pick for you. Common in `gh-fix-plan`
(which fix) and `gh-publish` (whether to open the PR).

---

## Resuming

There is no resume flag and none is needed. State lives in `state.json`, so
resuming is just invoking the next skill against the same run directory:

```text
Use gh-implement for task gh-vllm-12345 in run dir ./gh_fix_gh-vllm-12345_20260728_143000.
```

To redo a stage, invoke it again. The previous handoff copy stays in
`handoffs/` and the new run is appended to `state.json` history.

---

## Reading the artifacts

```bash
SC=~/.claude/skills/gh-locate/scripts
python3 "$SC/summarize.py" --file <run_dir>/handoffs/location-plan.v1.json
python3 "$SC/summarize.py" --run-dir <run_dir>          # everything so far
```

`summarize.py` renders any contract as a short text digest. Use it instead of
reading raw JSON.

---

## Using the engine directly

The skills are a layer, not a wall. Anything they do you can do yourself:

```bash
cd github-agent-project
.venv/bin/github-agent locate --task-id gh-vllm-12345 --output .
.venv/bin/github-agent pipeline --task-id gh-vllm-12345 --execute all --output .
```

The skills will pick up artifacts written this way through resolution step 3
(see `CONTRACTS.md`). Mixing the two is supported.

The reverse also holds: `github-agent pipeline` remains the way to run all six
stages in a single process when you do not want per-stage review.

---

## Cursor, Claude Code, OpenCode

`install.sh` covers all three. Claude Code and OpenCode read
`~/.claude/skills/`. Cursor reads the `~/.cursor/skills/` symlink and the
generated `~/.cursor/rules/<name>.mdc`.

If a skill does not trigger in Cursor, check that the `.mdc` rule exists and
that its `description` matches what you are asking for. The rules are
agent-requested, so phrasing matters — name the skill explicitly when in doubt.
