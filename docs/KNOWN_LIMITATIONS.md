# Known limitations

State on 2026-12-04 (release 1.26.0 on `main`; production at https://exilens.site runs the last deployed release).

## Sources

1. **Paste-site keyword search needs Brave Search.** Pastebin and Rentry raw pastes are checked by address; site-wide
   search of those sites runs through Brave Search (`site:` queries). The key is configured and tested; searches run
   once the operator confirms in the admin console that the Brave plan includes result-storage rights. Pastebin's own
   search ("scraping") API is a paid Pro feature.
2. **Dark web coverage is ransomware leak sites and reviewed pages only.** RansomLook data shows when a company is
   named on a ransomware group's leak site. Ransomware.live is built in but stays off until its owner's written
   approval is recorded (its terms forbid commercial use otherwise). Onion pages are read only from an
   administrator-reviewed allowlist through Tor, as text, and that is off by default; Tor on the free hosting plan has
   not been load-tested. Dark-web forums, markets and infostealer logs are not crawled. A paid CTI provider can be
   connected through the `darkweb_feed` adapter. EXILENS never downloads leaked data, by design.
3. **Not supported by design:** Discord servers other than the workspace's own (Discord allows reading a server
   only through a bot its owner invites; see 16), arbitrary web pages without an RSS/Atom feed, and Reddit (its Data
   API requires written approval for commercial use; the collector exists but is off).
4. **Telegram uses one collection account.** Catalog channels, discovery and the global post search run through a
   single Telegram session on the worker. If that account is limited or banned, Telegram collection stops until a new
   session is configured. Each catalog read covers the latest 200 messages plus everything since the last read, so a
   domain verified later is matched against that recent window, not a channel's whole history. The global post search
   uses only the free searches Telegram gives the account each day and never pays Stars: with more verified domains
   than free searches, domains take turns (least recently searched first). When Telegram answers that the account may
   not use it (403), the search pauses and is re-checked weekly; on the production collection account Telegram
   requires Premium (PREMIUM_ACCOUNT_REQUIRED, seen 2026-12-02), so the global search is off and only catalog
   channels and discovery cover Telegram. Telegram's search treats an email address as one word, so a post that
   names the domain only inside an address may not be found by it; catalog channels are read in full and catch those.
5. **Leak dumps** are filtered in the browser by a plain, case-insensitive search for each verified domain, so a domain
   that appears only base64- or URL-encoded is not sent. Archives other than `.gz` must be extracted first; at most
   100,000 matching lines are checked per file. An address and password pair is recognised only as a whole line
   `address:password` (also `;`, `|` or a tab). Images and scanned PDF pages are read by OCR in the browser: PDF up
   to 25 MB and 50 pages (15 scanned pages), images up to 10 MB, 120 s per file. Recognition can misread characters,
   so the page shows the confidence and warns below 60%; handwriting, very small text and photos at an angle are read
   poorly. A password-protected PDF cannot be read.
6. **GitHub gists and snowball discovery.** The gist stream is read every 10 minutes, at most 300 new gists, 1 MB
   per file and 30 MB per run; after a long worker outage the oldest gists of the gap are not read. A gist deleted
   before the next read is not seen. Snowball discovery suggests only channels that catalog posts forward from or
   link to; a forwarded channel is auto-added (at most 20 a day) only with auto-add on, and a linked one always needs
   an administrator's decision.
7. **Brand variants** are found in collected text, not used to search sources: a channel post that names the company
   only in Cyrillic is caught when the post is read for another reason (a catalog channel, a domain mention). Very
   short names (fewer than 5 letters after folding) are matched literally only, to avoid noise.
8. **Document similarity** needs at least about 30 words in the registered document (8 fingerprints) and detects
   copied text, not paraphrases or translations. A document registered after a leak matches only texts collected
   afterwards. Without `EXILENS_FINGERPRINT_KEY` (or the platform key) documents cannot be registered or matched.
9. **Exposure clusters** group by an identical indicator (the same address, username, secret digest, document or
   host); they do not link different indicators of one incident. Domain mentions alone are never clustered.
10. **Certificate Transparency** relies on crt.sh, which is sometimes slow; a failed day is retried with back-off.
11. **Attack surface checks see what public DNS and certificate logs show.** A look-alike domain registered without any
   DNS record is not seen until it gets one, and on wildcard top-level domains only MX records count. Subdomains
   without a public TLS certificate are not in the inventory. DKIM is looked up at common selector names only.
   EXILENS never visits look-alike sites, so it does not judge their content; takedown requests are prepared for the
   customer to send, and the registrar decides.

12. **KEV matching depends on the software inventory.** EXILENS does not scan, so a product that is not listed is
   not checked. Products are matched by normalised vendor and product name (equal, or one containing the other);
   CISA's catalog does not list affected versions, so a version entered is shown but does not narrow the match, and a
   patched product still matches until it is removed. EPSS scores change daily and are a probability, not proof of
   exploitation.
13. **Phishing feeds** match a listed address only when it contains a domain label or brand of at least 5 letters, so
   short brand names and look-alikes that do not contain the name are missed. The OpenPhish feed stays off without
   its written consent; PhishTank is not connected.
14. **Bluesky, GitLab snippets, Mastodon and Matrix need operator credentials** and are off until they are entered.
   Bluesky search is a search, not a firehose, so posts are found only while they rank in its results. GitLab lists
   only the newest public snippets on gitlab.com. Mastodon full-text search covers only posts whose authors opted in,
   on the one instance chosen. Matrix reads only the rooms an administrator lists and only if they are
   world-readable.
15. **Common Crawl** is historical: an archived file may have been removed long ago, and new indexes are published
   periodically, not continuously. The index server is often overloaded; a busy answer (503) is reported as a rate
   limit and the check is retried later.
16. **MISP and Discord read only what the workspace connects.** MISP needs a server reachable over public HTTPS (a
   private or internal address is refused); only address, host name, URL and IP attributes are read. The Discord bot
   needs the Message Content intent, and a server owner can remove it at any time; private threads and channels the
   bot cannot see are not read.

## Alerts and reports

17. **Alert priority.** Alerts are sent for assets at Medium priority or above; Low records findings only. Findings
   recorded before an alert channel was added are not replayed.
18. **No terminal "Failed" state for alerts.** Failed sends return to Pending with back-off; the UI reports "Retrying
   after a failed attempt".
19. **Webhooks** send one JSON shape (`text` and `content` work for Slack and Discord); Microsoft Teams Workflows and
   incoming webhooks receive an Adaptive Card. An ntfy topic is a bearer secret: anyone who knows it can read its
   messages (masked indicators only), so use the generated random topic or a self-hosted server. The weekly report is sent to a webhook and/or Telegram (not email), in English, on a fixed
   schedule (Monday 06:00 UTC).

## Accounts and security

20. **Two-factor recovery.** A member who loses the phone and every recovery code needs the operator to reset two-factor
    sign-in. Two-factor sign-in needs the platform encryption key.
21. **Email** is sent synchronously through Resend; a failed send is not queued. Forgot-password is limited to one
    email per account per minute, without a per-IP limit. Registration has no rate limit of its own (Cloudflare
    Turnstile can be switched on for registration and password reset); login is throttled. Passkeys (WebAuthn) are
    not offered yet.
22. **One workspace per address.** An address can belong to one workspace only; a removed member keeps a deactivated
    account (history keeps its author), so the same address cannot be invited again. SAML/enterprise SSO is not
    offered (Google sign-in is).
23. **Legal texts.** The Terms of Service and Privacy Policy are a starting template without a named legal entity and
    must be reviewed by a lawyer before commercial use.
24. **Review scope.** A live header and TLS check, `npm audit` and `pip-audit` (0 known vulnerabilities on 2026-12-01)
    and automated negative tests were performed; no third-party penetration test or load test.

## Operations

25. **Hosting.** Production runs on Northflank's free sandbox (web service, worker service, managed PostgreSQL 17):
    resource limits apply and there is no SLA. A paid plan with database backups is needed before commercial use.
26. **Operations alerts need email or Telegram.** The web service alerts platform administrators by email (Resend)
    and in their own workspace Telegram chat when the worker stops for 30 minutes or a check fails three times in a
    row. If the whole platform is down, only the optional external heartbeat URL (for example Healthchecks.io) can
    tell. Backups need the backup key: without EXILENS_BACKUP_KEY (or the platform key) they cannot be read, and the
    off-site copy needs an S3-compatible bucket. The audit log records changes made through EXILENS, not direct
    database edits, and keeps 400 days.
27. **Per-request aggregation.** Overview, Findings, Analysis and Reports build classified rows for the whole workspace
    on each request; suitable for pilot-scale workspaces, larger ones would need SQL pagination and caching.
28. **Accessibility** is checked with axe-core (WCAG 2.1 A/AA) on every page in dark and light themes; no manual
    screen-reader audit was performed.
