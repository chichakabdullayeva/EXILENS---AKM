# Deploying EXILENS on a Linux host

This guide runs the whole stack on one Ubuntu server with Docker Compose: PostgreSQL 17, the web service (API and
React app on one origin) and the worker. Public HTTPS comes from a Cloudflare Tunnel, which connects outbound, so the
server needs no open inbound port except SSH.

The production site [exilens.site](https://exilens.site) uses the same image on a managed platform (a web service, a
worker service and managed PostgreSQL). Use this guide for a self-hosted installation, a pilot or a demonstration
server.

## Requirements

| Item | Minimum |
|---|---|
| Server | Ubuntu 22.04 or 24.04, x86-64 or ARM64, 2 vCPU, 2 GB RAM (4 GB recommended), 20 GB disk |
| Access | SSH as a normal user with `sudo` |
| Domain | A domain whose DNS is managed in Cloudflare |
| Cloudflare | A Zero Trust account (the free plan is enough) to create a tunnel |

## 1. Prepare the server (once)

```bash
git clone https://github.com/exilens-akm/EXILENS.git exilens
cd exilens
bash deploy/linux/setup-vm.sh
```

`setup-vm.sh` installs Docker Engine and Compose from Ubuntu's repositories, enables automatic security updates,
adds 2 GB of swap for image builds and schedules a daily database backup at 03:15 (see [Backups](#backups)).
Log out and back in afterwards so your user's membership of the `docker` group takes effect.

## 2. Create the Cloudflare Tunnel

1. In Cloudflare Zero Trust, open **Networks → Tunnels** and create a tunnel of type **Cloudflared**.
2. Choose the **Docker** connector and copy the token from the command it shows.
3. Add a **public hostname** to the tunnel: your domain (for example `app.example.com`), service type **HTTP**,
   URL `web:8000`. Cloudflare creates the DNS record for you.

## 3. Configure

```bash
cp .env.example .env
cp tunnel.env.example tunnel.env
nano .env
nano tunnel.env
```

In `tunnel.env`, set `TUNNEL_TOKEN` to the token from step 2.

In `.env`, replace the `replace-with…` placeholder and set the values a server deployment needs:

| Variable | Value |
|---|---|
| `POSTGRES_PASSWORD` | A long random password (`openssl rand -base64 32`) |
| `EXILENS_SECURE_COOKIES` | `1` (HTTPS) |
| `EXILENS_ALLOWED_ORIGINS` | Your public origin, for example `https://app.example.com` |
| `EXILENS_PUBLIC_URL` | The same public origin; used in email links |
| `EXILENS_PLATFORM_ADMINS` | Your email address; register that account first, then it opens the admin console |
| `EXILENS_PLATFORM_ENCRYPTION_KEY`, `EXILENS_TELEGRAM_ENCRYPTION_KEY`, `EXILENS_JIRA_ENCRYPTION_KEY` | Fernet keys; generate each with the command shown in `.env.example` and back them up, since saved secrets cannot be decrypted without them |

Everything else is optional and is described next to each variable in `.env.example`. Provider keys (email, Google
sign-in, GitHub, Brave and others) can also be entered later in the admin console under **Settings → Platform**.
Never commit `.env` or `tunnel.env`.

## 4. Start

```bash
./deploy/linux/deploy.sh
```

The script refuses to start while a placeholder is left, or if HTTPS cookies or the allowed origin are missing. It
builds the image, starts the database, web, worker and tunnel containers, waits for `/api/v1/health` and prints the
container status. Open your domain, choose **Create a workspace** and register the administrator account named in
`EXILENS_PLATFORM_ADMINS`.

## Updating

```bash
git pull
./deploy/linux/deploy.sh
```

Database migrations run automatically when the web service starts. Take a backup first (see below).

## Backups

`deploy/linux/backup.sh` writes a compressed `pg_dump` to `backups/` and keeps 14 days; `setup-vm.sh` schedules it
daily, and you can run it by hand at any time:

```bash
./deploy/linux/backup.sh
```

Copy the files off the server regularly (for example with `scp`). The admin console can also upload encrypted
backups to any S3-compatible bucket (Backblaze B2, Cloudflare R2, AWS S3) once its keys are set under
**Settings → Platform**. Such an encrypted backup is restored into an empty database with
`backend/tools/restore_backup.py` (usage in the script), using the same encryption key it was made with.

To restore a backup, stop the application, recreate the database and load the dump. This replaces all current
data, so take a fresh backup first if the current database still matters.

```bash
docker compose --env-file .env stop web worker
docker compose --env-file .env exec -T db psql -U exilens -d postgres \
  -c "DROP DATABASE exilens WITH (FORCE)" -c "CREATE DATABASE exilens OWNER exilens"
gunzip -c backups/exilens-YYYYMMDD-HHMMSS.sql.gz | \
  docker compose --env-file .env exec -T db psql -U exilens -d exilens
docker compose --env-file .env --profile tunnel up -d
```

Use the `POSTGRES_USER` and `POSTGRES_DB` values from `.env` if you changed them.

## Operating

| Task | Command |
|---|---|
| Container status | `docker compose --env-file .env --profile tunnel ps` |
| Web logs | `docker compose --env-file .env logs -f web` |
| Worker logs | `docker compose --env-file .env logs -f worker` |
| Stop everything | `docker compose --env-file .env --profile tunnel down` |

The worker's sources, schedules and alerts are described in [OPERATIONS.md](../../docs/OPERATIONS.md). The admin
console's **Source health** page shows the worker heartbeat, each source's state and the alert backlog.

## Running without Cloudflare

Leave out the `tunnel` profile and put a TLS reverse proxy (for example Caddy or nginx with a certificate) in front of
`127.0.0.1:8000`, which is where Compose publishes the web service. Keep `EXILENS_SECURE_COOKIES=1`: session cookies
are `Secure` and `__Host-` prefixed and need HTTPS.

```bash
docker compose --env-file .env up -d --build
```

## Local demonstration

For a demonstration on a laptop without Docker, use `scripts/start-local.ps1 -Seed` as described in the
[README](../../README.md#quick-start): it seeds synthetic workspaces into a local SQLite file and serves the app on
<http://127.0.0.1:8000>.
