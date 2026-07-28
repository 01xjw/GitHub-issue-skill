# Phase 2: Screen

**Phase name**: `screen`  **Phase number**: 2  **Timeout**: 120s

## Objective

Classify every scanned Issue as `exact`, `generic`, `multi_arch`, or `rejected`,
apply the RX 7900 gate, and let the user select one compatible candidate.

## Execution

```bash
radeon-issue resume "{{RUN_DIR}}" --from-phase screen --stop-after screen
```

The STARTING/DONE/FAILED banners, full phase log, and 30-second heartbeat are
engine-owned. Exact RX 7900/gfx1100, compatible generic, and gfx1100-inclusive
multi-architecture reports can proceed. Other AMD gfx, NVIDIA-only, non-Linux,
multi-node, multi-GPU, and over-local-VRAM cases are rejected with reasons.

## Outputs

- `phases/02-screen/candidates.json`
- `phases/02-screen/hardware-gate.json`
- `phases/02-screen/report.md`
- `phases/02-screen/result.json`
- `logs/phase_2_screen.log`

## Completion

The DONE banner reports all four class counts and the selected Issue number.
The selected raw Issue and decision are written to atomic state/history. If the
selection is wrong, resume with `--from-phase screen`; old evidence remains for
audit.
