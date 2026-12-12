<div align="center">

<img src="frontend/src/assets/exilens-mark.svg" width="88" alt="EXILENS logo" />

# EXILENS

**Organizational data leak monitoring and early-warning platform**

Finds your company's leaked emails, credentials, documents and brand mentions on Telegram, paste sites, forums,
GitHub, breach databases and dark-web ransomware leak sites, then scores every finding, confirms ownership
and alerts your team automatically.

[exilens.site](https://exilens.site) · [Capstone compliance](docs/CAPSTONE_COMPLIANCE.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Languages](https://img.shields.io/badge/UI-English%20%C2%B7%20Az%C9%99rbaycanca%20%C2%B7%20%D0%A0%D1%83%D1%81%D1%81%D0%BA%D0%B8%D0%B9-e11d48)

</div>

<p align="center">
  <img src="frontend/src/assets/landing/overview-dark.jpg" width="92%" alt="EXILENS overview: risk counters, findings over time and severity distribution" />
</p>

## Why EXILENS

After a breach, stolen data surfaces in public places long before anyone notices: a Telegram channel, a paste, a
forum post, a public repository, a ransomware group's leak site. EXILENS watches those places for the domains a
company has **proved it owns**, and turns raw matches into a short, prioritized list of real exposures.

- **Automatic from day one.** Verify a domain with one DNS TXT record; every source starts checking on its own. No
  servers, scripts or source lists to maintain.
- **High signal.** Entity extraction, ownership checks and a transparent risk score separate real leaks from noise.
- **Safe by design.** Evidence is masked, secrets are fingerprinted in the browser, every workspace is isolated.

## Features

| Area | What it does |
|---|---|
| **Collection** | Public Telegram channels and groups (curated catalog, read every 10 minutes, plus keyword discovery; a search of posts in all public channels is built in but needs Telegram Premium), forum RSS/Atom feeds, paste sites, GitHub code search, Certificate Transparency look-alike domains, known data breaches, **dark-web ransomware leak sites**, uploaded leak dumps |
| **Entity extraction** | Emails, usernames, domains, credential pairs and markers, document fragments, registered secret fingerprints, IPs, project references, cloud tenants, look-alike hosts |
| **Attack surface** | Email security (SPF, DMARC, DKIM, MTA-STS, TLS-RPT), subdomain inventory with takeover checks, registered look-alike domains with MX detection, takedown requests |
| **Ownership** | DNS TXT domain verification; findings are matched only against a workspace's own verified domains and registered assets; analyst attribution review (confirm / reject / needs evidence) |
| **Risk scoring** | Per-finding risk level plus a business-priority and evidence-confidence assessment with a written reason |
| **Early warning** | Telegram, email, signed HMAC webhooks (Adaptive Cards for Microsoft Teams) and ntfy push notifications, each with the first response step; Jira for investigations; cases opened automatically for confirmed exposures |
| **Reporting** | Overview and analysis dashboards with response-time metrics, report filters, CSV, PDF, STIX 2.1 and MISP exports, a weekly exposure summary |
| **Teams & access** | Owner / Analyst roles, email invitations, two-factor sign-in (TOTP + recovery codes), Google sign-in, enforced MFA policy |
| **Platform** | Separate admin console (catalog, providers, email and sign-in settings, workspaces, health), public home page, dark and light themes, English / Azerbaijani / Russian |

### Sources at a glance

| Source | How often | Setup for the customer |
|---|---|---|
| Telegram catalog channels | every 10 minutes | none |
| Telegram global post search (all public channels) | paused: Telegram requires Premium for the collection account | none |
| Forum feeds (catalog) | hourly | none |
| Ransomware leak sites (dark web, via RansomLook) | hourly | none |
| Ransomware.live (second tracker) | hourly, off until its owner's written approval is recorded | none |
| Reviewed onion pages (through Tor, allowlist only) | hourly, off by default | none |
| GitHub code search | every 6 hours | none |
| Known data breaches | daily | add employee emails as assets |
| Certificate Transparency look-alikes | daily | none |
| Email security (SPF, DMARC, DKIM, MTA-STS) | daily | none |
| Subdomains and dangling DNS records | daily | none |
| Registered look-alike domains (public DNS) | daily | none |
| Own Telegram channels, pastes, repositories | 5 minutes – 6 hours by priority | optional |

## Screens

<table>
  <tr>
    <td><img src="frontend/src/assets/landing/findings-dark.jpg" alt="Findings list with masked indicators" /></td>
    <td><img src="frontend/src/assets/landing/analysis-dark.jpg" alt="Analysis dashboard" /></td>
  </tr>
  <tr>
    <td align="center"><b>Findings</b>: masked indicators, risk, exposure state and attribution</td>
    <td align="center"><b>Analysis</b>: timeline, risk distribution and findings by source</td>
  </tr>
  <tr>
    <td colspan="2"><img src="frontend/src/assets/landing/overview-light.jpg" alt="Overview in the light theme" /></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><b>Light theme</b></td>
  </tr>
</table>

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        TG[Telegram]
        FO[Forums RSS]
        PA[Paste sites]
        GH[GitHub]
        CT[Certificate Transparency]
        BR[Breach data]
        RL[Ransomware leak sites]
    end
    W[Worker<br/>monitor.py] -->|collect and match| DB[(PostgreSQL 17)]
    Sources --> W
    W -->|alerts| AL[Telegram · Email · Webhooks · Jira]
    API[FastAPI<br/>backend/api] --> DB
    UI[React SPA<br/>frontend] --> API
```

- **Web** (`backend/api` + `frontend`): one FastAPI process serves the REST API and the built React app from the same
  origin, with cookie sessions, CSRF protection and per-workspace authorization.
- **Worker** (`backend/monitor.py`): reads every source on its schedule under database leases, extracts and scores
  entities, records findings per workspace and delivers alerts with retries.
- **Database**: PostgreSQL 17 in production (SQLite for local development and tests).

More detail in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start

Requirements: Python 3.11, Node.js 20+ and npm (Windows PowerShell shown; nothing is installed globally).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Seed
```

Open <http://127.0.0.1:8000>. The script creates `backend\.venv`, installs dependencies, builds the frontend, seeds
synthetic demo workspaces in a local SQLite file and starts a loopback-only server. Without `-Seed`, choose
**Create a workspace** on the home page.

Frontend development with hot reload (API on :8000, Vite on :5173 proxying `/api`):

```powershell
backend\.venv\Scripts\python.exe backend\tools\run_local.py --port 8000
```

```powershell
cd frontend; npm run dev
```

## Configuration

Copy `.env.example` to `.env` and fill in the values you need. The most important settings:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` / `POSTGRES_*` | PostgreSQL connection |
| `EXILENS_PUBLIC_URL`, `EXILENS_ALLOWED_ORIGINS` | Public address used in emails and allowed browser origins |
| `EXILENS_PLATFORM_ADMINS` | Bootstrap platform administrators (by email); more can be added in the admin console |
| `EXILENS_PLATFORM_ENCRYPTION_KEY` | Fernet key that encrypts provider keys and secrets saved in the admin console |
| `EXILENS_FINGERPRINT_KEY` | Keys document similarity fingerprints per workspace (falls back to the platform key); `EXILENS_DOC_MATCH_*` tune the thresholds |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_SESSION_STRING` | Telegram collection account (worker) |
| `EXILENS_WORKSPACE_TELEGRAM_TOKEN` | Telegram bot that delivers alerts to workspaces |
| `RESEND_API_KEY`, `EXILENS_EMAIL_FROM` | Verification, reset and invitation email (can also be set in the admin console) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in (can also be set in the admin console) |
| `GITHUB_TOKEN` | GitHub code search (can also be set in the admin console) |

Never commit `.env`; every secret has a placeholder in `.env.example`.

## Deployment

```powershell
copy .env.example .env
docker compose --env-file .env up -d --build
```

The `Dockerfile` builds the frontend and runs the API and the SPA on one port; run the same image a second time with
`python monitor.py --config-env` as the worker. Terminate TLS in front of the web service (session cookies are
`Secure` and `__Host-` prefixed). The production site [exilens.site](https://exilens.site) runs this way: a web
service, a worker service and managed PostgreSQL 17, with DNS on Cloudflare.

| Target | Guide |
|---|---|
| Linux server with Docker Compose and a Cloudflare Tunnel (setup, updates, backups, restore) | [deploy/linux/README.md](deploy/linux/README.md) |
| Local demonstration without Docker (synthetic data, SQLite) | [Quick start](#quick-start) |
| Worker sources, schedules, alerts and integrations | [OPERATIONS.md](docs/OPERATIONS.md) |

## Tests

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1
```

| Suite | Count |
|---|---|
| Backend (pytest, offline socket guard; SQLite and PostgreSQL 17) | 456 |
| Frontend unit (Vitest) | 41 |
| End-to-end, visual and accessibility (Playwright + axe, WCAG 2.1 AA, dark and light) | 34 |

Every pull request runs the linters, the backend on SQLite and PostgreSQL 17, and the frontend build and browser
tests in CI. See [TEST_REPORT.md](docs/TEST_REPORT.md).

### Code quality

| Tool | Scope | Command |
|---|---|---|
| Ruff (pyflakes rules) | backend | `cd backend; .venv\Scripts\ruff check .` |
| ESLint + typescript-eslint + React hooks rules | frontend | `cd frontend; npm run lint` |
| TypeScript strict type check | frontend | `cd frontend; npm run typecheck` |
| EditorConfig | whole repository | `.editorconfig` (UTF-8, LF, final newline, 2/4-space indent) |

Install the backend development tools with `pip install -r backend/requirements-dev.txt`. Contribution rules
(branches, commits, pull requests, secrets) are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Project structure

```
├── backend/
│   ├── api/            FastAPI application, routers, security
│   ├── app/            domain services: collectors, extraction, scoring, alerts, reports
│   ├── tools/          local server, offline test runner, demo seeding
│   ├── monitor.py      background worker
│   ├── run_scan.py     one-off operator scans (pastes, Telegram)
│   └── tests/          backend test suite
├── frontend/           React 18 + TypeScript + Vite + Tailwind, Recharts, React Router
│   ├── src/            pages, components, i18n catalog (EN/AZ/RU)
│   └── e2e/            Playwright end-to-end, visual and accessibility tests
├── deploy/linux/       self-hosted deployment: setup, deploy and backup scripts and their guide
├── docs/               architecture, API, operations, dark web, decisions, limitations, test report, team
│   └── history/        working notes kept from development (task board, release and gap reports)
├── evidence/           browser screenshots, Playwright results, accessibility report
├── samples/            sample asset-import files (CSV)
├── scripts/            local start and test runners
├── .github/workflows/  CI: lint, backend (SQLite, PostgreSQL 17), frontend and E2E
├── Dockerfile          multi-stage build: SPA + API on one origin
└── docker-compose.yml  PostgreSQL 17 + web + worker
```

## Team

Six members, each owning one area, with no single lead: decisions are taken together. Areas, responsibilities and
who owns each final MVP requirement: [TEAM.md](docs/TEAM.md).

## Security and responsible use

EXILENS only reads approved public sources and the domains a workspace has verified. It never crawls the dark web
(onion pages are read only from an administrator-reviewed allowlist, through Tor, and that is off by default),
never downloads leaked databases and never stores raw secrets: indicators are masked, registered secrets are
compared by SHA-256 fingerprint computed in the browser, and every query is scoped to one workspace. Dark-web
ransomware data comes from [RansomLook](https://www.ransomlook.io) (CC BY 4.0); see
[DARKWEB.md](docs/DARKWEB.md) for the dark-web module and [OPERATIONS.md](docs/OPERATIONS.md) for operators. See [SECURITY.md](SECURITY.md) for
the full set of controls and how to report a vulnerability.

---

<p align="center">© 2026 EXILENS</p>
