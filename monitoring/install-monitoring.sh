#!/usr/bin/env bash
# Install metrics (Prometheus, Grafana, Alertmanager) and logs (Loki + Promtail).
# Usage: ./monitoring/install-monitoring.sh
set -euo pipefail
cd "$(dirname "$0")"

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  -f kube-prometheus-stack-values.yaml --wait

helm upgrade --install loki grafana/loki-stack \
  --namespace monitoring \
  --set promtail.enabled=true --set grafana.enabled=false --wait

echo "Grafana: kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80"
echo "Password: kubectl -n monitoring get secret monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d"
echo "Add Loki as a Grafana data source: http://loki.monitoring:3100"
