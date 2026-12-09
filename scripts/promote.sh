#!/usr/bin/env bash
# Promote the image currently running in staging to production via a Git commit.
# ArgoCD then shows production as OutOfSync, and a person presses Sync (manual gate).
# Usage: ./promote.sh
set -euo pipefail
cd "$(dirname "$0")/.."

TAG="$(grep -E '^\s+tag:' environments/staging/values.yaml | head -1 | sed -E 's/.*tag: *"?([^" #]+)"?.*/\1/')"
[[ -n "$TAG" ]] || { echo "No staging tag found" >&2; exit 1; }

sed -i -E "0,/^(\s+tag:).*/s//\1 \"${TAG}\"/" environments/production/values.yaml
git add environments/production/values.yaml
git commit -m "Promote kpi-api ${TAG} to production"
echo "Committed. Push it (or open a PR), then sync kpi-api-production in ArgoCD."
