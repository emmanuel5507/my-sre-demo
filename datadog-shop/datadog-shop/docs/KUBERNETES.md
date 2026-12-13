# Kubernetes alternative

Compose is the primary path. This alternative uses the same code and images, explicit `ddtrace-run` instrumentation, Kubernetes service DNS, a PostgreSQL PVC, and a node Agent installed with Helm. No admission-controller injection is required. Do not run both lab stacks against the same `env:lab` while comparing graphs; stop Compose first or use distinct environment tags throughout.

## 1. Cluster and images

Use an existing non-production cluster or a local kind cluster. Install `kind`, `kubectl` and Helm if needed. Verify the selected context before applying files:

```powershell
kubectl config current-context
# If creating a new local cluster:
kind create cluster --name trace-coffee
kubectl cluster-info --context kind-trace-coffee
```

Ensure `.env` has `VERSION=1.0.0` and `PAYMENT_VERSION=1.0.0`, then build/load images:

```powershell
python scripts/setup.py --datadog
docker compose build
kind load docker-image trace-coffee-frontend:1.0.0 trace-coffee-gateway:1.0.0 trace-coffee-user:1.0.0 trace-coffee-order:1.0.0 trace-coffee-payment:1.0.0 --name trace-coffee
```

For a remote cluster, push the five images to your registry and replace each image reference in `k8s/app.yaml`; provide imagePullSecrets if required. PostgreSQL and the Agent need registry access too. The local manifests use one replica and default PVC storage class; confirm `kubectl get storageclass` shows a suitable default.

## 2. Secrets without literal keys in shell history

```powershell
kubectl create namespace shop
kubectl create namespace observability
kubectl create secret generic shop-db -n shop --from-file=db_admin_password=.secrets/db_admin_password --from-file=db_app_password=.secrets/db_app_password --from-file=db_monitor_password=.secrets/db_monitor_password
kubectl create secret generic datadog-secret -n observability --from-file=api-key=.secrets/dd_api_key
kubectl create secret generic db-monitor-secret -n observability --from-file=db_monitor_password=.secrets/db_monitor_password
```

These are first-install commands. For existing resources, update them through your secret-management workflow rather than copying values into YAML. Kubernetes Secret objects need RBAC and encryption at rest; base64 encoding is not encryption. Only user/order receive the application password, the database gets its initialization passwords, and Agent gets the monitoring password.

## 3. Install the Agent

```powershell
helm repo add datadog https://helm.datadoghq.com
helm repo update
helm upgrade --install datadog datadog/datadog -n observability -f k8s/datadog-values.yaml
kubectl get pods -n observability
```

Use Agent >=7.75 for the `file.text` backend in these values. Record the chart and image versions from `helm list -n observability` and `helm get values datadog -n observability --all`, then pin the tested chart with `--version`. Helm remains supported; Datadog also recommends the Operator for installations that benefit from its higher-level reconciliation. See [current Kubernetes installation methods](https://docs.datadoghq.com/containers/kubernetes/installation/).

The node Agent listens on host TCP 8126 and UDP 8125; application pods derive `DD_AGENT_HOST` from `status.hostIP`. Keep those ports reachable only from trusted workload networks. On a cluster with NetworkPolicy, allow application egress to node Agent intake, service-to-service ports and PostgreSQL. The configuration does not expose intake via a public Service. Cluster Agent runs Kubernetes State Metrics Core; node Agents collect kubelet/container metrics and logs. PostgreSQL Autodiscovery uses its pod IP and a secret mounted only in Agents, not a plaintext password annotation.

## 4. Deploy and verify

```powershell
kubectl apply -f k8s/app.yaml
kubectl rollout status deployment/postgres -n shop --timeout=180s
kubectl rollout status deployment/frontend -n shop --timeout=180s
kubectl rollout status deployment/gateway -n shop --timeout=180s
kubectl rollout status deployment/user -n shop --timeout=180s
kubectl rollout status deployment/order -n shop --timeout=180s
kubectl rollout status deployment/payment -n shop --timeout=180s
kubectl get pods,svc,pvc -n shop
kubectl port-forward -n shop svc/frontend 8080:8000
```

Keep port-forward running. In another terminal run `python scripts/smoke.py` and `python scripts/load.py --rps 2 --seconds 300`. `port-forward` is suitable for this local lab, not a production ingress.

```powershell
$agentPod = kubectl get pods -n observability -l app=datadog -o jsonpath='{.items[0].metadata.name}'
kubectl exec -n observability $agentPod -c agent -- agent status
kubectl logs -n shop deployment/payment --tail=30
python scripts/provision.py --apply --kubernetes
```

If your chart uses a different Agent pod label, select the node Agent pod name from `kubectl get pods -n observability` and substitute it. Agent APM/logs/postgres sections should report activity; Kubernetes widgets should populate. Missing node metrics may require distribution-specific kubelet settings; inspect Agent status and TLS errors before changing validation settings.

## 5. Faults, rollout and recovery

```powershell
python scripts/fault.py slow-payment
kubectl create configmap faults -n shop --from-file=faults.json=config/faults.json --dry-run=client -o yaml | kubectl apply -f -
```

Projected ConfigMap updates can take a minute or two; files are mounted as a directory, not `subPath`, so updates can propagate. Wait for the new fault to appear in logs or restart the relevant Deployment if immediate application is necessary. Reset the local file and apply the ConfigMap again to recover.

For a release, build/push or kind-load the new immutable image first. Update **both** `DD_VERSION` and `tags.datadoghq.com/version` in the Deployment pod template together with the image, then apply. Changing only a top-level Deployment label does not relabel existing pods. Use `kubectl rollout status` and compare versioned traces. `kubectl rollout undo deployment/payment -n shop` restores the previous template, but does not revert an external ConfigMap fault; reset that separately.

Readiness, liveness and startup probes have distinct purposes. The startup probe allows initialization; liveness checks only the process; readiness also checks the DB on services that use it. App containers drop capabilities, run without root, have read-only roots and `/tmp` emptyDir. PostgreSQL is intentionally a single-instance lab Deployment using `Recreate` and a PVC; use a database operator/managed database, backups and HA for production.

## Cleanup

```powershell
kubectl delete -f k8s/app.yaml
helm uninstall datadog -n observability
```

Deleting `app.yaml` includes the Namespace/PVC and removes lab data. For a completely disposable kind environment use `kind delete cluster --name trace-coffee` instead. Neither command deletes already-ingested Datadog data or its dashboard/monitors.
