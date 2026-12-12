# Dark-web intelligence

EXILENS shows when a monitored organisation appears on the dark web. Three sources feed the **existing** pipeline
(`app.pipeline.ingest_text`): findings, risk scores, deduplication, alerts, attribution reviews and investigations work
exactly as for every other source. There is no second finding engine.

| Source | `source_type` | Default | What it reads |
| --- | --- | --- | --- |
| RansomLook | `ransomware_watch` | **on** (CC BY 4.0, commercial use allowed with credit) | Ransomware leak-site posts, through the RansomLook API |
| Ransomware.live | `ransomware_live` | **off** until written approval is recorded | `/recentvictims` of the Ransomware.live API |
| Reviewed onion pages | `onion_page` | **off** | Only the exact `.onion` pages an administrator put on the allowlist, through Tor |

## Architecture

```
worker (monitor.py)
 ├─ starts Tor on 127.0.0.1:9050 inside the worker container (only when DARKWEB_TOR_ENABLED)   app/tor_process.py
 └─ run_automatic() — leases, back-off, failure reasons (one job per source, failures isolated)   app/auto_monitoring.py
     ├─ auto:ransomware:{asset}   RansomLook, per verified domain, hourly                         collectors/ransomware.py
     ├─ auto:ransomware-live      one /recentvictims request, matched against every domain        collectors/ransomware_live.py
     └─ auto:onion-pages          each allowlisted page once, matched against every domain        collectors/onion.py
            │
            ▼
     ingest_text()  →  Finding (dedup by fingerprint) + Evidence + alert queue (existing)       app/pipeline.py
     record_sighting() → DarkwebSighting: match kind, confidence, first/last seen              app/darkweb.py
            │
            ▼
     GET /api/v1/darkweb (workspace page "Dark web")   ·   /api/v1/platform/darkweb (admin console)
```

New tables (additive, created at start-up, nothing existing is altered):

- `darkweb_sightings` — one row per (source, URL, asset, match). Key: SHA-256 of those values plus the normalized
  evidence, so a repeated collection only moves `last_seen` forward. Holds `match_kind` (domain, name, domain+name,
  phrase), `confidence` (LOW/MEDIUM/HIGH), the date the source gives and sanitized metadata (group, country, sector,
  leak-site host, page title).
- `onion_sources` — the latest fetch of each allowlisted page (status, error, title, size, SHA-256). No page content.

Collection runs reuse `source_runs` (per workspace) and `monitor_state` / `job_errors` (per job), so the Sources page,
the admin "Failing checks" list and the operations alerts cover the new sources without changes.

## Matching, confidence and verification

A record or page names a workspace only through:

- its **verified domain** (or a subdomain) as a whole token — `northwind.example` matches, `xnorthwind.example`,
  `northwind.example.evil.test` and `northwind-traders.net` do not;
- the **company name or a Brand asset** as an exact name (ransomware victims; legal suffixes such as "LLC" ignored, at
  least 4 letters) or as a whole phrase on an onion page (never inside a host name or address).

| Confidence | When |
| --- | --- |
| LOW | the company name appears as a phrase on an onion page (weak signal, never alerts) |
| MEDIUM | exact domain or exact company name in one unverified source |
| HIGH | domain and name agree, or another dark-web source reported the same organisation within 30 days |

Confidence is shown next to, and never mixed into, the risk score. New findings stay unverified: ransomware claims are
"Likely exposure" (shown as *Unverified claim*), onion mentions "Unverified finding" (*Unverified mention*). Only an
analyst's attribution review can confirm or reject them. The response playbook for an onion mention tells the analyst
not to open the page.

## Configuration

Environment variables (all optional; the application works with none of them):

| Variable | Default | Meaning |
| --- | --- | --- |
| `DARKWEB_ENABLED` | `false` | Master switch for Ransomware.live and onion pages (RansomLook is not affected) |
| `DARKWEB_FEED_ENABLED` | `true` | Ransomware.live, when the master switch is on and approval is recorded |
| `DARKWEB_TOR_ENABLED` | `false` | Reviewed onion pages; the worker starts Tor itself |
| `DARKWEB_COLLECTION_INTERVAL_MINUTES` | `60` | 30–1440 (Ransomware.live caches for 30 minutes; faster polling breaks its fair use) |
| `DARKWEB_REQUEST_TIMEOUT` | `20` | Seconds per request (5–60) |
| `DARKWEB_MAX_RESPONSE_BYTES` | `1048576` | Largest onion page read (64 KB–1 MB) |
| `RANSOMWARE_LIVE_BASE_URL` | `https://api.ransomware.live/v2` | Only `api.ransomware.live` or `api-pro.ransomware.live` over HTTPS are accepted |
| `RANSOMWARE_LIVE_API_KEY` | — | Optional PRO key (sent as `X-API-KEY`); can also be saved encrypted in the admin console |
| `TOR_SOCKS_HOST` / `TOR_SOCKS_PORT` | `127.0.0.1` / `9050` | Another host means an external Tor proxy; then the worker starts nothing |
| `DARKWEB_ONION_ALLOWLIST` | — | Fallback for the allowlist saved in the admin console (one URL per line) |

Admin console → **Dark web sources** (`/admin/darkweb`): record the Ransomware.live approval, save an optional key,
edit the onion allowlist, see each page's last read, and run a collection now (it takes the worker's lease, so the two
never collect the same source at once). Every change is in the audit log.

## Deployment (Docker and Tor)

The image installs the `tor` package; nothing runs until `DARKWEB_ENABLED=true` and `DARKWEB_TOR_ENABLED=true` are set
on the **worker**. The worker then starts `tor --SocksPort 127.0.0.1:9050 --ClientOnly 1` as a child process: no third
service, no published port, no extra cost on hosts that limit the number of services (Northflank's free plan allows
two). Tor needs roughly 50–100 MB of memory; watch the worker's memory after switching it on. Tor takes up to a minute
to connect after a restart; a collection that fails meanwhile is retried with the usual back-off.

To use a separate Tor container instead (for example in a local docker-compose), set `TOR_SOCKS_HOST=tor` and keep
its SOCKS port on the internal Docker network only — never publish it.

Set the same `DARKWEB_*` variables on the web service so the pages show the right state.

## Ransomware.live licence

Ransomware.live's terms (https://www.ransomware.live/t&c, read 2026-12-02) forbid using its data in a commercial
product without the owner's prior written approval, forbid re-serving it as an API, and require naming
"Ransomware.live" with a link. The free v2 API is "personal use only" and limited to one request per minute per
endpoint. EXILENS therefore:

- keeps the collector off until an administrator ticks "We have the owner's written approval…";
- makes one `/recentvictims` request per interval for all customers (never one request per customer or domain);
- names the source in every finding text and links to the Ransomware.live page of the record;
- downloads nothing but the JSON list (no screenshots, files or archives).

Ask for approval through https://www.ransomware.live/contact before switching it on in production.

## Adding an onion page (manual review with Ahmia)

Ahmia (https://ahmia.fi) is a search engine for onion services. EXILENS does not query it automatically (it has no
stable public API, and a scraper of its search page would be brittle). An analyst:

1. searches Ahmia (or another reputable source) for a candidate page, for example a ransomware group's victim list;
2. opens it in an isolated environment (Tor Browser in a disposable VM), never on a work machine;
3. checks that the page is public, needs no sign-in, is not a market or forum with illegal content, and lists victims
   as text — EXILENS only needs the text;
4. copies the exact v3 address (56 characters, `http://` or `https://`, port 80/443, no `#`) into the allowlist with a
   comment line such as `# reviewed by A. Analyst on 2026-12-02` (comment lines are kept when the allowlist is
   saved, so the review record stays next to the address);
5. presses **Read pages now** and checks the page's status in the table. Tor runs only inside the worker, so the
   web service hands the reading to the worker (the job becomes due at once, still under its lease and back-off);
   the page waits for the worker's next pass, usually within a minute, and refreshes the table. Where the web
   service itself can reach a Tor proxy (`TOR_SOCKS_HOST`), the pages are read immediately.

Remove a page from the allowlist when it changes purpose or disappears.

## Security restrictions (enforced in code)

- Only allowlisted pages are requested; links are never followed; nothing is crawled.
- Every request goes through Tor SOCKS5 with remote DNS (`socks5h`): no name is resolved locally, and no clearnet,
  private, loopback or cloud-metadata address can be reached. Allowlist entries that are not v3 onion addresses are
  rejected when saved.
- Redirects are followed by hand (at most 3) and only to another page on an allowlisted onion host; anything else is
  refused.
- GET only — no forms, sign-ins, uploads, purchases or accounts. `trust_env` is off, so no proxy or credential from the
  environment is picked up.
- Only `text/html`, `text/plain` and XHTML are read, up to 1 MB, streamed and cut off at the limit; anything else is
  refused before its body is read. Nothing is executed.
- Scripts, styles, forms and embedded objects are removed; only the title, a ~320-character snippet around the match,
  a size and a SHA-256 are stored. The HTML is never stored and never rendered: the UI shows text, and onion addresses
  are not clickable.
- Ransomware.live: HTTPS only, base URL restricted to its API hosts, redirects off, 5 MB cap, bounded retries (3,
  exponential back-off) on timeouts and 5xx, a 429 ends the run.

## Tests

`backend/tests/test_darkweb.py` (30 tests, no network: fixtures and `httpx.MockTransport`): response parsing, API
errors, rate limits, timeouts, caching, base-URL restriction, optional key, domain and company matching, false
positives, onion URL validation (SSRF cases), redirect validation, binary and size limits, remote-DNS proxy, Tor
start-up, normalization into findings, deduplication, alerts, corroboration, disabled collectors, failure isolation,
the workspace overview and the admin API (including the audit log).

```powershell
cd backend
.venv\Scripts\python.exe tools\offline_pytest.py tests\test_darkweb.py -q
```

## Demo

1. Admin console → Dark web sources: show both sources off, the approval switch and the allowlist rules.
2. Workspace → **Dark web**: the counters, source distribution, collectors and the detections table with filters
   (source, risk, verification, organisation, dates). Point out *Unverified claim* and the separate confidence column.
3. Open a detection: it is an ordinary finding with the ransomware playbook, attribution review and investigation.
4. **Read pages now** hands the reading to the worker; the table shows each page as *Read* or *Failed* with the
   reason (for example "Check that Tor is running") — a failure is shown, never hidden.

## Known MVP limitations

- Ransomware.live stays off in production until written approval is obtained.
- Onion pages are matched as plain text: images, PDFs and pages that need JavaScript or a sign-in are not read.
- `/recentvictims` returns the latest 100 victims only; a record older than that when the collector is first switched
  on is not back-filled (RansomLook also searches by domain).
- Confidence rules are heuristic and explained, not a validated model.
- Tor on Northflank's free plan has not been load-tested; memory must be checked after switching it on.
