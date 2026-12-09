#!/usr/bin/env bash
# Install ArgoCD into the cluster and register this repository's apps.
# Usage: ./install-argocd.sh   (needs kubectl pointing at the cluster)
set -euo pipefail

ARGOCD_VERSION="${ARGOCD_VERSION:-v2.13.3}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n argocd \
  -f "https://raw.githubusercontent.com/argoproj/argo-cd/${ARGOCD_VERSION}/manifests/install.yaml"

echo "Waiting for ArgoCD to be ready..."
kubectl -n argocd rollout status deploy/argocd-server --timeout=300s

# App of apps: from here on, everything is driven by Git.
kubectl apply -f "${REPO_ROOT}/argocd/root-app.yaml"

echo
echo "Initial admin password:"
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
echo
echo "UI: kubectl -n argocd port-forward svc/argocd-server 8443:443  ->  https://localhost:8443"
