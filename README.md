# k3s-gitops-platform

[![CI/CD](https://github.com/hashim-sherazi/k3s-gitops-platform/actions/workflows/ci.yaml/badge.svg)](https://github.com/hashim-sherazi/k3s-gitops-platform/actions/workflows/ci.yaml)

A small but complete DevOps setup for running a Python service on **K3s**:
Docker image → Helm chart → GitHub Actions CI/CD → GitOps deployment with **ArgoCD**,
plus monitoring, alerting, secrets handling and automated backups.

The service itself, `kpi-api`, is intentionally simple. It stores 5G radio measurements
(RSRP, RSRQ, SINR per cell), the kind of data I collect in my research job on a private
5G campus network, and serves per-cell summaries. The interesting part is everything
around it.

## How it works

```mermaid
flowchart LR
    dev[git push to main] --> ci
    subgraph ci [GitHub Actions]
        t[Unit tests] --> b
        l[ShellCheck, helm lint,<br/>kubeconform] --> b
        b[Build image +<br/>Trivy scan] --> e[E2E test on<br/>K3s in Docker]
        e --> s[Commit new image tag<br/>to environments/staging]
    end
    b -->|push| ghcr[(GHCR)]
    s --> git[(Git repo)]
    git -->|watches| argo[ArgoCD]
    argo -->|auto-sync| stg[kpi-staging]
    argo -->|manual sync after<br/>scripts/promote.sh| prod[kpi-production]
    ghcr --> stg & prod
    stg & prod -->|/metrics| prom[Prometheus + Grafana<br/>Loki for logs]
```

1. **CI** runs unit tests, lints shell scripts and the Helm chart, and validates the rendered
   manifests against the Kubernetes schema.
2. The image is built, scanned with **Trivy** (the build fails on critical CVEs) and pushed to
   GitHub Container Registry, tagged with the commit SHA.
3. An **end-to-end test** starts a real K3s cluster in Docker (k3d), installs the chart, calls
   the API, checks that the auth token is enforced, runs the backup job, restarts the pod and
   checks that the data survived.
4. CI then **commits the new image tag** to `environments/staging/values.yaml`. CI never talks to
   the cluster: ArgoCD notices the commit and syncs staging. Git is the single source of truth,
   and every deployment is a reviewable, revertible commit.
5. **Production** is promoted with `scripts/promote.sh`, which copies the tested staging tag.
   The production app has no auto-sync, so a person approves the rollout in ArgoCD.

## Repository layout

| Path | What it is |
|---|---|
| `app/` | Flask service, tests, multi-stage Dockerfile (non-root user, small runtime image) |
| `charts/kpi-api/` | Helm chart: Deployment, Service, Ingress (Traefik), PVC, backup CronJob, ServiceMonitor, PrometheusRule |
| `environments/` | Per-environment Helm values; the only files CI or a promotion changes |
| `argocd/` | AppProject, one Application per environment, and an app-of-apps root |
| `scripts/` | Server bootstrap, ArgoCD install, secret creation, backup restore, promotion |
| `monitoring/` | kube-prometheus-stack values for K3s, Loki + Promtail install |
| `.github/workflows/ci.yaml` | The whole pipeline |

## Running it

On a fresh Ubuntu server (a small cloud VM or a Raspberry Pi 4/5 with 64-bit OS works):

```bash
sudo ./scripts/bootstrap-server.sh         # updates, SSH hardening, firewall, fail2ban, K3s
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
./scripts/create-secret.sh kpi-production   # API token, generated locally, never in Git
./scripts/install-argocd.sh                 # ArgoCD + app-of-apps -> deploys both environments
./monitoring/install-monitoring.sh          # Prometheus, Grafana, Alertmanager, Loki
```

The GHCR package must be public (or the cluster needs an image pull secret).

Local development without Kubernetes:

```bash
cd app && pip install -r requirements.txt -r requirements-dev.txt
pytest -v
python app.py   # http://127.0.0.1:8080
```

## Design decisions

- **SQLite with one replica and a `Recreate` rollout.** The data lives on a ReadWriteOnce volume
  (K3s `local-path`), so two pods must never write at the same time. This is a deliberate
  trade-off for a small service; scaling out would mean moving to Postgres and switching to
  `RollingUpdate` with more replicas.
- **Backups use SQLite's online backup API** rather than copying the file, so a backup is
  consistent even while the app is writing. Each backup is integrity-checked, old ones are
  rotated, and `scripts/restore-backup.sh` restores the newest (or a chosen) file. The E2E test
  runs the backup job on every commit, so a broken backup fails the pipeline. An alert fires
  if no backup has succeeded for 26 hours.
- **Secrets never enter Git.** The API token is created with `scripts/create-secret.sh` and the
  chart only references it by name (`auth.existingSecret`). K3s is installed with
  `--secrets-encryption`, so secrets are encrypted at rest. For a team setup, the next step
  would be Sealed Secrets or External Secrets so secrets can also be managed through GitOps.
- **Hardened pods.** Non-root user, read-only root filesystem, all Linux capabilities dropped,
  no privilege escalation, `RuntimeDefault` seccomp profile.
- **Health checks that mean something.** `/healthz` (liveness) only checks the process;
  `/readyz` (readiness) checks the database, so a pod that cannot reach its data stops
  receiving traffic instead of being restarted in a loop.
- **No extra dependency for metrics.** The app writes the Prometheus text format itself; the
  chart ships alert rules for downtime, 5xx error rate, rejected input and missing backups.

## Possible next steps

- Sealed Secrets for GitOps-managed secrets
- cert-manager + Let's Encrypt for automatic TLS on the Traefik ingress
- Renovate to keep image and chart versions up to date
- Postgres (CloudNativePG) to allow more than one replica
- Off-site backup copies (S3-compatible storage) instead of a second local volume
