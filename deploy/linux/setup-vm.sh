#!/usr/bin/env bash
# One-time preparation of an Ubuntu 22.04/24.04 host (x86 or ARM) for EXILENS.
# Run as a normal sudo user:  bash deploy/linux/setup-vm.sh
# Installs Docker Engine + Compose from Ubuntu's repositories, adds swap, enables automatic security updates
# and a daily database backup. No inbound port other than SSH is needed: Cloudflare Tunnel connects outbound.
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then echo "Run as a normal sudo user, not root." >&2; exit 1; fi
APP_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

echo "== Packages =="
sudo apt-get update -y
sudo DEBIAN_FRONTEND=noninteractive apt-get upgrade -y
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 unattended-upgrades git curl
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
sudo dpkg-reconfigure -f noninteractive unattended-upgrades

echo "== Swap (2 GB) for image builds =="
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== Daily PostgreSQL backup at 03:15 (keeps 14 days) =="
chmod +x "$APP_DIR/deploy/linux/backup.sh" "$APP_DIR/deploy/linux/deploy.sh"
( crontab -l 2>/dev/null | grep -v 'deploy/linux/backup.sh' ; echo "15 3 * * * $APP_DIR/deploy/linux/backup.sh >> $HOME/exilens-backup.log 2>&1" ) | crontab -

echo
echo "Done. Log out and back in (so the docker group applies), then:"
echo "  cd $APP_DIR && cp .env.example .env && cp tunnel.env.example tunnel.env"
echo "  nano .env ; nano tunnel.env"
echo "  ./deploy/linux/deploy.sh"
