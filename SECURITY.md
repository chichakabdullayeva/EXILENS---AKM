# Security

This document records the controls in the React/FastAPI release and the scope of the review that was performed.
It does not claim the application is free of vulnerabilities.

## Reporting a vulnerability

Please do not open a public issue or pull request for a security problem. Contact a team member privately on
GitHub (members are listed in [docs/TEAM.md](docs/TEAM.md)) with the steps to reproduce, the affected page or endpoint
and the release number shown in the application. Do not test against other customers' workspaces, and do not
include real leaked data in the report.

## Controls

| Area | Implementation | Evidence |
| --- | --- | --- |
| Password storage and login | Unchanged `app.workspaces`: PBKDF2-SHA256, 600 000 rounds, per-account salt, constant-time compare, 5 failures / 15 min throttle per identity digest, uniform "Invalid login." | `test_login_errors_are_uniform_and_throttled`, legacy `test_workspaces.py` |
| Sessions | Opaque 256-bit token in an HttpOnly, SameSite=Strict, Path=/ cookie (`__Host-…; Secure` by default). Server stores only its SHA-256. 20 min idle / 8 h absolute expiry. Rotated at every sign-in (old session deleted), revoked at sign-out. No token in localStorage or URLs. | `test_register_login_session_logout`, `test_login_rotates_session`, `test_session_cookie_flags`, `test_secure_cookie_name_in_production`, E2E `register, sign out…` (asserts `document.cookie` and localStorage hold no session/CSRF value) |
| CSRF | State-changing requests need an allowed `Origin` (or same-origin fetch metadata) **and** `X-CSRF-Token` = SHA-256 derived from the session token, held in memory by the SPA. Form-encoded and chunked bodies are refused. | `test_state_changes_require_csrf_token`, `test_cross_origin_state_change_is_refused`, `test_form_encoded_bodies_are_refused`, `test_chunked_bodies_without_length_are_refused` |
| Authorization | Owner/Analyst enforced server-side by the services (`member(owner=True)`) and API dependencies (`require_owner`). UI visibility is cosmetic only. | `test_analyst_cannot_use_owner_endpoints`, E2E analyst bypass attempt → 403 |
| Tenant isolation / IDOR / BOLA | Workspace derived from the session only; client-supplied ids ignored. Every object lookup joins through the account's company. Cross-tenant objects return the same 404 as missing ones. Evidence and assignees from another workspace are refused. | `test_cross_tenant_object_access_is_refused`, `test_client_supplied_workspace_ids_are_ignored`, `test_tenants_see_only_their_own_records`, `test_alert_deliveries_are_scoped…`, E2E probe of 60 ids; on SQLite and PostgreSQL 17 |
| Global Search | `app.global_search` searches masked columns only, scoped by company; digests prefix-only; source URLs redacted; bounded query and results. | `test_global_search_is_tenant_scoped_and_masked`, legacy `test_global_search.py`, Vitest search tests |
| Sensitive data | Responses carry `entity_masked` only; never `entity_sha256`, raw text or credentials. Exports reuse `reporting.export_csv` (formula-injection escaping) and `pdf_report`. Bot/Jira tokens are write-only, Fernet-encrypted by the services, never returned. Analysts see redacted source locations. | `test_findings_never_return_raw_values`, `test_exports_are_tenant_scoped_and_masked`, `test_telegram_token_is_never_returned`, E2E CSV check |
| No fabricated success | Telegram test is queued (`202`, "Test pending") until the worker records `Sent`; Jira tickets are linked only with a key returned by Jira or verified against Jira; DNS verification only via the live TXT lookup; source checks report real counts or a 502 with the exception type. | `test_telegram_token_is_never_returned` (pending state), `test_review_and_investigation_workflow` (Jira fails closed), `test_assets_sources_and_dns_verification` (wrong TXT stays unverified) |
| SSRF (EXI-002) | Unchanged: forum feeds use the pinned public-destination transport; paste URLs are restricted to raw paths on approved hosts. The API only forwards owner input to those validators. | legacy `test_forum_http.py`, `test_final_features.py`; `test_assets_sources_and_dns_verification` (loopback paste URL refused) |
| Input validation / resource limits | Pydantic schemas with enums and max lengths, bounded lists, `page_size ≤ 100`, query ≤ 200 chars, body ≤ 2 MB with declared length, CSV ≤ 64 KB, PDF ≤ 1 MB / 20 pages. | `test_validation_errors_are_consistent`, `test_finding_filters_search_and_pagination` |
| Headers | API: `Content-Security-Policy: default-src 'none'`, `Cache-Control: no-store`. SPA: strict CSP (`script-src 'self' 'wasm-unsafe-eval'` — WebAssembly for the self-hosted OCR engine only, no JavaScript eval —, no inline scripts, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, COOP, Permissions-Policy. `Strict-Transport-Security: max-age=31536000` whenever served over HTTPS. No CORS middleware (cross-origin reads are blocked). Verified live on exilens.site on 2026-12-01 (also HTTP→HTTPS and `www`→apex redirects, Let's Encrypt certificate). | `test_security_headers`, `test_hsts_is_sent_only_when_served_over_https`, `test_spa_serving_does_not_escape_the_build_directory` |
| Two-factor sign-in | TOTP (RFC 6238) with QR setup, 10 recovery codes stored as SHA-256, short-lived login challenges with attempt limits and replay protection; an Owner can require it for the whole workspace. Secrets are Fernet-encrypted. | `test_mfa_legal.py` (RFC test vectors), `test_invitations.py`, E2E `mfa.spec.ts` |
| Email verification, password reset, email change | Single-use hashed tokens with expiry, links built from the configured public URL (never the Host header), uniform responses, per-account send limit; changing the email ends other sessions and notifies the old address. | `test_email_flows.py`, `test_change_email.py`, E2E `email.spec.ts` |
| Google sign-in | OpenID Connect with PKCE, `state` bound to the browser by a cookie, RS256 ID-token verification (issuer, audience, expiry, verified email); two-factor sign-in still applies. | `test_google_auth.py` (signed test tokens) |
| Invitations and member removal | 7-day single-use invitation links; removal ends access at once, keeps history and reassigns open investigations. | `test_invitations.py`, `test_remove_members.py` |
| Platform administration | Separate admin console; administrators by account (bootstrap list from the environment, last administrator cannot be removed); provider keys stored Fernet-encrypted and never returned. Customers get 404 for every platform endpoint. | `test_platform_admins.py`, `test_platform.py`, E2E `automatic.spec.ts` |
| Outbound requests (SSRF) | Forum feeds and webhooks use a pinned public-destination HTTPS transport (no private, loopback or link-local addresses, no redirects); webhook bodies are signed with HMAC-SHA256 (`X-EXILENS-Signature`); paste URLs restricted to raw paths on approved hosts. | `test_forum_http.py`, `test_webhooks_reports.py` |
| Leaked data handling | Leak dumps are filtered in the browser and only matching lines are sent; registered secrets are compared by SHA-256 computed in the browser; dark-web data comes from providers (RansomLook; Ransomware.live only with written approval) and, when switched on, from administrator-reviewed onion pages read through Tor (allowlist only, v3 addresses, remote DNS, GET only, manual redirects within the allowlist, text only, 1 MB cap, no HTML stored or rendered); EXILENS never crawls onion sites or downloads leak archives. | `test_leak_dumps.py`, Vitest `leakDump.test.ts`, `test_ransomware.py`, `test_darkweb.py` |
| Dependencies and secrets | `npm audit` and `pip-audit` report 0 known vulnerabilities (2026-12-01); a scan of the repository and the whole `main` history found no committed tokens or keys; `.env` files are ignored. | audit output, review |
| XSS | React escapes all text; no `dangerouslySetInnerHTML`; external links only for `https://` URLs with `rel="noopener noreferrer"`. | code review (`grep dangerouslySetInnerHTML` → none) |
| Errors | Service messages are fixed strings; unexpected exceptions return a generic 500, details only in the server log. | `errors.py` |
| Frontend bundle | No secrets or keys in the bundle; no CDN scripts or fonts (the Cloudflare Turnstile script loads only when an administrator configured it). | build output review |
| Audit log | Every successful change through the API and every report or backup download is recorded with the account, route and target; request bodies (notes, passwords, keys) are never recorded; failed sign-ins of existing accounts are recorded; 400-day retention. | `test_audit_ops.py` |
| Leaked credentials | Pwned Passwords is queried with k-anonymity (5 hex characters of the SHA-1, padded responses); leaked passwords are never stored; access tokens are stored as provider and a 16-character SHA-256 prefix only. | `test_response_intel.py` |
| Bot protection | Optional Cloudflare Turnstile on registration and password reset, verified on the server; the page CSP allows challenges.cloudflare.com only while it is configured. | `test_backup_turnstile.py` |
| Backups | Full exports encrypted with Fernet (AES-128-CBC + HMAC-SHA256) under EXILENS_BACKUP_KEY or the platform key; download for platform administrators only; off-site copies signed with AWS SigV4 (checked against the AWS documentation example); a restore never overwrites data. | `test_backup_turnstile.py` |
| Operations alerts | The web service watches the worker heartbeat and failing jobs under a lease and alerts platform administrators once per problem; an external heartbeat URL covers a full outage. | `test_audit_ops.py` |
| Attack-surface checks | Public DNS, crt.sh and RDAP only; look-alike sites are never visited; the MTA-STS policy is read from the customer's own mta-sts host without redirects. | `test_attack_surface.py` |

## Preserved prior work

EXI-001 (Telegram key wiring to the worker), EXI-002 (forum SSRF/IPv6 policy), EXI-003 (PostgreSQL isolation and worker
concurrency) and EXI-005 regression tests are unchanged and pass: 265 legacy tests on SQLite and PostgreSQL 17.
Two test-harness helpers were adjusted only to recognise Python 3.11's socketpair implementation (see docs/DECISIONS.md);
no assertion was weakened.

## Review scope

Manual review of every new API module and frontend data path for authentication, authorization, IDOR/BOLA, CSRF, XSS,
open redirects (navigation targets are internal routes built from fixed page ids), path traversal in static serving,
unsafe file handling (uploads are read in memory with size caps and parsed by the existing importer), secret exposure,
CORS, cookies, error handling and resource exhaustion. Automated negative tests cover the items listed above.
Live checks on exilens.site (2026-12-01): security headers, TLS, redirects, CORS refusal for foreign origins, 401
for protected endpoints, dependency audits and a secret scan. Not performed: third-party penetration test and
load testing. See docs/KNOWN_LIMITATIONS.md.
