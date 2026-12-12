# Task board — EXILENS React/FastAPI release

| Stage | Status | Evidence |
| --- | --- | --- |
| 1 Baseline audit (references, docs, tests, toolchain) | Done | PROJECT_STATE.md § Baseline |
| 2 Recover backend into `product/backend`, venv, baseline suite | Done | 265/265 on Python 3.11.9 (after guard fix D11) |
| 3 API contract and secure integration | Done | `backend/api/`, API.md, 31 API tests |
| 4 Shared frontend architecture | Done | `frontend/src/components`, `state`, `api`, `i18n` |
| 5 All eleven screens | Done | `frontend/src/pages`, screenshots |
| 6 Functional integration | Done | Playwright workflows 9/9 |
| 7 Security review and fixes | Done (scope in SECURITY.md) | chunked-body guard, a11y fixes, dependency upgrades, Failed-KPI correction |
| 8 Test verification | Done | TEST_REPORT.md (SQLite 296, PostgreSQL 17 296, Vitest 16, Playwright 15); hosted CI [run #1](https://github.com/exilens-akm/EXILENS/actions/runs/45623910607) passed |
| 9 Browser QA | Done | `evidence/screenshots` (95), axe report |
| 10 Packaging | Done | Docker build + Compose smoke on PG17, release ZIP + SHA-256 |

## Open (requires operator action or authorization)

State on 2026-12-04, release 1.26.0 on `main`. Numbers refer to [KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md).

| Item | Owner | Notes |
| --- | --- | --- |
| Deploy release 1.26.0 (web and worker from the same commit) | Operator | New tables are created at start-up; see EXPANSION_REPORT.md § F. |
| Enter Bluesky, GitLab, Mastodon and Matrix credentials | Operator | Settings → Platform → Intelligence sources; then check the first read in Source health (14). |
| Provider approvals | Operator | OpenPhish written consent (13), Ransomware.live owner approval (2), Brave result-storage rights (1), Reddit Data API approval (3). |
| Telegram global post search | Operator | The collection account needs Telegram Premium (4). |
| Live Telegram delivery, Jira Cloud, DNS TXT and source collection | Operator | Configure Fernet keys/tokens; observe real deliveries in an authorized test workspace. |
| Legal review of Terms and Privacy Policy | Product owner | Template without a named legal entity (23). |
| Paid hosting with database backups | Operator | Free sandbox, no SLA (25). |
| Third-party penetration test and load test | Product owner | Not performed (24). |
| Per-IP limits on registration and password reset | Operator | Cloudflare Turnstile can be switched on (21). |
| Independent visual sign-off vs. Stitch Final Polish | Product owner | Compare `evidence/screenshots/overview-1920x1080-owner-en.png` with the reference. |
| Decommission Streamlit fallback | Product owner | After independent verification of the React UI. |

## Closed since the last update

| Item | Notes |
| --- | --- |
| Merge PR #27 (`feat/react-fullstack` → `main`) | Merged; the React UI is what `main` and production serve. |
| TLS for public exposure | Production is served over HTTPS at https://exilens.site; login is throttled (21). |
