# Capstone compliance: Organizational Data Leak Monitoring and Early-Warning System

This document maps every requirement of the capstone theme to where EXILENS implements it, how it can be verified and
what evidence exists. Paths are relative to the repository root. Screenshots are real browser captures from the
automated end-to-end run (`evidence/screenshots/`). Live site: **https://exilens.site**.

## Summary

| Group | Items | Met | Partly met |
|---|---|---|---|
| 24-hour hackathon MVP | 4 | 4 | 0 |
| Final project MVP | 5 | 5 | 0 |
| Theme description (classify, ownership, early warning, regional and global channels) | 4 | 4 | 0 |

Automated checks on the submitted revision: 456 backend tests (SQLite, and PostgreSQL 17 in CI), 41 frontend unit
tests, 34 end-to-end, visual and accessibility tests (Playwright with axe, WCAG 2.1 AA, dark and light themes). See
[TEST_REPORT.md](TEST_REPORT.md).

## 24-hour hackathon MVP

### H1. Keyword searches on Telegram and 1–2 paste sites targeting a synthetic domain — Met

| | |
|---|---|
| Telegram | **Global keyword search of post text across all public channels** for each verified domain, daily, within Telegram's free searches (`backend/app/collectors/telegram_global.py`, `channels.searchPosts`); built and tested, but Telegram requires a Premium account for it, so it is paused on the production account. Keyword discovery of public channels and groups (`backend/app/collectors/telegram_discovery.py`), daily, with keywords managed in the admin console. Catalog channels are read every 10 minutes and matched against every verified domain (`backend/app/auto_monitoring.py`, `backend/app/collectors/telegram.py`). A workspace can also watch its own channels, searched by its domain (`channel_matches`). |
| Paste sites | **GitHub Gist**, a public paste service, is searched for every verified domain: each run reads the stream of new public pastes (`GET /gists/public`) and keeps only files that name the domain (`backend/app/collectors/gists.py`, every 10 minutes, free, official API; live in production). **GitLab snippets** are searched the same way once a free GitLab token with `read_api` is saved in the admin console (`backend/app/collectors/social.py`, every 15 minutes). Pastebin and Rentry pastes are read by address and matched (`backend/app/collectors/pastes.py`, SSRF-safe, approved hosts only); a site-wide Pastebin and Rentry search through Brave Search (`backend/app/collectors/discovery.py`) runs when the operator's plan includes result-storage rights, because Pastebin's own search is a paid feature. |
| Synthetic domain | `TARGET_DOMAIN` (default `acme-demo.example` locally), the synthetic demo collector (`backend/app/collectors/demo.py`), "Load synthetic demo data" in Settings, and seeded QA workspaces (`backend/tools/seed_local_qa.py`). Demo findings are labelled and can be hidden. |
| Tests | `backend/tests/test_telegram_global.py`, `test_zero_config.py`, `test_catalog_bulk.py`, `test_auto_monitoring.py`, `test_new_sources.py`, `test_pastes.py`, `test_discovery.py`, `test_collection.py` |
| Evidence | `evidence/screenshots/automatic-monitoring-1920x1080.png`, `platform-catalog-1920x1080.png`, `sources-1920x1080-owner-en.png` |

### H2. Basic regex / entity extraction for emails, usernames and domains — Met

| | |
|---|---|
| Implementation | `backend/app/detector.py` (`extract_entities`, `mask_entity`) and `backend/app/signals.py` (domain normalisation, emails inside text, look-alike hosts, workspace-registered entities). |
| Tests | `backend/tests/test_detector.py`, `test_pipeline.py`, `test_risk.py` |

### H3. Store discovered leak records in PostgreSQL — Met

| | |
|---|---|
| Implementation | SQLAlchemy models (`backend/app/models.py`), deduplicated upserts by fingerprint (`backend/app/pipeline.py`). Production runs PostgreSQL 17 (managed); `docker-compose.yml` runs PostgreSQL 17 locally. |
| Tests | Every pull request runs the full backend suite on PostgreSQL 17 in CI (`.github/workflows/ci.yml`, job `backend-postgres17`); `backend/tests/test_database_compat.py`, `test_database_safety.py`, `test_database_workers.py`. |

### H4. Display matched findings in a list or dashboard — Met

| | |
|---|---|
| Implementation | Findings list with filters, search, CSV export and a detail drawer (`frontend/src/pages/FindingsPage.tsx`); Overview and Analysis dashboards (`OverviewPage.tsx`, `AnalysisPage.tsx`). |
| Tests | E2E `frontend/e2e/workflows.spec.ts`, `visual.spec.ts`; `backend/tests/test_overview_data.py`, `test_api.py` |
| Evidence | `evidence/screenshots/findings-1920x1080-owner-en.png`, `overview-1920x1080-owner-en.png`, `finding-drawer-1920x1080-en.png` |

## Final project MVP

### F1. Comprehensive collection from multiple sources, including Telegram, paste sites and forums — Met

| Source | Implementation | Schedule |
|---|---|---|
| Telegram (catalog, keyword discovery, snowball discovery from forwards and links, workspace channels, global post search) | `collectors/telegram.py`, `telegram_discovery.py`, `telegram_snowball.py`, `telegram_global.py`, `auto_monitoring.py` | catalog every 10 min (each read also suggests the channels it forwards from or links to); global search paused (Telegram Premium required) |
| Paste sites (GitHub Gist and GitLab snippet streams; Pastebin and Rentry by address; Brave site search) | `collectors/gists.py`, `collectors/social.py`, `collectors/pastes.py`, `collectors/discovery.py` | every 10–15 min / by priority / daily |
| Forums (RSS/Atom feeds; phpBB, XenForo, Discourse, MyBB, vBulletin) | `collectors/feeds.py`, `collectors/forum_http.py` | hourly |
| Data leak dumps (file upload, read in the browser) | `backend/app/leak_dumps.py`, `frontend/src/components/LeakDumpCheck.tsx` | on upload |
| Public GitHub code and repositories | `collectors/github_search.py`, `collectors/github_public.py` | every 6 h |
| Known data breaches for registered emails | `collectors/breaches.py` (XposedOrNot) | daily |
| Look-alike domains in new TLS certificates | `collectors/certificates.py` (Certificate Transparency) | daily |
| Dark-web ransomware leak sites | `collectors/ransomware.py` (RansomLook, CC BY 4.0); `collectors/ransomware_live.py` (Ransomware.live, only with written approval) | hourly |
| Reviewed dark-web (onion) pages | `collectors/onion.py` through Tor, allowlist only (off by default) | hourly |

The worker (`backend/monitor.py`) runs every source under database leases, so one process reads each source once and
matches it against all workspaces. Tests: `test_auto_monitoring.py`, `test_auto_discovery.py`, `test_forum_http.py`, `test_leak_dumps.py`,
`test_ransomware.py`, `test_zero_config.py`, E2E `leakdump.spec.ts`, `automatic.spec.ts`. Evidence:
`leak-dump-1920x1080.png`, `automatic-monitoring-1920x1080.png`.

### F2. Automated entity extraction: emails, domains, usernames and document fragments — Met

Every collected text passes through the same pipeline (`backend/app/pipeline.py`): emails, domains, usernames,
credential markers and `address:password` pairs, IPs, project references, look-alike hosts, and **document fragments**
(registered document fingerprints, `Document SHA-256` assets, plus document classification markers), access tokens in documented provider formats (AWS, GitHub, Slack, Stripe, Google and others; stored as provider and a short SHA-256 only) and canary addresses. Brand names are also found in other scripts, with look-alike letters, spacing, digit
substitutions or legal forms (`name_variants.py`, `brand_variant`); registered confidential documents are found
when a similar copy or a passage appears (`doc_fingerprint.py`); screenshots and scanned PDFs are read by OCR in the
browser before the leak-dump filter (`frontend/src/lib/ocr.ts`). Registered secrets
are compared by SHA-256 fingerprint computed in the browser, so raw secrets never reach the server. Tests:
`test_detector.py`, `test_pipeline.py`, `test_evidence.py`, `test_leak_dumps.py`, `test_response_intel.py`,
`test_name_variants.py`, `test_doc_fingerprint.py`, frontend `ocr.test.ts` and `fingerprint.test.ts`.

### F3. Ownership confirmation and a sophisticated risk-scoring engine — Met

| | |
|---|---|
| Ownership | A workspace proves domain ownership with a DNS TXT record (`backend/app/workspaces.py`, `verify_domain`); collection and matching run only for verified domains, and a finding is recorded against the matching workspace only. Analysts record an attribution decision (Confirmed / Rejected / Needs evidence) with history (`backend/app/assessment.py`, `context.py`). |
| Risk scoring | Two layers: a per-finding risk score and level from the indicator type and context (`backend/app/risk.py`), and an assessment combining business priority (BPS, from the asset's priority or category policy) with technical confidence (TCS) and exposure state (`assessment.score_evidence`, `context.classify`), each with a written reason. Category policies and CSV/PDF priority import let a company tune priorities. |
| Stronger evidence | A canary (honeytoken) address given to one vendor proves which party leaked (`signals.py`, `context.classify`); a leaked password is checked against Pwned Passwords with k-anonymity, so a password in no known corpus scores as a likely new leak and a known one as a recycled list (`pwned.py`); registered look-alike domains with an MX record score higher (`collectors/typosquat.py`). |
| Correlation | The same indicator found in several sources becomes one exposure cluster with an explained confidence; confirming a cluster records reviews only on undecided findings (`correlation.py`, Exposure clusters page). |
| Tests | `test_correlation.py`, `test_risk.py`, `test_assessment.py`, `test_priority_policy.py`, `test_workspaces.py`, `test_api.py` (DNS verification), `test_response_intel.py`, `test_attack_surface.py` |
| Evidence | `finding-drawer-1920x1080-en.png`, `analysis-1920x1080-owner-en.png` |

### F4. Early-warning alert workflow via webhooks or notifications — Met

| | |
|---|---|
| Channels | Signed webhooks (HMAC-SHA256 header, SSRF-safe pinned HTTPS, works with Slack and Discord, Adaptive Cards for Microsoft Teams; `backend/app/webhooks.py`), Telegram (workspace bot or paired chat; `telegram_bot.py`), email, ntfy push notifications (`ntfy.py`), Jira for investigations (`jira.py`). Every alert carries the first response step (`playbooks.py`). |
| Workflow | New findings at Medium priority or above are queued (`context.queue_alert`) and delivered by the worker with retries and back-off (`dispatch.py`); confirmed or likely exposures at High or Critical also open an investigation case automatically. Older findings are not replayed when a webhook is added. |
| Tests | `test_alert_policy.py`, `test_webhooks_reports.py`, `test_notifications.py`, `test_telegram_workspace_bot.py`, `test_jira.py`, `test_exports_channels.py`, E2E `notifications.spec.ts` |
| Live | A Telegram alert was delivered from exilens.site after a leak posted in a monitored public channel (2026-11-30). |
| Evidence | `webhook-settings-1920x1080.png`, `alerts-1920x1080-owner-en.png` |

### F5. Monitoring dashboard with periodic exposure reports — Met

| | |
|---|---|
| Dashboard | Overview (risk counters, findings over time, severity distribution, sources, monitoring health), Analysis, Investigations, Alerts. |
| Periodic reports | Weekly exposure report every Monday 06:00 UTC to a webhook and/or Telegram, with preview and "send now" (`backend/app/weekly_report.py`); on-demand PDF and CSV reports with filters (`pdf_report.py`, `reporting.py`, `frontend/src/pages/ReportsPage.tsx`). |
| Exports and metrics | STIX 2.1 and MISP exports for SOC tools (`threat_export.py`); median time to detect, triage and resolve on the Analysis page (`response_metrics.py`); an audit log of every change and report download (`audit.py`). |
| Tests | `test_webhooks_reports.py`, `test_overview_data.py`, `test_exports_channels.py`, `test_audit_ops.py`, E2E `workflows.spec.ts` |
| Evidence | `reports-1920x1080-owner-en.png`, `overview-1920x1080-owner-en-full.png` |

## Theme description

| Requirement | Where |
|---|---|
| Classify findings | Category per indicator type (`context.CATEGORIES`), exposure state (Unverified / Likely / Confirmed / False positive), severity, attribution decision. |
| Verify ownership | DNS TXT verification and analyst attribution review (F3). |
| Promptly trigger early-warning alerts | F4; catalog Telegram channels are read every 10 minutes, so a new post alerts within about 10 minutes. |
| Regional and global leak channels | Interface and reports in English, Azerbaijani and Russian; regional Telegram channels and Russian- and Azerbaijani-language discovery keywords; global sources (GitHub, breach data, Certificate Transparency, ransomware leak sites). |

## Beyond the MVP

Multi-tenant workspaces with Owner and Analyst roles, email invitations, two-factor sign-in with a workspace-wide
requirement, Google sign-in, email verification and password reset, a separate admin console, a public home page,
dark and light themes, global search, investigations, CSV/PDF priority import, and a production deployment with
HTTPS hardening (HSTS, CSP) at https://exilens.site. Release 1.20 adds an Attack surface page (email security,
subdomain inventory with takeover checks, registered look-alike domains and takedown requests), response playbooks,
an audit log, operations alerts when the worker stops, encrypted backups with off-site copies and optional Cloudflare
Turnstile. Release 1.24 (branch, not deployed) adds brand-variant matching, document similarity fingerprints,
exposure clusters, per-source health with overdue alerts and in-browser OCR for screenshots and scanned PDFs.

## How to verify

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Seed
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1
```

The first command starts EXILENS locally with seeded synthetic workspaces at http://127.0.0.1:8000. The second runs
the backend, frontend and end-to-end suites. Operator procedures are in
[OPERATIONS.md](OPERATIONS.md); known limits are in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).
