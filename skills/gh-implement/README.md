# gh-implement

A thin interaction layer over the `radeon-issue` Implement phase. It applies
uniquely matched structured edits, saves snapshots and the real diff, and runs
argv-based tests when execution is authorized.

```bash
radeon-issue resume <run-dir> --from-phase implement --stop-after implement
```

Test subprocesses do not inherit API or GitHub secrets. Passing tests never
replace independent validation.
