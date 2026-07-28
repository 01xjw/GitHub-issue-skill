# github-agent-skill

Six installable skills that drive the GitHub issue-to-PR pipeline from
[`github-agent-project`](../github-agent-project).

This repo contains **no pipeline logic**. It is the interaction layer: guided
intake, phase-by-phase execution with visible status, full log capture, contract
validation at every boundary, and explicit confirmation before anything
irreversible. The heavy lifting stays in `github-agent-project`, which this repo
never modifies.

## The six skills

Each maps to one module of the original design and can be invoked on its own.

| Skill | Original module | Produces |
|---|---|---|
| `gh-screen` | Phase 0 — SCREEN | `intake.v1` |
| `gh-locate` | Module 1 — LOCATE & REPRODUCE | `location-plan.v1`, `reproduction-report.v1` |
| `gh-fix-plan` | Module 2 — FIX-PLAN | `implementation-plan.v1` |
| `gh-implement` | Module 3 — CODE-EDIT & TEST | `change-set.v1` |
| `gh-validate` | Module 4a — GPU-EVAL | `validation-report.v1` |
| `gh-publish` | Module 4b — PUBLISH | `solution-report.v1` |

They chain through JSON contracts described in [CONTRACTS.md](CONTRACTS.md).
Run them back to back for a full loop, or jump in at any stage if the upstream
artifact already exists.

## Install

```bash
cd github-agent-skill
./install.sh                 # all six, globally
./install.sh --link          # symlink instead of copy (for development)
./install.sh --only gh-locate
./install.sh --project /path/to/project
```

Installs to `~/.claude/skills/<name>` (Claude Code, OpenCode), symlinks
`~/.cursor/skills/<name>`, and generates `~/.cursor/rules/<name>.mdc` for Cursor.

## Use

Name the skill and the thing you want done:

```text
Use gh-screen to find ROCm issues in vllm-project/vllm worth fixing.
Use gh-locate for task gh-vllm-12345.
Use gh-fix-plan for task gh-vllm-12345.
```

Each skill runs a short guided intake, prints a plan summary, waits for
confirmation, then executes phase by phase.

## Requirements

- `github-agent-project` installed and importable. The skills auto-detect it as
  a sibling directory; override with `GH_PROJECT_ROOT`.
- `GITHUB_TOKEN` (fine-grained) for `gh-screen` and `gh-publish`.
- LLM gateway configured for `gh-fix-plan` and `gh-implement` — verified by
  `github-agent llm-check`.
- Docker for real reproduction and test execution. Optional for dry runs.
- A ROCm GPU for `gh-validate`. Optional; the skill degrades to a documented
  skip.

Run `python3 shared/scripts/gh_env.py --check` to verify all of the above at
once.

## Safety model

Three properties are non-negotiable and enforced in every skill:

1. **Dry-run by default.** Nothing executes third-party code until you pass
   `--execute`. This matches the CLI, whose `--execute` default is empty.
2. **Publishing is a separate decision.** `--execute all` does not imply
   `--publish`. Opening a Draft PR always takes its own confirmation.
3. **Secrets never reach untrusted code.** `gh_env.py --check` warns when tokens
   are present in an environment that will run cloned repository code.

## Layout

```text
github-agent-skill/
  install.sh
  README.md  GUIDE.md  CONTRACTS.md
  shared/
    scripts/          # copied into every skill at install time
      gh_env.py  run_state.py  validate_handoff.py  summarize.py
    tests/
      validate_skill.py
  skills/
    gh-screen/  gh-locate/  gh-fix-plan/
    gh-implement/  gh-validate/  gh-publish/
  tests/
    e2e_dry_run.sh
```

Each skill directory holds `SKILL.md`, `INTAKE.md`, `RUNTIME.md`, `README.md`,
`phases/`, `scripts/`, and `tests/validate.py`.

## Development

Edit under `skills/`, then `./install.sh --link` once so changes take effect
without reinstalling. Validate with:

```bash
python3 shared/tests/validate_skill.py --all
bash tests/e2e_dry_run.sh
```
