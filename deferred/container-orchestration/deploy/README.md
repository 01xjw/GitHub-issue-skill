# Archived Kubernetes deployment experiment

This procedure is preserved for reference only. It is not part of the active
product and must not be used without following the re-enable review in the
parent `README.md`.

The archived workflow previously:

1. Built `deploy/Dockerfile` and pushed it to a registry.
2. Applied `k8s/00-base.yaml` for namespace/RBAC/PVC/secrets/fake GPU.
3. Ran `k8s/10-selftest-job.yaml`.
4. Started `k8s/20-workbench.yaml` for fake-hardware control-flow tests.
5. Started `k8s/30-gpu-workbench.yaml` for a real AMD GPU.

Original command shape:

```bash
docker build -f deploy/Dockerfile -t REGISTRY/radeon-issue-skill:TAG .
docker push REGISTRY/radeon-issue-skill:TAG
kubectl apply -f deploy/k8s/00-base.yaml
kubectl apply -f deploy/k8s/10-selftest-job.yaml
kubectl apply -f deploy/k8s/20-workbench.yaml
kubectl apply -f deploy/k8s/30-gpu-workbench.yaml
```

Known constraints retained from the experiment:

- Never mount a cluster-admin kubeconfig into a workflow pod.
- Never expose docker.sock or use Docker-in-Docker for the Issue pipeline.
- Fake `rocminfo` output is never valid publication evidence.
- One writer per PVC.
- GPU device nodes require the owning render/video GIDs.
- Image tags must be resolved to verified digests.

These manifests are not parsed by current CI and may require API-version,
security-policy and device-plugin changes before future use.
