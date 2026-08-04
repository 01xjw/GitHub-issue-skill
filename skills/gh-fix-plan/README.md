# gh-fix-plan

A thin interaction layer over the `radeon-issue` Plan phase. It uses only the
Implement API to produce a structured root cause and change plan from Issue,
Locate, and Reproduce evidence. It does not edit code.

```bash
radeon-issue resume <run-dir> --from-phase plan --stop-after plan
```

Output is written to `phases/05-plan/implementation-plan.v1.json`. Previous
plans remain available through run history.
