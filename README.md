# Radeon Issue Agent

A standalone GitHub Issue workflow for AMD and ROCm projects with three modes:

- **Reviewer** performs target-scoped semantic review across one or more
  repositories. It defaults to the detected local GPU and ROCm major.minor,
  while users can replace the GPU target (for example with MI355) or select all
  AMD/ROCm hardware. It writes JSON and Markdown reports; Cursor can
  additionally render the JSON as a Canvas.
- **End-to-End** adds local GPU eligibility to a Reviewer report, lets the user
  select issues, and solves only work that can be reproduced locally.
- **Interactive** takes one user-selected issue through gated Locate,
  Reproduce, Plan, Implement, Validate, and Publish phases.

The repository contains the complete implementation. It does not depend on a
separate service or orchestration pipeline.

## Key properties

- Built-in repository presets and explicit `owner/repo` inputs.
- Exact UTC `created_at` collection windows.
- Bug, Feature Gap, and Feature New classification with quoted evidence,
  difficulty, value, risk, and accepted/deferred/dropped decisions.
- Target-scoped discovery separated from authoritative local GPU eligibility.
- Two isolated model roles: Implement proposes a fix and Validate independently
  reviews it.
- Exact `old_string` to `new_string` structured edits with path and ambiguity
  checks.
- Complete baseline and post-fix commands, tests, output, environment, and
  validation evidence.
- Atomic `progress.json`, `state.json`, and phase results with resume and rewind
  support.
- GitHub publication through the `gh` credential store, a personal fork, a new
  branch, a normal push, and a Draft PR. Token-bearing URLs and force pushes are
  prohibited.

## Scope

This is a local, single-user, sequential workflow:

- Reviewer defaults to local GPU/ROCm scope, but can run without a GPU by using
  an explicit target or `all`.
- End-to-End solves only explicitly selected issues that match the available
  Linux AMD GPU and topology. Other issues receive an explicitly `unverified`
  advisory plan.
- Interactive processes one issue at a time.
- Dry-run is the default. Third-party reproduction and test commands run only
  with `--execute`.
- Publication requires `--publish` and deterministic evidence that sets
  `fix_confirmed=true`.
- The active product supports local execution only. Archived Docker and
  Kubernetes material under `deferred/container-orchestration/` is not part of
  installation, tests, or acceptance.

## Requirements

Required:

- Python 3.11 or newer
- `git`
- [GitHub CLI (`gh`)](https://cli.github.com/)
- Two independent model credentials:
  - two isolated OpenCode provider logins, recommended; or
  - two OpenAI-compatible API endpoints and keys

Reviewer can use an explicit target when no local GPU is available. End-to-End
and Interactive execution require an AMD GPU detectable through KFD sysfs or
`rocminfo`.

Optional:

- [OpenCode](https://opencode.ai/) 1.3 or newer, used as the guided host and the
  recommended role-model backend
- `rocminfo` and `rocm-smi` as hardware-detection fallbacks

The runtime engine otherwise uses only the Python standard library. OpenCode is
not mandatory when both roles use direct APIs.

## Installation

In a Notebook environment where the repository is already provided:

```bash
cd <notebook-provided-repository-root>
./install.sh
export PATH="$HOME/.local/bin:$PATH"
```

No clone, pull, or source synchronization is required inside the Notebook.
`install.sh` completes the project-side preparation.

For a standalone environment:

```bash
git clone https://github.com/01xjw/GitHub-issue-skill.git
cd GitHub-issue-skill
./install.sh
export PATH="$HOME/.local/bin:$PATH"
```

The default installation includes the `radeon-issue-fix` Skill and CLI. Install
the legacy phase-specific Skills only when needed:

```bash
./install.sh --legacy
```

Use symlinks during development:

```bash
./install.sh --link
```

Installed locations:

- `~/.local/bin/radeon-issue`
- `~/.local/share/radeon-issue/`
- `~/.claude/skills/<name>/`
- `~/.cursor/skills/<name>/`
- `~/.cursor/rules/<name>.mdc`

## Recommended OpenCode-guided workflow

The outer OpenCode agent needs one usable model before it can start a
conversation. This is an OpenCode bootstrap step, separate from the two
role-specific model configurations:

```bash
opencode auth login
opencode
```

Then enter:

```text
Use radeon-issue-fix and guide me through setup before doing any issue work.
```

The Skill first runs:

```bash
radeon-issue doctor --mode setup
```

If configuration is incomplete, it pauses and asks the user to run the
following command in another interactive terminal:

```bash
radeon-issue setup
```

The guided setup performs one fixed sequence:

1. Verify GitHub authentication and start `gh auth login` when needed.
2. Configure the **Implement** model and credentials.
3. Configure the **Validate** model with a different provider and family.
4. Run the GPU-independent `doctor --mode setup` gate.

API keys and GitHub tokens must be entered only through terminal authentication
flows. Never paste them into an OpenCode conversation.

After setup completes, return to OpenCode and tell it to continue. The Skill
reruns the setup gate, asks for Reviewer, End-to-End, or Interactive mode, and
then advances one gated phase at a time.

### Authentication isolation

The outer OpenCode agent, Implement, and Validate use separate authentication
and session stores. Implement and Validate are located under:

```text
~/.config/radeon-issue/opencode-implement/
~/.config/radeon-issue/opencode-validate/
```

The two inner roles must use different providers and model families. The outer
agent may reuse one of those provider accounts, but it authenticates in its own
OpenCode store.

When OpenCode is available, setup defaults to isolated OpenCode role logins.
Otherwise it falls back to direct APIs. The backend can also be selected
explicitly:

```bash
radeon-issue setup --backend opencode
radeon-issue setup --backend direct
```

`setup` requires an interactive terminal. Use bootstrap or individual
configuration commands in automation.

## Automated bootstrap

A local bootstrap JSON can import two direct APIs and a GitHub token:

```bash
cp config/bootstrap.example.json config/bootstrap.json
chmod 600 config/bootstrap.json
# Set key/model_id for both APIs and set github.token.
./install.sh
```

To keep credentials outside the repository:

```bash
cp config/bootstrap.example.json ~/.config/radeon-bootstrap.json
chmod 600 ~/.config/radeon-bootstrap.json
./install.sh --config-file ~/.config/radeon-bootstrap.json
```

It can also be imported after installation:

```bash
radeon-issue bootstrap --file ~/.config/radeon-bootstrap.json
radeon-issue auth-detect --repo owner/repository
radeon-issue auth-detect --repo owner/repository --json
```

Bootstrap rules:

1. The document must be JSON using schema `radeon-bootstrap.v2`.
2. The file must deny group and other access, for example mode `0600` or
   `0400`.
3. The installer reads the file in place and never copies or prints it.
4. Non-secret configuration is written to
   `~/.config/radeon-issue/config.yaml`; API keys are written to
   `secrets.env` with mode `0600`; the GitHub token is passed to `gh`.
5. `auth-summary.json` stores only account, model, and repository-permission
   metadata.
6. Implement and Validate must resolve to different providers, models, and
   real key values.
7. Never commit a real bootstrap file.

Automatic endpoint inference supports official OpenAI-compatible identifiers
for DeepSeek, MiniMax, Kimi/Moonshot, OpenAI, and Gemini/Google. Unknown model
identifiers fail instead of guessing a custom gateway.

## Manual configuration

### OpenCode role backends

Run one isolated login for each role:

```bash
radeon-issue configure opencode --role implement
radeon-issue configure opencode --role validate
```

Choose a strong coding model for Implement and an independent reasoning or code
review model for Validate. Their providers and model families must differ.

After `opencode auth login`, setup reads the authenticated provider from the
role's isolated auth store, filters `opencode models` to that provider, and
prints a numbered list. Entering a number selects the complete
`provider/model-id`; an exact ID can still be typed for an API model absent from
the list. OpenCode's registered catalog is not necessarily the provider API's
complete model list, so an unlisted ID is registered in the isolated
`opencode.json` and the catalog is refreshed. The provider API must still
support that exact ID when the first model call runs.

For non-interactive model selection after authentication:

```bash
radeon-issue configure opencode \
  --role implement \
  --model minimax/<coding-model> \
  --family minimax \
  --skip-login

radeon-issue configure opencode \
  --role validate \
  --model deepseek/<reasoning-model> \
  --family deepseek \
  --skip-login
```

### Direct API backends

```bash
radeon-issue configure implement-api
radeon-issue configure validate-api
```

The commands read endpoint, model, family, and API key interactively. API keys
are hidden with `getpass`. In CI, pass each key through stdin:

```bash
printf '%s\n' "$IMPLEMENT_KEY" | \
  radeon-issue configure implement-api \
    --endpoint https://implement.example/v1 \
    --model coder-model \
    --family coder-family \
    --api-key-stdin
```

Validate must use a different endpoint, model, family, and real key value.

### GitHub

Headless device flow:

```bash
radeon-issue configure github
```

The CLI prints a one-time code and asks the user to open
https://github.com/login/device in a browser on their own host. In a Notebook,
it prints the URL instead of trying to launch `xdg-open`; keep the terminal open
until authorization completes. If requesting the code hits a transient network
failure, the CLI can request a new code up to three times without leaving setup.

Token through stdin:

```bash
printf '%s\n' "$GITHUB_TOKEN" | \
  radeon-issue configure github --token-stdin
```

The token is handed to the `gh` credential store and is not copied into the
project configuration.

## Diagnostics

Check credentials and role isolation without requiring a GPU:

```bash
radeon-issue doctor --mode setup
```

After selecting a workflow, run its mode-specific checks:

```bash
radeon-issue doctor --mode reviewer
radeon-issue doctor --mode end-to-end
radeon-issue doctor --mode interactive
```

Each failed check includes a concrete next command. OpenCode is required only
when a configured role uses the OpenCode backend. Diagnostic output never
prints keys or key-derived hashes.

## Workflow modes

Reviewer:

```bash
radeon-issue review --preset amd-ai --repo owner/repo --days 7 \
  --target-gpu local --target-rocm local

# Search for another GPU while retaining local ROCm major.minor
radeon-issue review --preset amd-ai --target-gpu MI355

# Legacy broad review
radeon-issue review --preset amd-ai --target-gpu all --target-rocm all
```

End-to-End:

```bash
radeon-issue solve <review-run>
radeon-issue solve <review-run> --select owner/repo#123 --execute
```

Interactive:

```bash
radeon-issue interactive owner/repo --issue 123
radeon-issue step <run-dir>
radeon-issue approve <run-dir>
```

Legacy single-repository entry point:

```bash
radeon-issue run owner/repo --days 7 --issue 1234
radeon-issue run owner/repo --execute
radeon-issue run owner/repo --execute --publish
```

To launch the complete Skill through an outer OpenCode agent:

```bash
radeon-issue opencode-run owner/repo \
  --model <outer-provider>/<outer-model> \
  --execute
```

Add `--execute` only after allowing commands from the target repository to run
on the host. Add `--publish` only after also allowing a fork push and Draft PR.
Project-level `.opencode/opencode.jsonc` permits Skill loading, questions, and
reads, asks before shell commands, and denies direct OpenCode edits and writes.

## Reproduction gate

Easy, medium, and hard issues use the same rule: **Plan cannot start without a
confirmed baseline reproduction.**

- Bugs must reproduce the original failure.
- Feature Gap and Feature New work must add an expected-behavior test and show
  that the baseline fails because the capability is missing.
- `not_run`, `no_command`, and `not_reproduced` block Plan.
- When the issue has no safe command, Implement may propose a restricted argv
  command.
- Dry-run stops before Plan until the user approves execution.

Continue after approval:

```bash
radeon-issue resume <run-dir> --execute --from-phase reproduce
```

If reproduction still fails, the workflow preserves structured failure
evidence and produces no patch or PR.

## Resume and rewind

Resume at the first failed or incomplete phase:

```bash
radeon-issue resume <run-dir>
```

Rewind while retaining previous artifacts and history:

```bash
radeon-issue resume <run-dir> --from-phase reproduce
radeon-issue resume <run-dir> --from-phase validate --stop-after validate
```

## Architecture

```text
radeon-issue CLI
|-- secure configuration and role isolation
|-- GitHub CLI adapter
|-- ReviewerPipeline -> JSON / Markdown / Cursor Canvas
|-- EndToEndCoordinator -> eligibility -> selection -> child runs/advisories
|-- InteractiveSession -> gate / supplement / edit / approve / rewind
|-- multi-GPU hardware inventory and requirements
|-- atomic, mode-aware RunState
|-- structured patch, static check, build, and test runner
`-- IssuePipeline
    preflight -> locate -> reproduce -> plan -> implement -> validate -> publish
```

Role boundaries:

- **Implement** owns Plan and Implement.
- **Validate** starts with a fresh context and reads only the diff, baseline,
  post-fix results, tests, and environment evidence. It explains deterministic
  validation but cannot override `fix_confirmed`.
- **Reviewer** prefers deterministic screening. Low-confidence cases may reuse
  Implement, but answers require quoted grounding and otherwise fall back to
  deterministic classification.

## Configuration and artifacts

Direct API configuration:

```text
~/.config/radeon-issue/
|-- config.yaml   # endpoint, model, family, and environment names; mode 0600
`-- secrets.env   # API key values; strict mode 0600
```

Each run also writes `agents.runtime.yaml`, which contains only environment
variable names and non-secret model identifiers.

Primary outputs:

```text
Reviewer:
  radeon_review_<n>repos_<timestamp>/report/review-report.v1.json
  radeon_review_<n>repos_<timestamp>/report/review-report.md

End-to-End:
  radeon_solve_<n>issues_<timestamp>/phases/
  radeon_solve_<n>issues_<timestamp>/children/
  radeon_solve_<n>issues_<timestamp>/report/solve-report.md

Issue or Interactive:
  radeon_issue_<owner>__<repo>_<timestamp>/
  |-- config.redacted.json
  |-- env_info.json
  |-- progress.json
  |-- state.json
  |-- checkout/
  |-- phases/
  |-- logs/
  |-- llm-traces/{implement,validate}/
  `-- report/final-report.md
```

Phase results, progress, and state are written through temporary files followed
by atomic replacement.

## Hardware gates

- Reviewer uses a conservative target scope before enrichment: exact GPU,
  same-family, matching ROCm major.minor, and generic Issues are retained.
  Explicit incompatible targets are skipped and reported.
- End-to-End compares issue requirements with every detected local AMD gfx,
  topology, and validation type.
- Only `ready_to_reproduce` work can enter IssuePipeline after user approval.
- Hard or locally unavailable work becomes an explicitly `unverified`
  `plan_only` advisory.
- The legacy `radeon-issue run` path retains its gfx1100 compatibility gate.

## Security model

1. API keys are never accepted as command-line arguments.
2. Logs and LLM traces redact real secret values before writing.
3. Reproduction and test environments remove LLM and GitHub token variables.
4. Shell operators from issues are not executed; test commands use argv arrays.
5. Edits stay inside the checkout and require one exact `old_string` match.
6. GitHub publication requires explicit `--publish` and
   `fix_confirmed=true`.
7. The workflow never force-pushes, overwrites an existing branch, or pushes to
   upstream.

## Skills

The default installation includes only `radeon-issue-fix`, the complete guided
entry point. `./install.sh --legacy` additionally installs:

- `gh-screen` for Preflight, Scan, and Screen
- `gh-locate` for Locate and Reproduce
- `gh-fix-plan` for Plan
- `gh-implement` for Implement
- `gh-validate` for Validate
- `gh-publish` for Publish and Report

All Skills are thin interaction layers over the same engine and share the same
run directory and resume semantics.

## Known limitations

- GitHub collection depends on local `gh` and does not batch-enrich comments
  through GraphQL.
- Locate uses lightweight keyword, symbol, and path ranking rather than a full
  AST or cross-language call graph.
- Automatic reproduction accepts a restricted set of safe command forms.
- OpenAI-compatible gateways must implement `/chat/completions`.
- End-to-End uses a small built-in image catalog; missing entries require user
  input.
- Draft PRs still require human review for repository-specific contribution
  policies.

## Development

```bash
python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
python3 shared/tests/validate_skill.py --all
bash tests/e2e_dry_run.sh
```

Tests use mock GitHub and LLM clients plus temporary local Git repositories.
They do not access public GitHub or create real pull requests.

For production-equivalent OpenCode end-user acceptance, source synchronization,
maintainer red/green validation, exact-commit Pod trials, and sandbox
publication, follow the internal
[real-world validation checklist](REAL-WORLD-VALIDATION-CHECKLIST.md).
