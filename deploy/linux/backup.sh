#!/usr/bin/env bash
# Compressed pg_dump of the EXILENS database into ./backups, keeping 14 days. Copy backups off the VM regularly.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a; . ./.env; set +a
mkdir -p backups
chmod 700 backups
file="backups/exilens-$(date -u +%Y%m%d-%H%M%S).sql.gz"
docker compose --env-file .env exec -T db pg_dump -U "${POSTGRES_USER:-exilens}" -d "${POSTGRES_DB:-exilens}" --no-owner | gzip > "$file"
chmod 600 "$file"
find backups -name 'exilens-*.sql.gz' -mtime +14 -delete
echo "Backup written: $file"
