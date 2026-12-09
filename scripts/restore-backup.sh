#!/usr/bin/env bash
# Restore the kpi-api database from one of the nightly backups.
# Usage: ./restore-backup.sh <namespace> [backup-file-name]
# Without a file name, the newest backup is used.
set -euo pipefail

NS="${1:?usage: $0 <namespace> [backup-file]}"
FILE="${2:-}"
APP="$(kubectl -n "$NS" get deploy -l app.kubernetes.io/name=kpi-api -o jsonpath='{.items[0].metadata.name}')"

echo "Scaling ${APP} down so nothing writes during the restore..."
kubectl -n "$NS" scale deploy "$APP" --replicas=0
kubectl -n "$NS" wait --for=delete pod -l app.kubernetes.io/name=kpi-api --timeout=120s || true

IMAGE="$(kubectl -n "$NS" get deploy "$APP" -o jsonpath='{.spec.template.spec.containers[0].image}')"
kubectl -n "$NS" run kpi-restore --rm -i --restart=Never --image="$IMAGE" \
  --overrides="$(cat <<JSON
{"spec":{
  "securityContext":{"runAsUser":10001,"runAsGroup":10001,"fsGroup":10001},
  "containers":[{"name":"kpi-restore","image":"$IMAGE","stdin":true,
    "command":["python","-c","import glob,shutil,sys,sqlite3;f=sys.argv[1] or sorted(glob.glob('/backups/kpi-*.sqlite3'))[-1];f=f if f.startswith('/') else '/backups/'+f;assert sqlite3.connect(f).execute('PRAGMA integrity_check').fetchone()[0]=='ok';[shutil.os.remove(p) for p in glob.glob('/data/kpi.sqlite3*')];shutil.copy(f,'/data/kpi.sqlite3');print('restored',f)","${FILE}"],
    "volumeMounts":[{"name":"data","mountPath":"/data"},{"name":"backups","mountPath":"/backups"}]}],
  "volumes":[{"name":"data","persistentVolumeClaim":{"claimName":"${APP}-data"}},
             {"name":"backups","persistentVolumeClaim":{"claimName":"${APP}-backups"}}]}}
JSON
)"

echo "Scaling ${APP} back up..."
kubectl -n "$NS" scale deploy "$APP" --replicas=1
kubectl -n "$NS" rollout status deploy "$APP" --timeout=120s
