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

## Three-mode contracts

The primary Skill now exposes three mode-specific workflows while keeping one
artifact discipline:

| Mode | Schema version | Main artifact | Meaning |
|---|---|---|---|
| Reviewer | `review-collection.v1` | `collection.v1.json` | Target-scoped collection with discovered/retained/skipped counts and completeness/errors |
| Reviewer | `review-record.v1` | embedded in report | One issue-evidence-based semantic review retained by the scope |
| Reviewer | `review-report.v1` | `review-report.v1.json` | Self-describing scoped report consumed by Markdown and Cursor Canvas renderers |
| End-to-End | `local-eligibility.v1` | `local-eligibility.v1.json` | Local GPU/topology eligibility layered over, never written into, the review record |
| End-to-End | `solve-selection.v1` | `selection.v1.json` | Explicit user selection |
| End-to-End | `solve-batch.v1` | `solve-batch.v1.json` | Parent refs to one child run per selected executable Issue |
| End-to-End | `advisory-plan.v1` | `advisories/*.json` | Explicitly unverified plan; patch and publication are forbidden |
| Interactive | `interactive-session.v1` | `interactive-session.v1.json` | Cursor/gate, user supplements/edits, execution policy, append-only history |

`review-report.v1` is the source of truth for both `review-report.md` and a
Cursor Canvas. Canvas is a presentation artifact created by the Cursor host;
the Python engine remains portable and does not import Cursor SDK code.

Reviewer target fields are backward-compatible optional v1 additions:
`target_scope`, `skipped`, repository `discovered/scope_skipped`, and
completeness `issues_discovered/issues_scope_skipped`. Semantic relevance never
uses local availability as evidence; End-to-End remains the authoritative
real-local execution gate.

`advisory-plan.v1` and `radeon-implementation-plan.v1` are intentionally
different contracts. Only the latter may feed Implement, and only after a
confirmed baseline reproduction.

Runtime validators live in
`shared/scripts/radeon_issue/screening/contracts.py`,
`shared/scripts/radeon_issue/contracts.py`, and
`shared/scripts/radeon_issue/interactive.py`.
