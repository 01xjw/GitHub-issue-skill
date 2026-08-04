# gh-publish

A thin interaction layer over the terminal `radeon-issue` Publish and Report
phase. It always writes a local report. A new branch, signed-off commit,
personal-fork push, and Draft PR are created only with explicit `--publish` and
`fix_confirmed=true`.

```bash
radeon-issue resume <run-dir> --from-phase publish --publish
```

Token-bearing URLs, force pushes, and upstream pushes are prohibited.
