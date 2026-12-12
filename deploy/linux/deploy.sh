#!/usr/bin/env bash
# Build and (re)start EXILENS with the Cloudflare Tunnel. Safe to run again after "git pull".
set -euo pipefail
cd "$(dirname "$0")/../.."

for file in .env tunnel.env; do
  [ -f "$file" ] || { echo "Missing $file (copy $file.example and fill it in)." >&2; exit 1; }
done
if grep -q 'replace-with' .env tunnel.env; then
  echo "Replace every 'replace-with…' placeholder in .env and tunnel.env first." >&2; exit 1
fi
grep -q '^EXILENS_ALLOWED_ORIGINS=https://' .env || {
  echo "Set EXILENS_ALLOWED_ORIGINS=https://your-domain in .env (needed behind the tunnel)." >&2; exit 1; }
grep -q '^EXILENS_SECURE_COOKIES=1' .env || { echo "Set EXILENS_SECURE_COOKIES=1 in .env for HTTPS." >&2; exit 1; }

docker compose --env-file .env --profile tunnel up -d --build
docker image prune -f >/dev/null
echo "Waiting for the health check..."
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:${EXILENS_WEB_PORT:-8000}/api/v1/health; then echo; break; fi
  sleep 3
done
docker compose --env-file .env --profile tunnel ps
