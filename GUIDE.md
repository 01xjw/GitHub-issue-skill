# Quick Guide

See [README.md](README.md) for complete installation, configuration, security,
and architecture details.

## Recommended first run

```bash
./install.sh
export PATH="$HOME/.local/bin:$PATH"
opencode auth login
opencode
```

Enter this prompt in OpenCode:

```text
Use radeon-issue-fix and guide me through setup before doing any issue work.
```

The Skill runs `radeon-issue doctor --mode setup` first. When configuration is
incomplete, it asks the user to run `radeon-issue setup` in another interactive
terminal. That command configures GitHub, Implement, and Validate. The Skill
does not ask for a key or token in chat and does not start issue intake until
the setup gate is ready.

## Automated bootstrap

```bash
cp config/bootstrap.example.json config/bootstrap.json
chmod 600 config/bootstrap.json
# Set key/model_id for both APIs and set github.token.
./install.sh
radeon-issue auth-detect --repo owner/repository
```

`install.sh` infers provider, endpoint, and family from each `model_id`. The
private bootstrap file is ignored by Git and is never copied into a Skill.

## Modes

```bash
# Reviewer: local GPU/ROCm scope by default; use --target-gpu MI355 or all
radeon-issue review --preset amd-ai --repo owner/repo \
  --target-gpu local --target-rocm local

# End-to-End: select locally eligible issues from a Reviewer run
radeon-issue solve <review-run> --select owner/repo#123

# Interactive: process one issue through explicit phase gates
radeon-issue interactive owner/repo --issue 123
radeon-issue step <run-dir>
radeon-issue approve <run-dir>
```

Mode-specific diagnostics:

```bash
radeon-issue doctor --mode reviewer
radeon-issue doctor --mode end-to-end
radeon-issue doctor --mode interactive
```

Implement and Validate use isolated OpenCode authentication stores. Validate
must use a different provider and model family. Direct API backends remain
available through `configure implement-api` and `configure validate-api`.

## Execution and publication

The default is dry-run. `--execute` allows reproduction and test commands from
the target repository to run on the host. `--publish` additionally allows a
fork push and Draft PR, but only after independent validation produces
`fix_confirmed=true`.

## Resume

```bash
radeon-issue resume <run-dir>
radeon-issue resume <run-dir> --from-phase reproduce
```

Complete logs are stored under `<run-dir>/logs/`, structured evidence under
`<run-dir>/phases/`, and the final summary under
`<run-dir>/report/final-report.md`.

Reviewer source data is
`<run-dir>/report/review-report.v1.json`; Markdown is written beside it. Cursor
Canvas is only a rendering of that JSON and is never the sole output.
