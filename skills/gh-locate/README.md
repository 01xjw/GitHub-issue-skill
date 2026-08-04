# gh-locate

A thin interaction layer over the `radeon-issue` Locate and Reproduce phases.
It rechecks hardware gates, shallow-clones the repository, ranks candidate
source files, and produces a safe reproduction argv. Third-party commands do
not run by default.

```bash
radeon-issue resume <run-dir> --from-phase locate --stop-after reproduce
```

Real execution requires explicit `--execute`. The active product supports local
execution only.
