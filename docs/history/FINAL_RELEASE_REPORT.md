# Final release report — EXILENS 1.20 (capstone submission)

## Verdict

**Submitted for the capstone; running in production at https://exilens.site.** Every final-project MVP requirement is
implemented, automatically tested and, for the collection and alert path, exercised live: a leak posted in a monitored
public Telegram channel produced findings and a Telegram alert. The requirement-by-requirement map is in
[CAPSTONE_COMPLIANCE.md](../CAPSTONE_COMPLIANCE.md). The product is ready for free pilots with companies; paid commercial
use still needs a paid hosting plan with backups, reviewed legal texts and a pricing model (see
[KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md)).

## Acceptance criteria

| Criterion | Status | Evidence |
| --- | --- | --- |
| Capstone hackathon MVP (4 items) | Met; paste-site keyword search runs through Brave once storage rights are confirmed | CAPSTONE_COMPLIANCE.md § H1–H4 |
| Capstone final MVP (5 items) | Met | CAPSTONE_COMPLIANCE.md § F1–F5 |
| Multi-source collection, automatic | Met | Telegram catalog every 10 min, forums hourly, ransomware leak sites hourly, GitHub every 6 h, breaches and Certificate Transparency daily; all "Succeeded" in production. A search of posts in all public Telegram channels is built in (1.19) but paused: Telegram requires Premium for it |
| Entity extraction, ownership, risk scoring | Met | `test_detector.py`, `test_assessment.py`, `test_risk.py`; DNS TXT verification |
| Early-warning alerts | Met | Telegram alert delivered live; signed webhooks, weekly report tests |
| Authentication and accounts | Met | sessions, two-factor sign-in, email verification and reset, Google sign-in, invitations, member removal |
| Tenant isolation and server-side authorization | Met | API IDOR/BOLA tests on SQLite and PostgreSQL 17; browser cross-tenant probe; analyst 403 tests |
| Sensitive data masked | Met | masking tests across findings, search, exports, alerts and integrations; secrets fingerprinted in the browser |
| No fabricated success | Met | success shown only after a real result; pending states until the worker confirms |
| Tests | Met | 467 backend, 23 frontend unit, 34 end-to-end/visual/accessibility (TEST_REPORT.md) |
| Hosted CI | Met | every merge #43–#50 green, including PostgreSQL 17 |
| Security review | Met | live headers/TLS/redirect check, HSTS, `npm audit` and `pip-audit` clean, secret scan clean (SECURITY.md) |
| Accessibility | Met (automated) | axe-core WCAG 2.1 A/AA on every page in dark and light themes |
| Reproducible startup | Met | `scripts/start-local.ps1`, Dockerfile, Docker Compose, production on Northflank |

## Open

Load testing, a third-party penetration test, a manual screen-reader audit, paid hosting with database backups, legal
review of the Terms and Privacy Policy, and an alert when the worker stops. See KNOWN_LIMITATIONS.md.

## Deliverables

- Repository `exilens-akm/EXILENS` (`main`): backend (services, worker, API, tests), frontend, evidence, scripts,
  Docker files and documentation.
- Live product: https://exilens.site (home page, workspace, admin console at `/admin`).
- Documentation: [README.md](../../README.md), [CAPSTONE_COMPLIANCE.md](../CAPSTONE_COMPLIANCE.md),
  [ARCHITECTURE.md](../ARCHITECTURE.md), [SECURITY.md](../../SECURITY.md), [TEST_REPORT.md](../TEST_REPORT.md),
  [FEATURE_MATRIX.md](../FEATURE_MATRIX.md), [KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md), [API.md](../API.md),
  [CHANGELOG.md](../../CHANGELOG.md), demo script [backend/docs/DEMO_SCRIPT.md](../../backend/docs/DEMO_SCRIPT.md).
