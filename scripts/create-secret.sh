#!/usr/bin/env bash
# Create the API token secret for an environment without it ever touching Git.
# Usage: ./create-secret.sh <namespace>
# The token is generated locally and printed once; store it in your password manager.
set -euo pipefail

NAMESPACE="${1:?usage: $0 <namespace>}"
TOKEN="$(openssl rand -hex 32)"

kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "${NAMESPACE}" create secret generic kpi-api-auth \
  --from-literal=token="${TOKEN}" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "Secret kpi-api-auth created in ${NAMESPACE}."
echo "Token (shown once): ${TOKEN}"
