# Phase 3: Locate

**Phase name**: `locate`  **Phase number**: 3  **Timeout**: 1200s

## Objective

Re-run the RX 7900 gate at the consumption boundary, shallow-clone the selected
repository, and rank likely source files from paths, symbols, and Issue terms.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase locate --stop-after locate
```

The engine prints `=== Phase 3/8: locate — STARTING ===`, streams phase status,
emits heartbeats during clone/search, and writes a complete log. Clone URLs
never contain tokens.

## Outputs

- `checkout/`: shallow local Git checkout.
- `phases/03-locate/location-plan.v1.json`: ranked files and evidence.
- `phases/03-locate/hardware-gate.json` and `hardware-gate-report.md`.
- `phases/03-locate/result.json`
- `logs/phase_3_locate.log`

## Completion

DONE reports the candidate-file count. Locate fails if the Issue changed enough
to violate the hardware gate, the clone fails, or no source candidate can be
grounded. Resume from Locate after fixing access; use Screen rewind if the
candidate itself must change.
