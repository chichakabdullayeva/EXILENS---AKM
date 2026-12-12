# Changelog

## Unreleased — Final codebase
- **One interface.** The Streamlit prototype interface (`dashboard.py`, `serve.py`, the `app/*_ui.py` modules and
  their stylesheet), the optional `legacy` Compose profile, the duplicate backend Dockerfile, Compose files and dev
  container are removed. `streamlit`, `pandas` and `altair` leave the runtime requirements; `pytest` moves to
  `requirements-dev.txt`. Tests that only drove the Streamlit screens are removed and the backend assertions in the
  mixed test files are kept: 456 backend tests in 61 modules, 41 unit and 34 end-to-end tests.
- **Configuration.** One `.env.example` at the repository root; the keys only the backend copy listed (Telegram
  channels, paste URLs, Reddit, Brave, intelligence feed, Jira) are documented there.
- **Documentation.** `docs/OPERATIONS.md` and `docs/DARKWEB.md` move from `backend/docs/` and describe the React
  application; superseded backend documents are removed. `deploy/linux/README.md` replaces the Azerbaijani-only
  Oracle notes with an English guide for any Ubuntu host: setup, Cloudflare Tunnel, configuration, updates, backups
  and restore.
- **Alerts with no destination** are recorded as Suppressed instead of staying Pending, and the Overview shows when
  automatic monitoring covers a verified domain (pull request 77).

## Codebase hygiene
- **Linters in CI.** Ruff checks the backend (`backend/ruff.toml`, `backend/requirements-dev.txt`) and ESLint with
  typescript-eslint and the React hooks rules checks the frontend (`npm run lint`, no warnings allowed). The existing
  findings were fixed: 13 unused imports, one unused variable, a translation-key regex that never unescaped `\'`, and
  three React hook dependency lists.
- `.editorconfig` for consistent encoding, line endings and indentation; `CONTRIBUTING.md` with the branch, commit,
  review and secrets rules; a "Reporting a vulnerability" section in `SECURITY.md`.
- Documentation moved out of the repository root into `docs/` (reference documents) and `docs/history/` (working
  notes); every link was updated. The README lists the current test counts (541 backend, 41 unit, 34 end-to-end) and
  the new structure.
- `docs/capstone/`: sources of the capstone final report, one file per section with its owner, and `build.mjs`,
  which assembles the sections present into the PDF. Each team member adds their own sections in their own pull
  request.

## 1.26.1 — 2026-12-04 — Early warning reaches the owner team
- **Owner-team alerts.** When an asset has an owner team with a contact address (Assets → ownership graph), an alert
  for a finding on it is also emailed to that team: masked indicator, risk, source, first step, the playbook's
  urgency, evidence to keep and completion criterion, and a link to the finding. An address or subdomain without its
  own owner uses the owner of its domain. Uses the platform's email (Resend); without it the workspace channels still
  alert as before (`app/team_alerts.py`, channel `team`).
- Webhook, Telegram, email and ntfy alerts name the owner team when one is recorded (`owner_team` in the webhook
  payload). The Alerts page lists and filters the `ntfy` and `team` channels.
- `TEAM.md`: the six-member team, each member's area and who owns each final MVP requirement.

## 1.26.0 — 2026-12-04 — Timelines, playbooks, asset graph, vulnerability and threat intelligence, new sources
- **Exposure timeline.** Each finding and exposure cluster now shows its history in order: when the source published
  it, when EXILENS detected it, when it was seen again, the same indicator at other places in the workspace,
  correlation into a cluster, analyst reviews and cluster decisions, and investigations. Detection lag (publication to
  detection) is given in words (`app/timeline.py`, `GET /findings/{id}/timeline`, `GET /clusters/{id}/timeline`).
- **Playbooks** now give, for each kind of exposure, an urgency (within an hour, a day or a week), the team that
  owns the response, the evidence to keep and when the response is done. The finding drawer, the executive summary
  and its PDF show them. New playbooks for vulnerabilities, phishing sites and threat-intelligence indicators.
- **Asset ownership graph** on the Assets page: assets, the relationships recorded for them, relationships derived
  from the values (an address or subdomain belongs to its domain; marked as derived), software and open findings.
  Owners record the team that owns each asset; the graph counts assets with open findings and no owner
  (`app/asset_graph.py`, `GET /assets/graph`, `PUT /assets/{id}/owner`).
- **Software inventory with CISA KEV and FIRST EPSS.** Owners list the products they run (vendor, product,
  optional version and asset; at most 500). The worker reads CISA's Known Exploited Vulnerabilities catalog daily and
  EPSS scores for the matching CVEs; a match becomes a `kev_vulnerability` finding, with known ransomware use
  raising its risk. Nothing is scanned: matching uses only what the Owner entered (`app/software.py`,
  `collectors/kev.py`, `/intel/software`). EPSS scores are attributed to FIRST.org.
- **Phishing feeds.** Phishing.Database (MIT licence) is read every 6 hours; listed addresses containing a workspace
  domain label or brand become `phishing_url` findings, stored defanged and never opened. The OpenPhish community
  feed is built in but stays off until a platform administrator records OpenPhish's written consent, because its terms
  forbid commercial use without it (`collectors/phishing.py`).
- **The workspace's own MISP instance.** Owners connect their MISP server (public HTTPS address, read API key stored
  encrypted); every 6 hours attributes naming a verified domain (addresses, host names, URLs, IP addresses) become
  `misp_indicator` findings. Requests go through the same address checks as forum connectors (`app/misp_feed.py`).
- **New sources, all off until their credentials are configured** (Settings → Platform → Intelligence sources):
  Bluesky post search (an app password of a dedicated account), GitLab public snippets (a read_api token), Mastodon
  search on one chosen instance (opted-in posts only), and Matrix public rooms listed by the administrator (read with
  the account's token; EXILENS never joins a room, and a room that is not world-readable is reported as refused)
  (`collectors/social.py`).
- **Common Crawl index**: once a week per verified domain, archived addresses that look like sensitive files (.env,
  database dumps, backups, keys) become `crawl_exposure` findings. Only the index is queried, one query at a time;
  archived files are never downloaded (`collectors/common_crawl.py`).
- **The workspace's own Discord server**: an Owner connects a bot they created and invited (token stored encrypted,
  up to 20 channel IDs); messages naming the workspace's verified domains become findings. Other servers are never
  read (`app/discord_connector.py`, `/intel/discord`).
- Sources page: MISP and Discord cards; automatic-monitoring coverage lists every new source with its state.
- 15 new endpoints (155 in total), six new tables (`asset_owners`, `software_inventory`, `kev_catalog`,
  `epss_scores`, `misp_feeds`, `discord_connectors`), translations in English, Azerbaijani and Russian.

## 1.25.1 — 2026-12-04 — Demo data is flagged in the executive summary
- When the executive summary contains synthetic demo findings, a warning now opens the panel and the PDF: "Synthetic
  demo data only" when every finding is demo data, otherwise the number of demo findings and how to leave them out.
- When no domain is verified, the panel and the PDF also say that automatic monitoring is not running, with a link to
  verify a domain. The summary reports `demo: {findings, only}`.

## 1.25.0 — 2026-12-04 — Executive summary
- **Executive summary on the Reports page** for management: the last 7, 30 or 90 days against the period before.
  It shows a posture level (Critical, Elevated, Guarded, Low) and trend (Worsening, Stable, Improving), each with a
  written reason; new findings, high risk, confirmed exposures, exposed credentials and secrets, escalations and
  dismissed findings with their change; what the figures mean; open incidents seen in several places; the
  highest-priority findings; median time to detect, triage and resolve for both periods; and the first playbook
  step for each kind of exposure, most urgent first. Rejected findings and false positives are never counted as risk
  (`app/executive.py`, `GET /reports/executive`).
- **Executive PDF** with the same content (one or two pages, masked indicators only; `app/executive_pdf.py`,
  `GET /reports/executive.pdf`).

## 1.24.0 — 2026-12-04 — Detection depth (expansion programme, Phase 1)
- **Look-alike and translated brand names.** Brand assets are now matched through a TR39-style confusable skeleton
  (Cyrillic and Greek letters that look Latin), spacing and separators (`N o r t h w i n d`, `north-wind`), digit
  substitutions (`n0rthw1nd`), Russian/Azerbaijani transliteration and legal forms (LLC, MMC, ООО, ASC and others).
  A variant that is not a literal match is recorded as a `brand_variant` finding that names the rule and its
  confidence. `GET /assets/{id}/variants` lists what EXILENS looks for (`name_variants.py`).
- **Similar copies of confidential documents.** An Owner can register a document: the browser computes winnowed
  5-word shingle fingerprints and sends only those; the server stores them keyed with a per-workspace HMAC, so a
  fingerprint cannot be compared across workspaces or tested against a guessed sentence without the key. Collected
  text with enough shared fingerprints becomes a `document_similar` (most of the document, also after edits) or
  `document_partial` (a passage) finding (`doc_fingerprint.py`, `POST /assets/document-fingerprints`). Needs
  `EXILENS_FINGERPRINT_KEY` (falls back to the platform key).
- **Exposure clusters.** The same account, username, secret, registered document or look-alike host found at two or
  more places becomes one cluster (`EX-2026-0001`) with its sources, first and last sighting, business priority and a
  confidence explained in words (High: three independent source types, or two with exact proof). Analysts confirm or
  reject a cluster; confirming records a review only on findings without a decision. New page **Exposure clusters**;
  the worker correlates every 10 minutes (`correlation.py`, `/clusters`).
- **Source health.** Every automatic run is recorded (outcome, duration, error), and the admin console's new
  **Source health** view shows each source's state (Failing, Overdue, Long-running, Degraded, Waiting, Healthy), last
  success, failures and rate limits in 24 hours, median and p95 duration, the worker heartbeat and the alert backlog.
  The operations watch also alerts administrators once when a check is overdue or runs far too long
  (`source_health.py`, `GET /platform/source-health`).
- **Screenshots and scanned PDFs in the leak-dump check.** A PDF's text layer is read with pdf.js; scanned pages and
  images (PNG, JPEG, WebP, BMP, TIFF) are recognised with Tesseract (English, Russian, Azerbaijani) in the browser.
  The engine and language data are served by EXILENS itself (`frontend/public/ocr`, generated at build), so nothing
  goes to a third party. The page CSP allows `'wasm-unsafe-eval'` for this WebAssembly; JavaScript eval stays blocked.
- `evidence/openapi.json` regenerated (it had fallen behind the API: 115 paths now).

## 1.23.0 — 2026-12-04 — Sources that grow by themselves
- **Telegram snowball discovery.** Every catalog read now records the channels its posts were forwarded from and the
  public channels they link to (`t.me/name`) as catalog suggestions, at no extra Telegram cost
  (`collectors/telegram_snowball.py`). A forwarded-from channel is known to be public, so with auto-add it joins the
  catalog directly (at most 20 a day); a linked one always waits for an administrator. Bots, invite links and
  Telegram's own paths are ignored.
- **Public GitHub gists.** The worker reads GitHub's stream of new public gists every 10 minutes with the existing
  GitHub token and matches each file against every verified domain, like a catalog source (`collectors/gists.py`).
  Only raw files on gist.githubusercontent.com are fetched (no redirects, 1 MB per file); nothing is stored unless it
  names a verified domain. A free, official alternative to Pastebin's paid scraping API. Shown on the Sources page as
  "Your domain in new public GitHub gists".
- `risk.py` describes the two-layer scoring engine accurately; the paste fetcher's User-Agent no longer says
  "Hackathon".

## 1.22.0 — 2026-12-03 — Interface redesign
- Every page has a quieter, denser look: solid near-black surfaces, hairline borders, 4 px corners, no glow, blur
  or gradients. Text is IBM Plex Sans and figures, IDs and times are IBM Plex Mono (both bundled locally, no CDN);
  Inter and JetBrains Mono are removed.
- The brand crimson is the one accent (primary buttons, active navigation, focus, links, the rule along the top of
  every page). Risk colours are a separate scale (coral red, amber, blue), so a High finding never reads as a button.
- Shell: a 48 px top bar with the workspace name and role, a search box with its keyboard shortcut and a UTC clock;
  the sidebar is grouped into Monitor, Respond and Report.
- Overview: a monitoring status line (running sources, last check), one strip of key figures with trend lines and
  context, a **Needs attention** list counted from the overview data (high-risk findings, failed source checks,
  findings awaiting a decision, unverified domains, undelivered alerts, open investigations), a stacked daily bar
  timeline instead of an interpolated area, and a severity breakdown (bar and table) instead of the donut. The
  setup checklist is one slim row.
- Key figures on Alerts, Dark web, Analysis, Reports and the admin console use the same strip; single-measure bars
  are neutral grey (red is kept for risk). Page headers no longer carry an eyebrow line.
- Admin console uses the same top bar and sidebar as the workspace. Sign-in pages share the top bar and a footer
  with the legal links. The home page is reorganised into numbered sections with plain product screenshots, which
  were retaken from the new interface.
- Sign-in pages (sign in, registration, password reset, invitations, email confirmation) are split on wide screens:
  a product panel with the claim, example detections (clearly labelled synthetic) and the three guarantees, and the
  form on the page beside it. The home page hero has a measuring-grid backdrop, the sources as a strip and the
  example detections; How it works is a numbered step line; Security shows how a stored finding looks (masked
  indicator, hashed fingerprint); the footer lists the page sections and legal links. Disabled primary buttons
  are neutral grey.
- The EXILENS logo heads the sign-in form itself, on every screen size.
- Public pages move: the hero text rises in, a scan line passes over the grid, the sources are highlighted one by
  one, a new synthetic example detection arrives at the top of the feed every few seconds, the product screen
  settles flat as it scrolls up, sections fade in as they are reached, the How it works line draws itself and the
  stored-finding card plays the masking once. With the system's reduced-motion setting, or in a hidden tab,
  everything stays still in its final state. The accessibility scans measure that final frame.
- Dark-theme muted text is a little lighter, so small labels keep 4.5:1 contrast on the darker surfaces.

## 1.21.1 — 2026-12-02 — Dark-web fixes
- **Read pages now** works in production: Tor runs only inside the worker, so the web service now hands the
  reading to the worker (the job becomes due at once, still under its lease and back-off) and the admin console
  refreshes the table until the worker has read the pages. With a Tor proxy the web service can reach, it reads at
  once as before. Before, the button always failed with "Check that Tor is running".
- The onion allowlist keeps `#` comment lines (who reviewed a page and when) when it is saved; addresses are still
  normalized and repeated ones dropped.
- Audit label for the run endpoint is now "Requested a dark-web collection".

## 1.21.0 — 2026-12-02 — Dark-web intelligence
- **Dark web page** for every workspace: dark-web findings, new in 7 days, ransomware claims, monitored onion pages,
  high risk, last successful collection, source distribution, collector state and a detections table with filters
  (source, risk, verification, organisation, date range). Each row shows the organisation, what matched, the source and
  its address, discovered / first seen / last seen, **confidence** (LOW/MEDIUM/HIGH, separate from the risk score),
  risk and verification. Unverified claims are labelled as such; onion addresses are never clickable.
- **Ransomware.live** (`ransomware_live`): one `/recentvictims` request per interval (cached 30 minutes, bounded
  retries with exponential back-off, 429 ends the run, 5 MB cap), matched locally against every verified domain by
  domain and exact company/brand name. Its terms forbid commercial use without the owner's written approval, so it is
  off until an administrator records that approval; every finding names and links Ransomware.live.
- **Reviewed onion pages** (`onion_page`): only allowlisted v3 onion pages, read through Tor SOCKS5 with remote DNS,
  GET only, manual redirects within the allowlist (at most 3), text types only, 1 MB cap, scripts and forms stripped,
  only a snippet, title, size and hash stored. The worker starts Tor itself on 127.0.0.1 when
  `DARKWEB_TOR_ENABLED=true` (no third service). Off by default.
- Sightings (`darkweb_sightings`) record match kind, confidence and first/last seen; repeated collection updates
  `last_seen` instead of creating duplicates. A second dark-web source reporting the same organisation within 30 days
  raises the confidence. RansomLook findings get sightings too.
- New finding type "Dark web mention" with its own response playbook; a weak name match on a page never alerts.
- Admin console → Dark web sources: approval switch, optional encrypted API key, allowlist editor with per-page status,
  "collect now" under the worker's lease; changes are audited.
- Configuration: `DARKWEB_ENABLED`, `DARKWEB_FEED_ENABLED`, `DARKWEB_TOR_ENABLED`, `DARKWEB_COLLECTION_INTERVAL_MINUTES`,
  `DARKWEB_REQUEST_TIMEOUT`, `DARKWEB_MAX_RESPONSE_BYTES`, `RANSOMWARE_LIVE_BASE_URL`, `RANSOMWARE_LIVE_API_KEY`,
  `TOR_SOCKS_HOST`, `TOR_SOCKS_PORT`, `DARKWEB_ONION_ALLOWLIST` — all optional and off or safe by default.
- Operator guide: `backend/docs/DARKWEB.md` (architecture, Tor, licence, Ahmia-based manual review, restrictions).
- Tests: +30 backend (`test_darkweb.py`, no network).

## 1.20.2 — 2026-12-02 — Telegram global search pauses when Premium is required
- Found live: Telegram answers the global post search for the collection account with 403 PREMIUM_ACCOUNT_REQUIRED, so
  the check failed every hour (29 times). A 403 answer now pauses the search for a week instead of failing: Telegram is
  not asked again until then, the job no longer counts as failing, and the Sources page explains why the check is off.
  EXILENS still never pays for searches; catalog channels are read every 10 minutes as before.
- Failure reasons name Telethon's error class (for example "PremiumAccountRequiredError (FORBIDDEN)").
- Tests: +1 backend.

## 1.20.1 — 2026-12-01 — Failure reasons for automatic checks
- A failing automatic check now records why it failed: the worker log line, the operations alert ("auto:telegram-global:
  7 failures in a row (ValueError: …)") and a new "Failing checks" list in the admin console show the reason. Only
  EXILENS's own messages are shown in full; other exceptions only by their type, so no URL or token reaches a log.
- Telegram global post search explains when the installed Telethon is too old for it.
- Email security recognises the DKIM keys of common providers (Resend, Amazon SES, Mailchimp/Mandrill, Mailjet,
  SendGrid, Brevo, Zoho, Proton, Fastmail, HubSpot, Mailgun), found live on exilens.site (Resend).
- Tests: +3 backend.

## 1.20.0 — 2026-12-01 — Response, attack surface and operations
Detection and response
- Every finding carries ordered "what to do now" steps (credential, key, canary, document, look-alike, ransomware,
  email security, subdomain and more), shown in the finding drawer in three languages; alerts carry the first step.
- Canary (honeytoken) email assets: an address given to one vendor only. When it appears anywhere, the finding is a
  confirmed exposure that names the party it was given to and opens an investigation at Critical priority.
- Leaked `address:password` lines are checked against Pwned Passwords with k-anonymity (5 hex characters of the SHA-1
  with padding; the password is never stored): a password in no known corpus raises the evidence score as a likely new
  leak, a known one is marked as a recycled list.
- Access keys and tokens in documented provider formats (AWS, GitHub, GitLab, Slack, Stripe, Google, OpenAI, Anthropic,
  Telegram bot, SendGrid, Twilio, npm, PyPI, Shopify, Azure storage, private keys) in a post naming a verified domain
  become Credential findings; only the provider and a short SHA-256 of the token are stored.

Attack surface (new page, daily, free, no keys)
- Email security: SPF, DMARC, MTA-STS, TLS-RPT and common DKIM selectors, graded A–D with fix hints; a missing or
  permissive SPF/DMARC record becomes a finding. A DNS failure fails the check instead of reporting a missing record.
- Subdomain inventory from Certificate Transparency; new hostnames become findings after the first inventory, and a
  CNAME to a hostname that no longer exists (Heroku, Azure, AWS, GitHub Pages, Netlify and others) is a takeover risk
  that alerts.
- Look-alike domains: about 190 dnstwist-style permutations per domain resolved in public DNS; registered ones are
  Brand impersonation findings and those with an MX record score high and alert. Wildcard TLDs count MX records only.
- Takedown requests: registrar and abuse contact from RDAP and a ready complaint text (sent by the customer).

Alerts, reports and integrations
- ntfy push notifications (ntfy.sh or self-hosted) with a private random topic; Microsoft Teams Workflows receive an
  Adaptive Card. STIX 2.1 and MISP exports (look-alike domains as indicators, everything else as masked notes).
- Analysis: median time to detect, to triage and to resolve.

Operations and accountability
- Audit log of every change made through the API and every report download (never request bodies), for Owners and,
  for platform events, in the admin console; failed sign-ins of existing accounts are recorded; kept 400 days.
- Operations alerts: platform administrators get an email and a Telegram message when the worker stops for 30 minutes,
  recovers, or a check fails three times in a row; optional external heartbeat URL (for example Healthchecks.io).
- Encrypted backups: download from the admin console, restore with `tools/restore_backup.py`, optional daily
  off-site copy to an S3-compatible bucket (Backblaze B2, Cloudflare R2, AWS S3) signed with AWS SigV4.
- Optional Cloudflare Turnstile on registration and password reset; the page CSP allows it only while configured.
- Tests: +36 backend (response intelligence, audit and operations, attack surface, exports and channels, backups and
  Turnstile); the Attack surface page is in the visual and accessibility scans.

## 1.19.0 — 2026-12-01 — Telegram global post search
- New automatic check: up to once a day per verified domain, EXILENS searches the text of posts in **all** public Telegram
  channels (`channels.searchPosts`), including channels that are not in the catalog, and records the posts that name
  the domain (`telegram_global`). It runs on the worker's Telegram account within Telegram's free daily searches only:
  the quota is checked first (`channels.checkSearchPostsFlood`), a Stars payment is never authorised, and when the free
  searches are used up the run stops and the remaining domains go first next time. Posts found before Telegram
  refuses a request are still recorded, and a domain verified by two workspaces is searched once.
- Sources page: new automatic row "Your domain in posts across all public Telegram channels" (EN/AZ/RU). The older
  row that finds t.me pages through Brave web search now reads "Telegram posts that mention your domain (web search)",
  so the two are easy to tell apart.
- Limitation: Telegram indexes an email address as one word, so a post that names the domain only inside an address may
  not be returned; catalog channels are read in full and still catch those.
- Tests: +7 backend (finding and alert, never paying, quota stop and rotation, refusal reported, results kept
  before a refusal, one search per domain, scheduling).

## 1.18.3 — 2026-12-01 — Bulk import understands pasted lists
- "Add many sources" now accepts numbered and bulleted lists as pasted ("1) …", "2. …", "- …", "• …"); before,
  every numbered line was refused with a confusing message.
- Discord invite links are refused with a clear reason (Discord allows reading a server only through a bot its
  owner invites), and a site's home page entered as a forum gets "enter the site's RSS or Atom feed address" instead
  of being added and then failing on every check. Common forum and blog feed addresses (phpBB, XenForo, Discourse,
  MyBB, vBulletin, WordPress, Blogger) are accepted. Messages translated into Azerbaijani and Russian.
- Tests: +2 backend.

## 1.18.2 — 2026-12-01 — HSTS
- Responses now carry `Strict-Transport-Security: max-age=31536000` when the app is served over HTTPS
  (`EXILENS_SECURE_COOKIES` on, the production default), so browsers never fall back to plain HTTP. Local development
  over `http://127.0.0.1` is unaffected. Found in a live security review of exilens.site; the other headers (CSP,
  X-Frame-Options, nosniff, Referrer-Policy, COOP) were already in place.
- Tests: +1 backend.

## 1.18.1 — 2026-11-30 — Remove the GitHub Actions worker
- The `scheduled-monitor` workflow (a free worker that ran every 15 minutes on GitHub Actions before the Northflank
  worker existed) is removed. It had no database secret and did nothing, but a second worker sharing the Telegram
  session would risk the account. The worker runs only as its own service now; `backend/README.md` says how, and its
  workflow test is removed with it.

## 1.18.0 — 2026-11-30 — Dark web: ransomware leak sites
- New automatic check for every verified domain, hourly, no setup and no key: is the company named on a
  ransomware group's dark-web leak site? Data comes from RansomLook's free public API (CC BY 4.0, commercial use
  allowed with credit); EXILENS never visits onion sites or downloads leaked data.
- A post matches when its victim title contains the verified domain (or a subdomain) as a whole token, or equals the
  workspace's company name or a registered Brand (legal suffixes ignored, at least 4 letters).
- Each match is a HIGH-risk "Ransomware claim" finding that names the group, the discovery date and
  "Source: RansomLook (CC BY 4.0)". It alerts (Telegram, email, webhook) at Medium priority and above. At High or
  Critical priority it also opens a case. The finding text says it is the group's claim, not a confirmed breach.
- Sources page: new automatic row "Your company on ransomware leak sites (dark web)".
- Checked but not used, because their terms forbid commercial use without approval or could not be verified:
  ransomware.live, Ahmia, the Reddit Data API, Hudson Rock's free endpoint, psbdmp.
- Tests: +4 backend (matching rules, malformed data, finding + alert + no duplicates, automatic job and coverage).

## 1.17.2 — 2026-11-30 — Faster catalog checks
- Catalog Telegram channels are now read automatically every 10 minutes instead of every 30, so a new leak post is
  found and alerted within about 10 minutes (forums stay hourly). The channel peer is cached, so each read is one or
  two history requests; a very large catalog (hundreds of channels) may need a longer interval to stay within
  Telegram rate limits.
- Tests: the automatic-run test checks the job is not due at 9 minutes and is due at 10.

## 1.17.1 — 2026-11-30 — Alerts for Medium-priority domains
- Fix: a public leak on a domain with the default business priority (Medium) created findings but queued no alert
  (Telegram, email or webhook), because alerts required High or Critical. Medium and above now alert; Low-priority
  assets still only record findings. The Assets page says so under the priority field.
- Note: findings recorded before this fix are not re-sent; new matches alert normally. Catalog Telegram channels are
  read every 30 minutes, so an automatic alert can arrive up to 30 minutes after a post.
- Tests: +5 backend (Medium/High/Critical alert, Low stays quiet, new domains default to Medium).

## 1.17.0 — 2026-11-30 — Home page
- New public home page at `/` (English, Azerbaijani, Russian; dark and light): what EXILENS does, the sources it
  watches, six feature cards, a gallery of real product screenshots (synthetic demo data), how to get started in
  three steps, the security model, and links to the Terms and Privacy pages.
- The button at the top opens the sign-in page; when already signed in it reads "Open the platform" and goes
  straight to the workspace. `/` no longer redirects to `/overview`. The EXILENS logo on the sign-in pages links
  back to the home page.
- `frontend/scripts/landing-screenshots.mjs` regenerates the screenshots from a local run (throw-away synthetic
  workspace, random password).
- Tests: +2 Playwright (home page content, gallery, axe scan in dark and light, sign-in and open-platform buttons).

## 1.16.0 — 2026-11-30 — Glass interface and vivid charts
- Whole interface (workspace, sign-in pages, admin console) restyled as frosted glass: translucent cards with blur,
  hairline borders and a top highlight over soft crimson, violet and cyan ambient light; glass header, sidebar,
  menus, dialogs and toasts; gradient primary buttons; the active navigation item glows crimson. Important cards
  have light rising from the bottom edge (crimson, violet or cyan).
- Risk colours are now crimson (High), violet (Medium) and cyan (Low) in charts and badges, replacing amber and grey
  (checked with the dataviz palette validator: colour-blind and normal-vision separation pass in both themes).
- Charts: findings over time is a smooth stacked area with fading fills, the severity donut a rounded ring with gaps
  and a soft glow, distribution bars glowing gradient capsules, source checks rounded capsules (cyan succeeded,
  crimson failed); glass tooltips; quieter grid lines.
- Tests unchanged and green: axe WCAG 2.1 A/AA scan passes in dark and light.

## 1.15.0 — 2026-11-30 — Light theme
- Theme button next to the language selector (workspace header, sign-in pages, admin console): Dark (default),
  Light or Same as device. The choice is kept in this browser and applied before the first paint.
- The palette is now CSS variables (`index.css`, `tailwind.config.js`): surfaces, text tokens and accent text
  switch per theme, accent text is darker in light mode so it keeps WCAG AA contrast. Elements that must stay
  white (QR code, Google "G" tile, toggle knob, primary button text) use the fixed `snow` colour. Charts pick
  axis, grid and tooltip colours for the theme. `text-crimson-300` now has a colour in the dark theme too
  (it was undefined before and inherited the surrounding text colour).
- Tests: Playwright switches to light, checks it survives a reload, runs the axe WCAG 2.1 A/AA scan on the
  sign-in page and every workspace page in light mode, then switches back.

## 1.14.0 — 2026-11-30 — Bulk catalog import and fixes
- Admin console → Monitoring → "Add many sources": up to 200 Telegram channels/groups or forum RSS/Atom feeds at once,
  one per line with an optional label (`POST /platform/catalog/bulk`), with a result per line (added, already in the
  catalog, not added and why). `@name`, `t.me/name`, `https://t.me/name` and `name` all add the same channel.
- Telegram discovery: an exact username or t.me link is resolved directly (keyword search alone could miss it),
  channels that only expose the newer `usernames` list are recognised, "Search now" saves the typed keywords first,
  and the result also says how many matches were already in the catalog or reviewed before.
- Sign-in pages: the language list is no longer covered by the sign-in card on narrow screens, and a `?lang=` link
  is remembered once and removed from the address so a later choice is not reset on reload. The Google button uses
  the standard four-colour "G".
- Tests: +5 backend (one existing discovery test now checks the new/known counts), Playwright bulk import check.

## 1.13.0 — 2026-11-30 — Admin console
- The admin panel becomes a separate Admin Console with its own layout and navigation (Dashboard, Workspaces,
  Monitoring, Email and sign-in, Administrators), outside every customer workspace, and its own sign-in page at
  /admin/login (same accounts, two-factor sign-in still applies; customers who open /admin see a refusal page).
- New dashboard: totals, findings across all workspaces by risk and source checks (succeeded/failed) for 14 days,
  worker heartbeat, setup state of every provider, failing catalog sources and recent sign-ups
  (`GET /platform/dashboard`). New workspace list with owner, members, verified domains and finding counts
  (`GET /platform/workspaces`); findings themselves stay inside each workspace.
- Tests: +1 backend, +1 Playwright (admin sign-in page, workspace list); admin E2E tests use the console navigation.

## 1.12.0 — 2026-11-30 — Admin panel
- A separate Admin panel (/admin, sidebar link for platform administrators only) replaces the Settings → Platform tab:
  Overview (workspaces, accounts, verified domains, findings this week, catalog sources, automatic checks),
  Monitoring (search providers, Telegram discovery, catalog), Email and sign-in (Resend, Google), Administrators.
  Saved keys and the catalog are unchanged: they are platform-wide and never belonged to an account.
- Administrators are managed in the panel and tied to the account (new additive table `platform_admins`), so an email
  change keeps the access. `EXILENS_PLATFORM_ADMINS` stays as the bootstrap that cannot be removed from the panel;
  such administrators are recorded by account on their first platform request. The last administrator cannot be
  removed.
- Tests: +3 backend, Playwright moved to the panel (+1 administrators test).

## 1.11.0 — 2026-11-30 — Change the account email
- Settings → Security → Email address: enter the new address and the current password (checked through the same
  throttle as sign-in). A 24-hour single-use link goes to the new address and a notice with the new address masked goes
  to the old one; nothing changes until the link is opened. Confirming switches the address, marks it verified, ends
  every session and pending reset link. Taken addresses are refused. New additive table `email_changes`.
- Platform administrators are reminded that `EXILENS_PLATFORM_ADMINS` lists addresses.
- Tests: +3 backend, +1 Playwright.

## 1.10.0 — 2026-11-30 — Sign in with Google
- "Continue with Google" on the sign-in and registration pages once a Google OAuth client is saved in Settings →
  Platform → Google sign-in (secret encrypted; the redirect URI to paste into Google Cloud is shown).
- OpenID Connect authorization code flow with PKCE, single-use `state` bound to the browser by a `SameSite=Lax`
  cookie, and full ID token verification (RS256 with Google's keys, issuer, audience, expiry, nonce, verified email).
  Existing accounts are signed in; accounts with two-factor sign-in still enter a code; new addresses name their
  workspace and accept the terms at /register/google. Removed members are refused. New additive tables
  `oauth_states`, `google_signups`; `joserfc` (already installed with Authlib) is now an explicit requirement.
- Tests: +10 backend, +1 Playwright.

## 1.9.0 — 2026-11-30 — Remove members
- Settings → Security: Owners remove a member (`DELETE /settings/members/{id}`). Every session and pending sign-in
  step ends at once, sign-in and password reset stop working, open investigations assigned to the member move to the
  Owner with a timeline note, and the member disappears from member and assignee lists. Reviews and investigation
  history keep the member as author (the account is deactivated, not deleted). Owners cannot remove themselves.
- Tests: +2 backend, +1 Playwright.

## 1.8.0 — 2026-11-30 — Invitations and the workspace two-factor requirement (C3)
- Settings → Team: Owners invite people by email as Analyst or Owner (new additive table `workspace_invitations`).
  The 7-day single-use link opens /accept-invite, where the invitee chooses their own password and accepts the terms;
  the account starts verified. Pending invitations can be resent or revoked. Without email the old "create an
  analyst" form remains.
- Settings → Security: "Require two-factor sign-in for every member" (new additive table
  `workspace_security_policy`); the Owner needs it first. Members without it see a setup screen before anything else.
  The member table shows each member's two-factor state.
- Tests: +4 backend (invite/accept, isolation, owner-only, single use, policy gate), +1 Playwright.

## 1.7.0 — 2026-11-27 — Email verification and password reset (C2)
- Transactional email through Resend, configured in Settings → Platform → Email (key encrypted, sender, site address;
  test email) or `RESEND_API_KEY`, `EXILENS_EMAIL_FROM`, `EXILENS_PUBLIC_URL`. Links use the configured site address,
  never the Host header.
- When email is configured, new accounts confirm their address before using the workspace (48-hour link, resend at
  most once a minute). Existing accounts are unaffected (new additive table `email_verifications`).
- Forgot password: one-hour, single-use reset links (new additive table `password_resets`), identical answer for unknown
  addresses, one email per minute per account; a reset ends every session and confirms the address.
- Tests: +6 backend (substituted Resend: gate, single-use tokens, forged Host, failed send, reset, platform settings),
  +2 Playwright.

## 1.6.0 — 2026-11-27 — Two-factor sign-in and legal consent (C1)
- Two-factor sign-in with an authenticator app (new additive tables `account_mfa`, `mfa_challenges`): QR code and
  manual key, TOTP per RFC 6238 (each code accepted once), ten single-use recovery codes shown once and stored as
  SHA-256, encrypted secret. A correct password alone returns a 5-minute challenge (5 attempts) instead of a session.
  Settings → Security: set up, replace recovery codes, turn off (password and code).
- Terms of Service and Privacy Policy at /terms and /privacy (EN/AZ/RU, public); registration requires consent and
  records the accepted version (new additive table `legal_acceptance`). Existing tests now send `accept_terms`.
- Tests: +6 backend (RFC 6238 vectors, replay, challenge limits, recovery codes, consent), +2 Playwright (full
  two-factor flow, public legal pages); the E2E server gets a throwaway encryption key.

## 1.5.0 — 2026-11-27 — Webhooks and weekly report (A3)
- Settings → Integrations → Webhook (Owner): one HTTPS webhook per workspace (new additive table
  `workspace_webhooks`), checked against the public-HTTPS/SSRF policy and sent through a pinned connection without
  redirects. URL and signing secret encrypted; the secret is shown once; every POST is HMAC-SHA256 signed. Masked
  finding alerts reach it through the existing delivery queue (retries, backoff); older findings are not replayed.
  Test message, pause/resume, removal; the integration status lists the webhook.
- Reports → Weekly exposure report (new additive table `weekly_reports`): last seven days' new findings by risk,
  leaked credentials, top sources, highest-risk masked findings, open investigations. Sent every Monday 06:00 UTC by
  the worker to the webhook and/or Telegram; Send now; preview for every member.
- Tests: +13 backend (real SSRF policy with substituted DNS and transport, signature, encryption, isolation, no
  replay, schedule, single send), +1 Playwright.

## 1.4.0 — 2026-11-27 — Leak dump upload (A2)
- Sources → Check a leak dump: a dump file (.txt, .csv, .sql, .json, .log or .gz) is read in the browser and only the
  lines that mention a verified domain are sent (`POST /sources/leak-dump`, batched); other companies' data never
  leaves the device. Findings are masked; lines and passwords are never stored. The same dump checked twice adds nothing.
- New finding type `credential_pair` (Credential, HIGH): a whole line `address:password` on the verified domain, in
  dumps and in every other source (combolists in Telegram or paste sites). A password that matches a registered
  Secret SHA-256 becomes a `registered_secret` match, a confirmed exposure when the dump was public.
- Tests: +4 backend, +3 Vitest, +1 Playwright (gzip file in a real browser; asserts unrelated lines are not sent).

## 1.3.0 — 2026-11-27 — Zero-configuration discovery (A1.5)
- Provider keys are managed in Settings → Platform (new additive table `platform_settings`, Fernet-encrypted, never
  returned to the browser, effective on the next worker cycle without a restart; environment variables still work).
- Every verified domain is now also checked without any source list: known breaches for its Email assets
  (XposedOrNot, no key), GitHub-wide code search (GitHub token), and optional Brave web search of Telegram and paste
  sites (paid plan with storage rights).
- Telegram channel discovery by keyword (new additive table `catalog_suggestions`): suggestions to accept or dismiss,
  or automatic catalog additions (at most 10 per run).
- Sources page lists every automatic check with its state ("Not enabled yet" when the provider has no key).
- Fixed the shared Toggle switch: its knob was not anchored, so "off" looked like "on".
- Tests: +10 backend, Playwright assertions for the new screens; providers are always substituted.

## 1.2.0 — 2026-11-27 — Automatic monitoring (A1)
- Customers no longer have to add sources one by one: every verified domain is monitored automatically.
- Platform catalog (new additive table `catalog_sources`) of shared public Telegram channels/groups and forum feeds,
  managed by platform administrators (`EXILENS_PLATFORM_ADMINS`) in Settings → Platform catalog. The worker reads each
  source once per cycle and matches it against all verified domains locally (fan-out); the Telegram peer is cached.
- Certificate Transparency watch (crt.sh, no key): daily look-alike hostname detection per verified domain.
- Sources page shows an "Automatic monitoring" card with coverage by label; onboarding treats monitoring as started
  once a domain is verified. `EXILENS_AUTO_MONITORING=0` switches automatic monitoring off.
- Worker leases moved to `app/leases.py` (shared by configured and automatic jobs).
- Tests: +7 backend (fan-out isolation, cached peer, failure recording, forum feed, CT filtering, leases, admin API),
  +2 Playwright; providers are always substituted.

## 1.1.0 — 2026-11-26 — Onboarding and account security (Phase 1)
- Bulk asset import: pasted list or CSV (type detection, preview, duplicates/existing/invalid per row, up to 500).
- Secret and document fingerprints hashed with SHA-256 in the browser; the server only receives hashes.
- Onboarding checklist on Overview, derived from the workspace's real state (10 steps).
- Workspace profile (industry, country, size, website) and an optional primary domain at registration
  (new additive table `company_profiles`).
- Password change; Pwned Passwords (k-anonymity) checks for new passwords and a browser-side breach check tool.
- Forced password change (new additive table `account_security`): breached password at sign-in, a confirmed
  exposure of the member's own address, or an Owner request; other sessions are revoked after the change.
- Tests: +16 API tests, +4 Vitest, +2 Playwright; tests never contact Pwned Passwords (`EXILENS_PWNED_PASSWORDS=0`).

## 1.0.2 — 2026-11-25
- Scheduled monitor and live alert check workflows moved to the repository root with `backend/` working directories;
  legacy `tests.yml` merged into `ci.yml` (network-isolated PostgreSQL 17); actions bumped to Node 24 versions
  (checkout@v5, setup-python@v6, setup-node@v5); docs record the passing hosted CI run.

## 1.0.1 — 2026-11-25
- Cloudflare Tunnel Compose profile (`tunnel`, token in git-ignored `tunnel.env`), Oracle Cloud Always Free
  deployment scripts and Azerbaijani guide, repository `.gitignore`/`.gitattributes`.

## 1.0.0 — 2026-11-25 — React + FastAPI release candidate

### Added
- FastAPI layer `backend/api/` (54 operations) over the existing services: authentication, workspace, overview, findings,
  assets, sources, investigations, alerts, Telegram, Jira, analysis, reports, settings, search, health; OpenAPI docs.
- Session cookie + CSRF protection, origin and body-policy guard, security headers, consistent JSON errors.
- React 18 / TypeScript / Vite / Tailwind frontend with the Obsidian Sentinel design: shared shell, 11 screens, Global
  Search (Ctrl/Cmd+K), flag-only language selector, EN/AZ/RU localization, responsive layouts (1920 → 375 px).
- 31 API integration tests (auth, CSRF, roles, IDOR/BOLA, masking, search, exports, alerts, body limits, SPA serving),
  16 Vitest unit/component tests, 15 Playwright tests (9 workflows, 5 visual-evidence suites, axe accessibility scan).
- Multi-stage Dockerfile, Compose stack (PostgreSQL 17, web, worker, optional Streamlit), `.env.example`, PowerShell
  start/test scripts, CI workflow, local QA seed script.

### Changed
- `backend/requirements.txt`: added fastapi, uvicorn, httpx.
- Test harness guards recognise Python 3.11's socketpair (D11).

### Unchanged
- All `backend/app/` services, `monitor.py`, the Streamlit app, database models and migrations.
