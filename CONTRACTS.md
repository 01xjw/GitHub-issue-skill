# Standalone phase contracts

`radeon-issue` owns all contracts and validates required fields whenever a
compatibility resolver consumes an artifact.

| Phase | Schema version | Main artifact |
|---|---|---|
| Locate | `radeon-location-plan.v1` | `location-plan.v1.json` |
| Reproduce | `radeon-reproduction-report.v1` | `reproduction-report.v1.json` |
| Plan | `radeon-implementation-plan.v1` | `implementation-plan.v1.json` |
| Implement | `radeon-change-set.v1` | `change-set.v1.json` |
| Validate | `radeon-validation-report.v1` | `validation-report.v1.json` |
| Publish | `radeon-solution-report.v1` | `solution-report.v1.json` |

Every phase also writes `result.json`. `progress.json` records attempts and
completion; `state.json` records selected Issue, checkout, artifact paths, and
append-only history. All three use atomic replacement.

`run_state.py resolve` validates the resolved artifact's schema version and
required keys before printing the path. An invalid artifact never crosses a
phase boundary.
