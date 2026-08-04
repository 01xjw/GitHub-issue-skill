# radeon-issue-fix Skill

The single guided Issue-to-Draft-PR Skill for AMD and ROCm repositories.
Execution is owned by the bundled `radeon-issue` engine. The Skill handles
guided questions, phase status, risk confirmations, and artifact explanations.

```bash
radeon-issue doctor --mode setup
radeon-issue setup
radeon-issue run owner/repo --days 7
radeon-issue resume <run-dir>
```

Dry-run is the default. `--execute` allows reproduction and test commands from
the target repository to run. `--publish` creates a Draft PR only after
independent validation confirms the fix.

See [SKILL.md](SKILL.md) for constraints, [INTAKE.md](INTAKE.md) for guided
questions, and [RUNTIME.md](RUNTIME.md) for variables and resume semantics.
