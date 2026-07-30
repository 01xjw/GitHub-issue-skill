# Kubernetes deployment steps

## 1. Build and push the image

From the repository root (build context must be the root, not `deploy/`):

```bash
export REGISTRY=docker.io/<your-user>       # nodes must be able to pull this
export TAG=0.1.0

docker build -f deploy/Dockerfile -t "$REGISTRY/radeon-issue-skill:$TAG" .
docker push "$REGISTRY/radeon-issue-skill:$TAG"
```

Substitute the placeholder in every manifest:

```bash
sed -i "s|REGISTRY/radeon-issue-skill:0.1.0|$REGISTRY/radeon-issue-skill:$TAG|g" \
  deploy/k8s/*.yaml
```

Bump `TAG` on every rebuild. Reusing a tag with `imagePullPolicy: IfNotPresent`
silently keeps the old image on the node.

## 2. Create the namespace, identity, storage, and fixtures

```bash
export KUBECONFIG=/path/to/kubeconfig.yaml
kubectl apply -f deploy/k8s/00-base.yaml
```

Then create the credential secret (do not commit real values):

```bash
kubectl -n radeon-issue create secret generic radeon-issue-credentials \
  --from-literal=GITHUB_TOKEN="$GITHUB_TOKEN" \
  --from-literal=IMPLEMENT_API_KEY="$IMPLEMENT_KEY" \
  --from-literal=VALIDATE_API_KEY="$VALIDATE_KEY" \
  --dry-run=client -o yaml | kubectl apply -f -
```

## 3. Run the self-test Job (no credentials, no GPU, no network)

```bash
kubectl apply -f deploy/k8s/10-selftest-job.yaml
kubectl -n radeon-issue logs -f job/radeon-issue-selftest
```

Pass condition: `=== SELFTEST PASSED ===`, with all unit/mode tests and the
skill validator passing. This covers Reviewer, eligibility/coordinator,
Interactive session state, and the full Issue pipeline with mocked GitHub/models.

## 4. Start the workbench for interactive runs

```bash
kubectl apply -f deploy/k8s/20-workbench.yaml
kubectl -n radeon-issue rollout status deploy/radeon-issue-workbench
kubectl -n radeon-issue exec -it deploy/radeon-issue-workbench -- bash
```

## 5. Configure inside the pod

`radeon-issue setup` and `configure opencode` are interactive and need a browser,
so in-cluster testing uses the direct API backend with credentials piped from the
mounted secret:

```bash
printf '%s\n' "$GITHUB_TOKEN" | radeon-issue configure github --token-stdin

printf '%s\n' "$IMPLEMENT_API_KEY" | radeon-issue configure implement-api \
  --endpoint https://implement.example/v1 \
  --model <coding-model> --family <family-a> --api-key-stdin

printf '%s\n' "$VALIDATE_API_KEY" | radeon-issue configure validate-api \
  --endpoint https://validate.example/v1 \
  --model <review-model> --family <family-b> --api-key-stdin

radeon-issue doctor --mode reviewer
radeon-issue doctor --mode end-to-end
```

`doctor` must report READY. The two roles must differ in endpoint, model, family,
and key value, or configuration is rejected.

## 6. Exercise the three modes

```bash
cd /work/runs 2>/dev/null || mkdir -p /work/runs && cd /work/runs

radeon-issue review --repo owner/repo --days 7
REVIEW_RUN=$(ls -dt radeon_review_* | head -1)
radeon-issue solve "$REVIEW_RUN"

# Faked GPU is for control-flow testing only; do not --publish.
radeon-issue interactive owner/repo --issue 123 --target-arch gfx1100
INTERACTIVE_RUN=$(ls -dt radeon_interactive_* | head -1)
radeon-issue step "$INTERACTIVE_RUN"
radeon-issue gate "$INTERACTIVE_RUN"

cat "$REVIEW_RUN/report/review-report.md"
```

Artifacts persist on the PVC, so deleting the pod does not lose them.

## 7. Real hardware (only layer that yields publishable evidence)

```bash
kubectl apply -f deploy/k8s/30-gpu-workbench.yaml
```

Optionally add a `nodeSelector` for the desired gfx and always adjust
`supplementalGroups` to the real node. This pod mounts no fake `rocminfo`;
End-to-End reads the scheduled node's real KFD topology.

## Constraints

- **Never pass `--publish` from steps 3–6.** The fake `rocminfo` fixture makes
  control-flow gates pass, but the resulting evidence is not valid GPU evidence.
- Use `--backend local` in-cluster. The pod is already the sandbox; `--backend
  docker` would require docker-in-docker and handing over the socket, which
  the project security model forbids.
- Do not mount a cluster-admin kubeconfig into these pods. The included
  ServiceAccount is namespace-scoped and is not even auto-mounted.
- One writer per PVC: the workbench uses `strategy: Recreate`, and the self-test
  Job should not run at the same time as a workbench run.
- If a tool fails because the root filesystem is read-only, set
  `readOnlyRootFilesystem: false` on that container rather than widening
  anything else.
