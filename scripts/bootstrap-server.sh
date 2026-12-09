#!/usr/bin/env bash
# Prepare a fresh Ubuntu/Debian server and install a single-node K3s cluster.
# Usage: sudo ./bootstrap-server.sh [K3S_VERSION]
# Idempotent: safe to run again.
set -euo pipefail

K3S_VERSION="${1:-v1.31.4+k3s1}"

log() { printf '\n==> %s\n' "$*"; }

if [[ $EUID -ne 0 ]]; then
  echo "Run as root (sudo)." >&2
  exit 1
fi

log "Updating packages and enabling automatic security patches"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -yq
apt-get install -yq curl ufw fail2ban unattended-upgrades sqlite3
dpkg-reconfigure -f noninteractive unattended-upgrades

log "Hardening SSH (keys only, no root login)"
install -m 0644 /dev/stdin /etc/ssh/sshd_config.d/10-hardening.conf <<'CONF'
PasswordAuthentication no
PermitRootLogin no
KbdInteractiveAuthentication no
CONF
systemctl reload ssh || systemctl reload sshd

log "Configuring the firewall"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp     # HTTP  (Traefik ingress)
ufw allow 443/tcp    # HTTPS (Traefik ingress)
ufw allow 6443/tcp   # Kubernetes API, restrict to your own IP in production
ufw --force enable
systemctl enable --now fail2ban

log "Installing K3s ${K3S_VERSION}"
if ! command -v k3s >/dev/null 2>&1; then
  curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${K3S_VERSION}" sh -s - \
    --write-kubeconfig-mode 0600 \
    --secrets-encryption
fi

log "Waiting for the node to become Ready"
until k3s kubectl get nodes 2>/dev/null | grep -q ' Ready '; do sleep 3; done
k3s kubectl get nodes -o wide

log "Done. Kubeconfig: /etc/rancher/k3s/k3s.yaml"
