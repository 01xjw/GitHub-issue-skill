# Deferred container orchestration

Status: **deferred — not part of the active product**

This directory preserves the previous Docker image catalog/runtime and
Kubernetes deployment work so it can be reconsidered later without leaving
inactive infrastructure in the installed Skill.

## Current boundary

- Active CLI execution is local-only.
- This directory is not copied by `install.sh`.
- CI, unit tests, Skill validation and current real-world validation do not
  execute or parse these files.
- Nothing here is supported by the current Definition of Done.

## Contents

- `runtime/execution.py` — archived image matching and Docker pull/cache logic.
- `runtime/execution-images.json` — archived repo/ROCm/gfx image catalog.
- `deploy/Dockerfile` — archived test image.
- `deploy/k8s/` — archived namespace, Job and workbench manifests.
- `deploy/README.md` — archived deployment procedure.

## Re-enable procedure

Do not copy these files back blindly. First decide the real resource model
(local Docker, SSH, OneClick, Kubernetes, Slurm, or a broker), then:

1. Perform a new threat model and credential review.
2. Define an execution-driver contract separate from the Issue pipeline.
3. Pin images to verified digests and define build/cache ownership.
4. Add explicit user approval before pull/build/submit.
5. Add isolated integration tests outside the current local functional suite.
6. Update `REAL-WORLD-VALIDATION-CHECKLIST.md` and Definition of Done.

The archived code reflects an earlier experiment and may contain assumptions
that are no longer valid for the active three-mode product.
