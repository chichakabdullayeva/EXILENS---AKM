# Team

EXILENS is built by a team of six. Each member owns one area of the system: they review changes in it, keep its
tests green and present it at the defence. There is no project lead: every area has the same weight, and decisions
about architecture, scope and releases are taken together by the team.

| # | Member | Role | Area |
|---|---|---|---|
| 1 | Farid ([@su-farid](https://github.com/su-farid)) | Platform and quality engineer | Architecture, integration, DevOps, testing and documentation |
| 2 | Cavid ([@cavidsafi](https://github.com/cavidsafi)) | Backend and security engineer | API, sign-in, tenancy, ownership verification |
| 3 | Jamil ([@JamilEldarov](https://github.com/JamilEldarov)) | Data collection engineer | Collectors and source connectors |
| 4 | Banu ([@dreadpiraterobertsss](https://github.com/dreadpiraterobertsss)) | Detection engineer | Entity extraction, correlation and risk scoring |
| 5 | Khayala ([@khayalamammadovaa](https://github.com/khayalamammadovaa)) | Frontend engineer | React dashboard, translations, accessibility |
| 6 | Chichak ([@chichakabdullayeva](https://github.com/chichakabdullayeva)) | Alerts and reporting engineer | Early warning, integrations, reports |

## Responsibilities

### 1. Farid — platform, integration and quality
- Overall architecture (FastAPI web service, monitoring worker, PostgreSQL, React SPA) and keeping the team's
  decisions recorded in `docs/DECISIONS.md`; task board and release notes; integrating the areas into `main`.
- DevOps: `Dockerfile`, `docker-compose.yml`, `deploy/`, `.github/workflows/` (CI on PostgreSQL), production on
  Northflank, backups (`backend/app/backup.py`), operations alerts (`operations.py`), source health
  (`source_health.py`), leases (`leases.py`), database start-up and migrations (`db.py`, `migrations.py`).
- Quality: test strategy and the shared test fixtures (`backend/tests/`, `backend/tools/`), end-to-end test plan,
  release verification (`docs/TEST_REPORT.md`, `docs/history/FINAL_RELEASE_REPORT.md`).
- Documentation: `README.md`, `docs/ARCHITECTURE.md`, `docs/API.md`, `CHANGELOG.md`, `docs/KNOWN_LIMITATIONS.md`,
  `docs/CAPSTONE_COMPLIANCE.md`, `SECURITY.md`; keeps the demo script current.

### 2. Cavid — backend API, security and ownership
- REST API (`backend/api/`): routers, request validation, error handling, rate limits, OpenAPI.
- Accounts and access: registration, sign-in, Google sign-in, two-factor sign-in and recovery codes, email
  verification and password reset (`account_models.py`, `email_flows.py`, `google_auth.py`, `mfa.py`,
  `invitations.py`, `turnstile.py`, `pwned.py`, `legal.py`).
- Multi-tenant isolation and roles (`workspaces.py`), audit log (`audit.py`), encrypted platform settings
  (`platform_settings.py`), the admin console API.
- Ownership: DNS TXT domain verification, assets and their relationships, the asset ownership graph and owner teams
  (`asset_graph.py`), the software inventory (`software.py`).

### 3. Jamil — data collection
- Collectors (`backend/app/collectors/`): Telegram channels, discovery, snowball and global search; paste sites;
  forums; GitHub code and gists; ransomware leak sites and reviewed onion pages; Certificate Transparency;
  look-alike domains; phishing feeds; CISA KEV and EPSS; Common Crawl; Bluesky, GitLab, Mastodon, Matrix.
- Workspace connectors: MISP (`misp_feed.py`) and the workspace's own Discord bot (`discord_connector.py`).
- Source runs and scheduling inputs (`collection.py`, `source_runner.py`, `discovery.py`, `dnsutil.py`,
  `global_search.py`), leak dump intake (`leak_dumps.py`), provider terms and the licensing matrix.

### 4. Banu — detection and risk
- Entity extraction: emails, usernames, domains, credentials, secrets, document fragments (`detector.py`,
  `signals.py`, `secret_rules.py`, `name_variants.py`, `doc_fingerprint.py`, `private_match.py`).
- The finding pipeline (`pipeline.py`), scope rules (`scope.py`), risk scoring (`risk.py`), exposure assessment and
  context (`assessment.py`, `context.py`).
- Cross-source correlation into exposure clusters (`correlation.py`), the exposure timeline (`timeline.py`) and the
  response playbooks (`playbooks.py`).

### 5. Khayala — frontend
- The React application (`frontend/`): every page and component, the API client and types, charts, the asset
  graph, timelines and the admin console screens.
- In-browser processing: leak dump filtering, OCR and document fingerprints (`frontend/src/lib/`).
- Translations in English, Azerbaijani and Russian (`frontend/src/i18n/`), dark and light themes, responsive
  layouts, accessibility (axe WCAG 2.1 A/AA) and the Playwright end-to-end tests (`frontend/e2e/`).

### 6. Chichak — early warning and reporting
- Alert routing and delivery (`context.queue_alert`, `dispatch.py`), the owner-team email alert
  (`team_alerts.py`), webhooks with HMAC signatures (`webhooks.py`), Telegram (`telegram_bot.py`,
  `workspace_monitoring.py`), ntfy (`ntfy.py`), email (`mailer.py`), Jira (`jira.py`).
- The monitoring worker and automatic jobs (`monitor.py`, `auto_monitoring.py`).
- Reports: weekly exposure report (`weekly_report.py`), PDF and CSV (`pdf_report.py`, `reporting.py`), executive
  summary (`executive.py`, `executive_pdf.py`), response-time metrics (`response_metrics.py`), takedown requests
  (`takedown.py`), STIX and MISP exports (`threat_export.py`).

## Final MVP requirements and who owns them

| Requirement | Owner | Where to see it |
|---|---|---|
| Data collection from multiple sources (Telegram, paste sites, forums) | Jamil | Sources page; Admin → Source health |
| Automated entity extraction (emails, domains, usernames, document fragments) | Banu | Findings page, finding detail |
| Ownership confirmation | Cavid | Assets page → DNS TXT verification |
| Risk-scoring engine | Banu | Finding detail: risk score, factors, exposure state |
| Early-warning alerts via webhooks or notifications | Chichak | Alerts page; Settings → Integrations; owner-team email |
| Monitoring dashboard with periodic exposure reports | Khayala (dashboard), Chichak (reports) | Overview; Reports → executive summary, weekly report, PDF |
| Integration, deployment, tests and documentation | Farid | https://exilens.site, CI, `docs/TEST_REPORT.md` |

## How we work
- Changes reach `main` through pull requests, reviewed by the area owner; a change that crosses areas is also
  reviewed by the owner of each area it touches.
- CI runs the backend suite on PostgreSQL and builds the frontend on every pull request; a red build is not merged.
- Each member keeps the documentation of their area current (`docs/API.md`, `docs/KNOWN_LIMITATIONS.md`, `CHANGELOG.md`).
