# Decisions

| # | Decision | Reason |
| --- | --- | --- |
| D1 | Build the product in `product/` from copies of `backend-reference/` and new frontend code; references stay untouched. | Keeps the approved sources recoverable. |
| D2 | Do not rewrite services. The FastAPI layer calls `app/` functions and replicates the original Streamlit dashboard's row assembly in `api/rows.py`. | Preserves tested business logic, masking and tenant scoping; the 265 legacy tests remain authoritative. |
| D3 | Same-origin deployment: FastAPI serves the built SPA; Vite proxies `/api` in development. No CORS middleware. | Allows HttpOnly SameSite=Strict cookies and avoids cross-origin credential exposure. |
| D4 | Sessions reuse `workspace_browser_sessions` via `issue_grant` → `exchange_grant`. | Same idle/absolute expiry, rotation and revocation as the Streamlit deployment; one session table for both UIs. |
| D5 | CSRF value = SHA-256("exilens-csrf:" + session token), returned in JSON, kept in memory, required as `X-CSRF-Token`; plus Origin/Sec-Fetch-Site checks; JSON/multipart only. | Stateless double protection without a readable cookie or localStorage. |
| D6 | Cross-tenant objects answer 404 with the same message as missing objects. | Avoids existence disclosure (BOLA). |
| D7 | Navigation results in Global Search are matched client-side; data results come from `/search`. | Page names are static and translated in the browser; data stays server-side and scoped. |
| D8 | Translations: backend `translations.tsv` + frontend `web.tsv` merged at build; English source strings are keys; a test fails on any missing AZ/RU key or placeholder. | Reuses the existing catalog and keeps server messages translatable. |
| D9 | Removed every unsupported Stitch element (fake trends, uptime, SLA/MTTR, FIPS/HSM claims, Raw Vault, actor attribution, Tor crawling, invitations, help icon). | Real functionality only. |
| D10 | "Failed" alert KPI replaced by "Retrying after a failed attempt". | The dispatcher never writes Failed for alerts; a permanent zero would mislead. |
| D11 | Test harness: `tools/offline_pytest.py` (derived from the EXI-002 guard) and `tests/run_postgres_qa.py` now accept Python 3.11's `socket.socketpair` as the asyncio loopback helper. | On 3.11 the previous guard blocked asyncio's internal socketpair, failing 51 Streamlit tests for an environmental reason. No assertion changed; external sockets are still blocked. |
| D12 | Upgraded react-router-dom 6 → 7.18.7, vite 6 → 8, vitest 2 → 5. | npm audit: moderate (router open-redirect advisory) and dev-tool high/critical advisories; after upgrade 0 vulnerabilities. |
| D13 | Playwright uses the installed Microsoft Edge channel locally (Chromium in CI). | No browser download needed on the workstation. |
| D14 | The Streamlit prototype interface was removed once the React application had been verified in production; its business logic stays in `app/`. | One interface to maintain and secure, and no unused code in the image. |
| D15 | Workflows moved from `backend/.github/` to the repository root (GitHub runs only root workflows); the legacy `tests.yml` was folded into `ci.yml`, keeping its network-isolated PostgreSQL procedure; `test_scheduled_monitor_workflow.py` reads the root path (assertions unchanged, mutation-checked). | Keeps the 15-minute scheduled monitor working after the move to `backend/`. |
