# Architecture

```
                 ┌──────────────────────────── exilens.site (HTTPS, Cloudflare DNS) ───────────────────────────┐
Browser ─────────▶ Web service: FastAPI (backend/api) + built React SPA (frontend), one origin                  │
  React SPA      │   HttpOnly session cookie, CSRF header, security headers (CSP, HSTS, X-Frame-Options)      │
  (EN/AZ/RU,     │   routers ─▶ domain services (backend/app) ─▶ SQLAlchemy ─▶ PostgreSQL 17 (managed)         │
   dark/light)   │                                                              ▲                              │
                 │ Worker service: backend/monitor.py (same image) ─────────────┘  leases, upserts, deliveries │
                 │   reads sources ─▶ extract ─▶ score ─▶ store ─▶ queue alerts ─▶ deliver (retries)           │
                 └──────────────────────────────────────────────────────────────────────────────────────────────┘
Sources: Telegram (MTProto), Pastebin/Rentry, forum RSS/Atom, GitHub, XposedOrNot, crt.sh, RansomLook, Ransomware.live (approved only), reviewed onion pages (Tor), Brave Search
Alerts:  Telegram bot, signed webhooks (Slack/Discord/SIEM), email (Resend for account mail), Jira
```

## Processes

- **Web service** (`uvicorn api.main:app`): the REST API under `/api/v1` (129 endpoints, see [API.md](API.md)) and the
  built single-page app. No business rules live in the API layer; it validates input, calls the services and shapes
  masked responses. It also runs the operations watch (a background thread under a database lease) that alerts
  platform administrators when the worker stops, and the audit middleware that records every change.
- **Worker** (`python monitor.py --config-env`, same Docker image): runs every due job under a database lease, so
  exactly one process reads each source once per interval. The web service and worker share only the database.
- **Database**: PostgreSQL 17 in production; SQLite for local development and tests. Tables are created additively.

## Collection and matching (`backend/app`)

| Concern | Modules |
| --- | --- |
| Automatic monitoring (platform catalog read once, matched against every verified domain — "fan-out") | `auto_monitoring.py`, `catalog_models.py` |
| Telegram reading and keyword discovery | `collectors/telegram.py`, `collectors/telegram_discovery.py` |
| Forums, pastes, GitHub, Reddit | `collectors/feeds.py`, `forum_http.py`, `pastes.py`, `github_search.py`, `github_public.py`, `reddit.py` |
| Breaches, look-alike certificates, ransomware leak sites, Brave site search | `collectors/breaches.py`, `certificates.py`, `ransomware.py`, `discovery.py` |
| Dark-web intelligence: Ransomware.live, reviewed onion pages through Tor, sightings and confidence (see `docs/DARKWEB.md`) | `darkweb.py`, `darkweb_models.py`, `collectors/ransomware_live.py`, `collectors/onion.py`, `tor_process.py` |
| Workspace-specific sources and scheduling | `source_runner.py`, `workspace_monitoring.py`, `collection.py`, `leases.py` |
| Leak dumps (filtered in the browser, matching lines only) | `leak_dumps.py` |
| Attack surface: email security, subdomain inventory, look-alike domains, takedown requests | `collectors/email_security.py`, `subdomains.py`, `typosquat.py`, `dnsutil.py`, `takedown.py` |
| Response intelligence: playbooks, canary addresses, token formats, new-versus-recycled passwords | `playbooks.py`, `secret_rules.py`, `pwned.py` |
| Extraction, masking, deduplicated storage | `detector.py`, `signals.py`, `pipeline.py` |
| Name variants: confusable skeleton, spacing, digit substitutions, transliteration, legal forms | `name_variants.py` (used by `signals.py`) |
| Document similarity: winnowed shingle fingerprints keyed per workspace (HMAC) | `doc_fingerprint.py`, `intel_models.py` |
| Cross-source correlation into exposure clusters | `correlation.py`, `intel_models.py` (`auto:correlation` worker job) |
| Ownership, classification, scoring | `workspaces.py` (DNS TXT verification), `assessment.py`, `context.py`, `risk.py`, `priority_import.py` |
| Alerts and cases | `context.queue_alert`, `dispatch.py`, `webhooks.py` (Teams Adaptive Cards), `ntfy.py`, `telegram_bot.py`, `cases.py`, `jira.py` |
| Reports | `weekly_report.py`, `reporting.py`, `pdf_report.py`, `overview_data.py`, `threat_export.py` (STIX 2.1, MISP), `response_metrics.py` |
| Operations | `operations.py` (worker watch, heartbeat, overdue checks), `source_health.py` (run history, per-source state), `audit.py` (audit log), `backup.py` (encrypted backups, SigV4 upload), `turnstile.py` |
| Accounts | `workspaces.py`, `browser_session.py`, `mfa.py`, `email_flows.py`, `mailer.py`, `invitations.py`, `google_auth.py`, `legal.py` |
| Platform settings and administrators | `platform_settings.py` (Fernet-encrypted keys), `platform_models.py` |

Isolation: every service resolves the workspace from the authenticated account; queries join through the account's
company, and a finding from a shared source is recorded only against the workspace whose verified domain it names.

## API (`backend/api`)

- `security.py`: session cookie and CSRF, role dependencies (`require_principal`, `require_owner`,
  `require_platform_admin`), gates for forced password change, email verification and required two-factor setup.
- `routers/`: auth, workspace (overview, analysis), findings, assets, bulk assets, sources (including leak dumps and
  automatic coverage), investigations, integrations (alerts, Telegram, Jira, webhook), reports, settings (team,
  invitations, security policy), notifications, onboarding, search, platform (admin console).
- `rows.py`, `analytics.py`, `queries.py`: one classified row set feeds Overview, Findings, Analysis, Reports and
  exports, so every number comes from the same data.
- `main.py`: app factory, request guard (origin, body size, content type), security headers, JSON errors, health check,
  SPA serving.

## Frontend (`frontend/src`)

| Area | Files |
| --- | --- |
| Routing | `App.tsx`: public home page `/`, sign-in and registration, email links, workspace pages, admin console `/admin/*` with its own sign-in |
| API client | `api/client.ts`, `api/endpoints.ts`, `api/types.ts` |
| State | `state/AuthProvider`, `FiltersProvider`, `WorkspaceProvider`, `ThemeProvider` (dark / light / device) |
| Localization | `i18n/I18nProvider.tsx`; catalog = `backend/app/translations.tsv` + `i18n/web.tsv`, checked by `frontend/scripts/i18n-keys.mjs` |
| Design system | `components/ui.tsx`, `Charts.tsx`, `DataTable.tsx`, `Modal.tsx`, `Shell.tsx`; tokens as CSS variables in `index.css` and `tailwind.config.js` (solid surfaces, hairline borders, brand crimson accent, IBM Plex Sans/Mono bundled locally, both themes) |
| Pages | Landing, Overview, Findings, Assets, Sources, Investigations, Alerts, Analysis, Reports, Settings, Admin console |

In-browser processing: `lib/leakDump.ts` (dump filter), `lib/ocr.ts` (pdf.js text layer and Tesseract OCR for
images and scanned pages), `lib/fingerprint.ts` (document fingerprints, same algorithm as `doc_fingerprint.py`).

Fonts, the OCR engine, its WebAssembly core and language data are bundled (`scripts/copy-ocr-assets.mjs` copies them
into `public/ocr` at build); there are no CDN dependencies.

## Deployment

`Dockerfile` builds the SPA in a Node stage and runs the API and SPA in a Python 3.11 image. Production on Northflank:
`exilens-web` (the image) and `exilens-worker` (the same image with `python monitor.py --config-env`), managed
PostgreSQL 17, secrets in a secret group, built from `main` on every merge. DNS on Cloudflare; `www` redirects to the
apex. `docker-compose.yml` runs the same three parts locally (ports bound to 127.0.0.1). CI
(`.github/workflows/ci.yml`) runs the backend on SQLite and PostgreSQL 17 and the frontend checks on every pull request.
