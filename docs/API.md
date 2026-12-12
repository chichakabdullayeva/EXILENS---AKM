# EXILENS API

Base path: `/api/v1`. Interactive documentation: `/api/v1/docs` (OpenAPI 3: `/api/v1/openapi.json`, also saved in
`evidence/openapi.json`). Disable both in production with `EXILENS_API_DOCS=0` if preferred.

## Conventions

- **Authentication**: `POST /auth/login` or `POST /auth/register` sets an HttpOnly, `SameSite=Strict` session cookie
  (`__Host-exilens-session`, `Secure`, in production; `exilens-dev-session` only with `EXILENS_SECURE_COOKIES=0`).
  The browser never sees the token. Sessions are server-side rows (SHA-256 digest only), expire after 20 minutes idle
  or 8 hours absolute, are rotated on every sign-in and revoked by `POST /auth/logout`.
- **CSRF**: every `POST`/`PUT`/`PATCH`/`DELETE` must come from an allowed origin and, when authenticated, carry
  `X-CSRF-Token` with the `csrf` value returned by `/auth/login`, `/auth/register` or `GET /auth/session`.
  Bodies must be `application/json` (or `multipart/form-data` for the priority import) with a declared length ≤ 2 MB.
- **Workspace scope**: the workspace is always derived from the session. No endpoint accepts a workspace or company id;
  unknown query parameters are ignored. Objects of another workspace return `404` with the same message as missing ones.
- **Roles**: endpoints marked *(Owner)* return `403 Access denied.` for Analysts. Everything else is available to both roles.
- **Errors**: `{"error": {"status": 400, "message": "…", "fields": [{"field": "…", "message": "…"}]}}`.
  `400` validation from a service, `401` no/expired session, `403` role, CSRF or origin, `404` unavailable object,
  `409` concurrent change (optimistic revision), `411/413/415` body policy, `422` schema validation, `502` source check failure,
  `500` generic (details only in the server log). Messages are fixed English strings translated by the client.
- **Masking**: findings expose `indicator` (the stored masked value) only — never the SHA-256, raw text or credentials.
  Source locations shown to Analysts and observation URLs have credentials, query strings and fragments removed.
- **Report filters** (Overview, Findings, Analysis, Reports, exports): `risk` (repeatable `HIGH|MEDIUM|LOW`), `source`
  (repeatable), `attribution` (repeatable `Pending|Confirmed|Rejected|Needs evidence`), `date_from`, `date_to`
  (ISO dates, UTC detection date), `include_demo` (bool, default `true`).
- **Forced password change**: while an account must change its password (breached password at sign-in, a
  confirmed exposure of the member's own address, or an Owner request), every endpoint except `/auth/session`,
  `/auth/password`, `/auth/logout` and `/exposure/password-range/*` answers `403 Change your password to continue.`
- **Pwned Passwords**: new passwords (registration, password change, new Analysts) are refused when found in known
  breaches. Only a 5-character SHA-1 prefix leaves the server; the check fails open if the service is unreachable.
  Set `EXILENS_PWNED_PASSWORDS=0` to disable it.
- **Two-factor sign-in**: for an account with an authenticator app, a correct password returns `202
  {"mfa_required": true, "challenge": "…"}` and no session. `POST /auth/login/mfa {challenge, code}` accepts a TOTP
  code (RFC 6238, 30 s, 6 digits, each code once) or a single-use recovery code and then sets the session cookie. A
  challenge expires after 5 minutes or 5 wrong codes. The TOTP secret is stored encrypted; recovery codes as SHA-256.
- **Email** (Resend; Settings → Platform or `RESEND_API_KEY`, `EXILENS_EMAIL_FROM`, `EXILENS_PUBLIC_URL`): when
  configured, a new account must confirm its address (48-hour link) before anything but `/auth/session`,
  `/auth/logout` and `/auth/email/*` answers (`403 Verify your email address to continue.`). Accounts created before
  email was configured count as verified. Password reset links last one hour, are single use, end every session and
  confirm the address; `/auth/password/forgot` gives the same answer whether or not the address has an account.
  Links always use the configured site address, never the request's Host header. Tokens are stored as SHA-256.
- **Google sign-in** (OpenID Connect, authorization code with PKCE; client set in Settings → Platform or
  `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`): the redirect URI is the configured site address +
  `/api/v1/auth/google/callback`. `state` is single use (10 minutes) and bound to the starting browser by an
  HttpOnly `SameSite=Lax` cookie; the ID token's RS256 signature (Google's published keys), issuer, audience, expiry,
  nonce and `email_verified` are checked. An existing account is signed in (or sent to the two-factor code step via
  the URL fragment); a new address continues to `/register/google`, where a workspace name and consent are required.
- **Invitations**: an Owner invites an address (7-day single-use link, stored as SHA-256); the invitee chooses their
  own password, accepts the terms and starts verified. Requires email. Without email the Owner can still create an
  Analyst with a password (`POST /settings/analysts`).
- **Workspace two-factor requirement**: with `require_mfa`, a member without an authenticator app gets
  `403 Your workspace requires two-factor sign-in. Set it up to continue.` on everything except `/auth/session`,
  `/auth/logout`, `/auth/mfa*`, `/auth/password` and the password range check.
- **Terms**: registration requires `accept_terms: true`; the accepted version (`/terms`, `/privacy`) is recorded.
- **Pagination**: `GET /findings` takes `page` (≥1) and `page_size` (1–100); search strings are bounded (120/200 chars).

## Endpoints (155)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/alerts` | Alert delivery history and counts |
| `GET` | `/analysis` | Exposure analytics for the current report filters |
| `GET` | `/assets` | Registered assets with verification status and finding counts |
| `POST` | `/assets` | Register an asset (Owner) |
| `GET` | `/assets/graph` | Asset ownership graph: assets, recorded and derived relationships, owner teams, software and open findings |
| `POST` | `/assets/bulk/apply` | Create every new, valid asset from the list (Owner) |
| `POST` | `/assets/bulk/preview` | Validate a pasted list, CSV or hashed fingerprints before importing (Owner) |
| `POST` | `/assets/document-fingerprints` | Register a confidential document for similarity matching from browser-computed fingerprints (Owner) |
| `POST` | `/assets/priority-import/apply` | Apply a previewed priority policy (Owner) |
| `POST` | `/assets/priority-import/preview` | Preview a CSV or text-PDF priority policy (Owner) |
| `GET` | `/assets/{asset_id}` | One asset with its associated masked findings |
| `PATCH` | `/assets/{asset_id}` | Change an asset's business priority (Owner) |
| `POST` | `/assets/{asset_id}/verify` | Verify domain ownership through the published DNS TXT record (Owner) |
| `PUT` | `/assets/{asset_id}/owner` | Record the team (and optional contact) that owns an asset; an empty team clears it (Owner) |
| `GET` | `/assets/{asset_id}/variants` | Name variants EXILENS looks for: legal form, spacing, transliteration |
| `GET` | `/attack-surface` | Email security, subdomains and look-alike domains of every verified domain |
| `POST` | `/attack-surface/lookalikes/{lookalike_id}/takedown` | Registrar abuse contact and a complaint text for a look-alike |
| `GET` | `/audit` | Who changed what in this workspace, newest first (Owner) |
| `GET` | `/audit/platform` | Platform administration events, newest first (platform administrator) |
| `POST` | `/auth/login` | Sign in with email and password (`202` with a challenge when two-factor sign-in is on) |
| `POST` | `/auth/login/mfa` | Finish signing in with an authenticator or recovery code |
| `GET` | `/auth/email/change` | A pending change of the account's email address |
| `POST` | `/auth/email/change` | Send a confirmation link to a new address (needs the current password; the old address is notified) |
| `POST` | `/auth/email/change/confirm` | Confirm the new address with the emailed link; every session ends |
| `POST` | `/auth/email/resend` | Send the verification email again (at most once a minute) |
| `POST` | `/auth/email/verify` | Confirm an email address with the emailed link |
| `GET` | `/auth/google/callback` | Google redirects here after sign-in (signs in, asks for the two-factor code, or continues to sign-up) |
| `GET` | `/auth/google/signup` | The Google-verified address waiting for a new workspace |
| `POST` | `/auth/google/signup` | Create a workspace for a Google-verified address (`accept_terms: true`) |
| `GET` | `/auth/google/start` | Start signing in with Google (redirects to Google) |
| `GET` | `/auth/invitation` | The workspace, address and role of an invitation link |
| `POST` | `/auth/invitation/accept` | Accept an invitation with your own password (`accept_terms: true`); signs you in |
| `GET` | `/auth/mfa` | Two-factor sign-in state of the current account |
| `POST` | `/auth/mfa/setup` | Start two-factor setup: a new authenticator secret and QR code |
| `POST` | `/auth/mfa/enable` | Turn two-factor sign-in on with a code from the app; returns recovery codes once |
| `POST` | `/auth/mfa/recovery-codes` | Replace the recovery codes (needs a current code) |
| `POST` | `/auth/mfa/disable` | Turn two-factor sign-in off (needs the password and a current code) |
| `POST` | `/auth/logout` | Revoke the current session |
| `GET` | `/auth/options` | Public sign-in options (whether email links are available) |
| `POST` | `/auth/password` | Change the password; other sessions are revoked |
| `POST` | `/auth/password/forgot` | Email a password reset link (same answer for every address) |
| `POST` | `/auth/password/reset` | Choose a new password with an emailed reset link; all sessions end |
| `POST` | `/auth/register` | Create a workspace with its first Owner account (optional profile and primary domain; `accept_terms: true` required) |
| `GET` | `/auth/session` | Current session and CSRF token |
| `GET` | `/clusters` | Exposure clusters with members, independent sources, dates, confidence and reasons |
| `POST` | `/clusters/{cluster_id}/decision` | Confirm, reject or reopen a cluster (Confirmed reviews undecided findings) |
| `GET` | `/clusters/{cluster_id}/timeline` | Exposure timeline of a cluster: every member's events and the cluster's own |
| `GET` | `/darkweb` | Dark-web findings of this workspace with confidence, verification state and collector state |
| `GET` | `/exposure/password-range/{prefix}` | Pwned Passwords k-anonymity range for a 5-character SHA-1 prefix (the password never leaves the browser) |
| `GET` | `/findings` | Paginated, filtered and searchable masked findings |
| `GET` | `/findings/related` | The same masked indicator seen in more than one source |
| `GET` | `/findings/{finding_id}` | One masked finding with evidence, review history and investigations |
| `POST` | `/findings/{finding_id}/advisory` | Opt-in advisory analysis of the latest evidence (operator-configured) |
| `POST` | `/findings/{finding_id}/review` | Record an attribution decision (Owner or Analyst) |
| `POST` | `/findings/{finding_id}/suppression` | Suppress or allow future weak matches for 30 days |
| `POST` | `/findings/{finding_id}/takedown` | Registrar abuse contact and a complaint text for a look-alike finding |
| `GET` | `/findings/{finding_id}/timeline` | Exposure timeline: published, detected, seen again, also seen elsewhere, reviews, cluster and investigation events |
| `GET` | `/health` | Liveness and database connectivity |
| `GET` | `/integrations` | Role-aware integration status |
| `GET` | `/integrations/jira` | Jira Cloud connection status (Owner) |
| `PUT` | `/integrations/jira` | Save and verify a Jira Cloud connection (Owner) |
| `DELETE` | `/integrations/jira` | Disconnect Jira (Owner) |
| `POST` | `/integrations/jira/test` | Create a Jira test ticket (Owner) |
| `POST` | `/integrations/jira/test/verify` | Link a Jira test ticket by key after verification (Owner) |
| `GET` | `/integrations/ntfy` | Push notification topic status; the topic is never returned (Owner) |
| `PUT` | `/integrations/ntfy` | Save the ntfy push topic for alerts (Owner) |
| `DELETE` | `/integrations/ntfy` | Remove the ntfy push topic (Owner) |
| `POST` | `/integrations/ntfy/test` | Send a test push notification now (Owner) |
| `GET` | `/integrations/telegram` | Telegram destination status (Owner) |
| `DELETE` | `/integrations/telegram` | Disconnect Telegram (Owner) |
| `PUT` | `/integrations/telegram/bot` | Save a company-owned bot and verified group (Owner) |
| `POST` | `/integrations/telegram/pairing` | Create a 15-minute private pairing link (Owner) |
| `POST` | `/integrations/telegram/test` | Queue a Telegram test for the worker (Owner) |
| `GET` | `/integrations/webhook` | Workspace webhook status; the URL is never returned (Owner) |
| `PUT` | `/integrations/webhook` | Save the workspace webhook; returns the signing secret once (Owner) |
| `PATCH` | `/integrations/webhook` | Pause or resume the workspace webhook (Owner) |
| `DELETE` | `/integrations/webhook` | Remove the workspace webhook (Owner) |
| `POST` | `/integrations/webhook/test` | Send a test message to the workspace webhook now (Owner) |
| `GET` | `/intel/discord` | The workspace's own Discord server connection; the bot token is never returned |
| `PUT` | `/intel/discord` | Connect the workspace's own Discord server through a bot its Owner created and invited (Owner; token stored encrypted) |
| `DELETE` | `/intel/discord` | Disconnect Discord and delete the stored bot token (Owner) |
| `GET` | `/intel/misp` | The workspace's MISP connection; the API key is never returned |
| `PUT` | `/intel/misp` | Connect the workspace's own MISP instance (Owner; public HTTPS address only, key stored encrypted) |
| `DELETE` | `/intel/misp` | Disconnect MISP and delete the stored key (Owner) |
| `GET` | `/intel/software` | Software inventory with CISA KEV matches and FIRST EPSS scores |
| `POST` | `/intel/software` | Add a product (vendor, product, optional version and asset) to the software inventory (Owner) |
| `DELETE` | `/intel/software/{item_id}` | Remove a product from the software inventory (Owner) |
| `GET` | `/investigations` | Workspace investigations |
| `POST` | `/investigations` | Open an investigation with at least one finding as evidence |
| `GET` | `/investigations/{case_id}` | Investigation detail with masked evidence, timeline and Jira state |
| `PUT` | `/investigations/{case_id}` | Update status, assignee and notes; add evidence (optimistic revision check) |
| `POST` | `/investigations/{case_id}/jira` | Create the Jira ticket for this investigation |
| `POST` | `/investigations/{case_id}/jira/verify` | Link a Jira ticket by key after verifying its label in Jira |
| `GET` | `/onboarding` | Setup checklist derived from the workspace's real state |
| `GET` | `/overview` | Overview metrics for the current report filters |
| `GET` | `/platform/admins` | Platform administrators: from EXILENS_PLATFORM_ADMINS or added in the panel (platform administrator) |
| `POST` | `/platform/admins` | Make an existing account a platform administrator (platform administrator) |
| `DELETE` | `/platform/admins/{account_id}` | Remove an administrator added in the panel; at least one stays (platform administrator) |
| `GET` | `/platform/backup` | Download an encrypted backup of the whole database (platform administrator) |
| `POST` | `/platform/backup/offsite` | Upload an encrypted backup to the configured bucket now (platform administrator) |
| `GET` | `/platform/catalog` | Automatic monitoring catalog (platform administrator; 404 for everyone else) |
| `POST` | `/platform/catalog` | Add a catalog source: public Telegram channel/group or HTTPS forum feed (platform administrator) |
| `PATCH` | `/platform/catalog/{entry_id}` | Pause or resume a catalog source (platform administrator) |
| `DELETE` | `/platform/catalog/{entry_id}` | Remove a catalog source (platform administrator) |
| `POST` | `/platform/catalog/bulk` | Add up to 200 catalog sources at once, one per line with an optional label; result per line (platform administrator) |
| `POST` | `/platform/catalog/{entry_id}/check` | Read a catalog source now for every workspace (platform administrator) |
| `GET` | `/platform/overview` | Platform-wide figures: workspaces, accounts, verified domains, findings this week, catalog sources (platform administrator) |
| `GET` | `/platform/darkweb` | Dark-web sources: Ransomware.live approval, Tor state and each allowlisted page's last read (platform administrator) |
| `PUT` | `/platform/darkweb` | Save the onion allowlist (v3 addresses only), the Ransomware.live approval and an optional key (platform administrator) |
| `POST` | `/platform/darkweb/run/{source}` | Collect from `ransomware_live` or `onion_page` now under the worker's lease; `onion_page` answers `202` with `queued: true` when only the worker can reach Tor (platform administrator) |
| `GET` | `/platform/dashboard` | Admin console dashboard: totals, findings and source checks per day (14 days), worker heartbeat, failing catalog sources, setup state, recent sign-ups (platform administrator) |
| `POST` | `/platform/discovery/run` | Search Telegram for public channels by keyword or exact username now; returns new and already known counts (platform administrator) |
| `GET` | `/platform/intel-sources` | Phishing feeds, Common Crawl and the operator-credentialed social sources; keys are never returned (platform administrator) |
| `PUT` | `/platform/intel-sources` | Save OpenPhish consent, the Common Crawl switch and Bluesky, GitLab, Mastodon and Matrix credentials (platform administrator) |
| `GET` | `/platform/settings` | Provider settings for automatic monitoring; keys are never returned (platform administrator) |
| `PUT` | `/platform/settings` | Save provider keys (encrypted), Brave storage-rights confirmation, discovery keywords and auto-add (platform administrator) |
| `POST` | `/platform/settings/test/{provider}` | Check the saved GitHub or Brave key, or send a test email to yourself (platform administrator) |
| `GET` | `/platform/source-health` | Per-source and per-job health, worker heartbeat and alert backlog (platform administrator) |
| `GET` | `/platform/workspaces` | Every workspace with owner, members, verified domains and finding counts (platform administrator) |
| `GET` | `/platform/suggestions` | Telegram channels found by keyword discovery (platform administrator) |
| `POST` | `/platform/suggestions/{suggestion_id}` | Accept a discovered channel into the catalog or dismiss it (platform administrator) |
| `GET` | `/reports/executive` | Executive summary: posture, key figures against the previous period, open incidents, response times and recommended actions (`days` = 7, 30 or 90) |
| `GET` | `/reports/executive.pdf` | Executive summary as a PDF for management (masked indicators only) |
| `GET` | `/reports/export.csv` | Redacted CSV export (masked indicators only) |
| `GET` | `/reports/export.pdf` | Paginated PDF report (masked indicators only) |
| `GET` | `/reports/misp.json` | MISP event JSON (masked indicators; look-alike domains as domain attributes) |
| `GET` | `/reports/preview` | Report summary and the first rows for the current filters |
| `GET` | `/reports/stix.json` | STIX 2.1 bundle (masked indicators; look-alike domains as indicators) |
| `GET` | `/reports/weekly` | Weekly exposure report settings and a preview of the last seven days |
| `PUT` | `/reports/weekly` | Switch the weekly report on or off and choose its channels (Owner) |
| `POST` | `/reports/weekly/send` | Send the weekly report now (Owner) |
| `GET` | `/search` | Masked, tenant-scoped search across findings, assets, sources and cases |
| `GET` | `/settings` | Team, policies, relationships and workspace options |
| `PUT` | `/settings/ai-budget` | Daily allowance for opt-in advisory analysis (Owner; 0 disables) |
| `POST` | `/settings/analysts` | Create an Analyst account in this workspace (Owner) |
| `POST` | `/settings/demo` | Load fictional findings on training.example (Owner) |
| `GET` | `/settings/invitations` | Pending invitations (Owner) |
| `POST` | `/settings/invitations` | Invite someone by email to join this workspace as Analyst or Owner (Owner) |
| `DELETE` | `/settings/invitations/{invitation_id}` | Revoke an invitation (Owner) |
| `POST` | `/settings/invitations/{invitation_id}/resend` | Send an invitation again with a new link (Owner) |
| `GET` | `/settings/members` | Workspace members with their password-change and two-factor state |
| `DELETE` | `/settings/members/{account_id}` | Remove a member: sessions end, sign-in and reset stop, history is kept, open investigations move to the Owner (Owner) |
| `POST` | `/settings/members/{account_id}/require-password-change` | Require a workspace member to change their password at the next request (Owner) |
| `PUT` | `/settings/policies` | Set a category's business priority (Owner, versioned) |
| `GET` | `/settings/profile` | Workspace profile |
| `PUT` | `/settings/profile` | Update the workspace profile (Owner) |
| `PUT` | `/settings/security-policy` | Require two-factor sign-in for every member (Owner; needs the Owner's own) |
| `POST` | `/settings/relations` | Record an expiring asset relationship (Owner) |
| `GET` | `/sources` | Saved sources with health, recent checks and observations |
| `POST` | `/sources` | Save a scheduled source for a verified domain (Owner) |
| `POST` | `/sources/leak-dump` | Check lines of a leak dump against every verified domain; only masked findings are kept (Owner) |
| `POST` | `/sources/paste-check` | Check one approved public raw paste for a verified domain (Owner) |
| `PATCH` | `/sources/{source_id}` | Pause or resume a scheduled source (Owner) |
| `POST` | `/sources/{source_id}/check` | Run one saved source now and report new findings (Owner) |
| `GET` | `/workspace` | Workspace identity, members and navigation counters |

## Leak dumps

The browser reads a dump file (plain text or `.gz`, or a PDF or image: see below) locally and sends only the lines that mention one of the
workspace's verified domains to `POST /sources/leak-dump`, in batches of at most 5,000 lines (2,000 characters each;
very long lines are reduced to windows around each mention):

```json
{"upload_id": "<SHA-256 of the matching lines>", "label": "Forum dump, 27 November", "visibility": "public",
 "lines": ["ops@example.com:…"]}
```

`visibility` is `public` (found on a forum, Telegram or a paste site) or `unknown`. The server checks every line again
for each verified domain, runs the same extraction and scoring as other sources (`leak_dump` source, one execution
history entry per domain and batch) and keeps only masked findings. Lines and passwords are never stored: a whole line
`address:password` on the verified domain becomes a masked `credential_pair` finding (HIGH), or a `registered_secret`
finding when the password matches a registered Secret SHA-256. The same dump checked again adds nothing new. The answer
gives `received`, `matched`, `ignored`, `new_findings`, per-domain counts and `kinds` (all findings of this dump).

**PDFs and images (OCR).** A PDF's text layer is read in the browser with pdf.js; a page without one (a scan) and an
image (PNG, JPEG, WebP, BMP, TIFF) are recognised in the browser with Tesseract (English, Russian and Azerbaijani
models). The engine, its WebAssembly core and the language data are served by EXILENS itself from `/ocr/` (copied by
`frontend/scripts/copy-ocr-assets.mjs`), so no file or text goes to a third party. The type is decided from the file's
first bytes. Limits: PDF 25 MB and 50 pages (15 recognised scanned pages), image 10 MB, images scaled to at most
4,000 px on the longest side, 120 s in total. The recognised text then goes through the same domain filter and
endpoint as a text dump, with ` (OCR)` added to its label; the page shows the pages read, the pages recognised and the
mean recognition confidence, with a warning below 60%.

## Webhooks and the weekly report

Each workspace can save one HTTPS webhook (`PUT /integrations/webhook`, Owner). The destination policy is the forum
feed policy: HTTPS on port 443, every resolved address public, the connection pinned to a validated address, no
redirects. The URL and a generated signing secret are stored encrypted (`EXILENS_PLATFORM_ENCRYPTION_KEY`, or
`EXILENS_TELEGRAM_ENCRYPTION_KEY`); responses show only the host, and the secret is returned once when saved.

Every POST is JSON with `event` (`finding`, `weekly_report` or `test`), `text` and `content` (readable by Slack and
Discord), `workspace`, and either `finding` (id, kind, type, masked `indicator`, risk, score, source, domain,
detected_at) or `report`. Headers: `X-EXILENS-Timestamp` and `X-EXILENS-Signature: sha256=<hex>`, the HMAC-SHA256 of
`"<timestamp>.<body>"` with the signing secret. A delivery counts as sent only for a 2xx answer; failures are retried
with backoff by the worker. Findings detected before the webhook was saved are not sent (recorded as Suppressed).

The weekly report (`/reports/weekly`) summarises the last seven days (new findings by risk, leaked credentials, top
sources, the five highest-risk masked findings, open investigations). When enabled, the worker sends it every Monday at
06:00 UTC to the webhook and/or the workspace Telegram destination; `POST /reports/weekly/send` sends it immediately.

## Background worker

`monitor.py --config-env` is a separate process sharing the database. It runs scheduled sources saved through
`POST /sources`, processes queued alert deliveries, and sends queued Telegram tests (`POST /integrations/telegram/test`
only queues; the state becomes `Sent` or `Failed` when the worker records it).

In continuous mode (without `--once`) the worker also runs **automatic monitoring** for every verified domain, with
no customer configuration (`EXILENS_AUTO_MONITORING=0` switches it off):

* **Platform catalog** (`catalog_sources` table): each enabled Telegram channel/group is read once every 30 minutes
  and each forum feed once an hour. The content is matched locally against all verified domains, so one read serves
  every workspace; a workspace receives only entities of its own domain and gets a run in its history only when the
  source mentioned that domain. The Telegram peer is cached so the username is not resolved on every cycle.
* **Certificate Transparency** (crt.sh, no key): once a day per verified domain, hostnames in unexpired certificates
  that contain the domain's brand label or are one edit away from it are recorded as `lookalike` findings. The
  workspace's own registered domains and their subdomains are excluded.

* **Search providers, no source list**, per verified domain: known breaches for the workspace's Email assets on that
  domain (XposedOrNot, no key, daily, one request per second); GitHub-wide code search (needs a GitHub token, every
  6 hours, text fragments only); Brave web search of `t.me`, `pastebin.com` and `rentry.co` (needs a Brave key and a
  plan with storage rights, daily). Jobs whose provider is not configured are skipped.
* **Telegram channel discovery**: once a day, public channels/groups matching the administrator's keywords become
  catalog suggestions (or catalog sources directly with auto-add, at most 10 per run).

Provider keys are saved in the UI (`PUT /platform/settings`), encrypted with `EXILENS_PLATFORM_ENCRYPTION_KEY` (or
`EXILENS_TELEGRAM_ENCRYPTION_KEY` when the platform key is absent), and read by the worker every cycle, so no restart is
needed. Environment variables (`GITHUB_TOKEN`, `BRAVE_SEARCH_API_KEY`, `BRAVE_SEARCH_STORAGE_ALLOWED`) still apply when
nothing is saved.

`GET /sources` returns `automatic` (coverage by catalog label, never the catalog address, and `checks` per provider). The session response
includes `platform_admin`: true for accounts listed in `EXILENS_PLATFORM_ADMINS` (the bootstrap, by address) or
added in the admin panel (`platform_admins`, by account). An address-listed administrator is also recorded by account
on the first platform request, so changing the email keeps the access.
