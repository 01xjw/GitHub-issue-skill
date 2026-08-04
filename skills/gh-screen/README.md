# gh-screen

A thin interaction layer over the `radeon-issue` Preflight, Scan, and Screen
phases. It accepts one `owner/repo`, scans open issues created during the last
seven days by default, and applies the local gfx1100 eligibility and candidate
selection gates.

```bash
radeon-issue run owner/repo --days 7 --stop-after screen
```

Artifacts are written under `phases/01-scan/`, `phases/02-screen/`, and `logs/`
in the run directory.
