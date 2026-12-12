# EXILENS expansion programme — report

Branch `feat/snowball-and-gists` (uncommitted worktree), releases 1.23.0 to 1.26.0. **Nothing here is deployed**:
production (https://exilens.site) runs `main` at `ee29190`. Date: 2026-12-04.

## A. Repository audit

See [FEATURE_GAP_MATRIX.md](FEATURE_GAP_MATRIX.md): architecture summary, the status of all 19 requested features
before this work, and the order of work. Main findings of the audit:

- One pipeline handles every source (`pipeline.ingest_text`), so new detectors (brand variants, document similarity)
  apply to Telegram, pastes, GitHub, gists, forums and leak dumps at once.
- Tables are created by `Base.metadata.create_all` (no Alembic), so every schema change in this programme is
  additive: new tables only, no column changes on existing tables.
- Before this work, there was no per-source run history: a job could stop producing results without anything
  showing it except a missing heartbeat.

## B. Implementation report

| # | Feature | Status | What was built |
|---|---|---|---|
| 4 | Multilingual and homoglyph matching | **Done (branch)** | `backend/app/name_variants.py`: TR39-style confusable skeleton (Cyrillic and Greek, lower and upper case; ambiguous letters left out), spacing and separator patterns, digit substitutions, Cyrillic↔Latin and Azerbaijani ASCII folding, legal forms (EN/AZ/RU). `signals.py` uses it for domain mentions, look-alike hosts and Brand assets; a non-literal Brand match becomes a `brand_variant` finding naming the rule and confidence. `GET /assets/{id}/variants`. |
| 2 | Fuzzy document fingerprinting | **Done (branch)** | `doc_fingerprint.py` + `frontend/src/lib/fingerprint.ts` (same algorithm, shared test vectors): 5-word shingles, winnowing window 4. The browser sends fingerprints only; the server stores HMAC(per-workspace key, fingerprint) truncated to 128 bits. Classes: exact/near-exact (≥90 %), high (≥50 %) → `document_similar`; partial (≥10 % or half the leaked text, at least 4 shared) → `document_partial`. "Register a document" on the Assets page. TLSH/SimHash/MinHash were considered; winnowing was chosen because it locates copied passages inside long unrelated text and gives a lower bound on copied length (reasons in the module docstring). |
| 3 | Cross-source correlation | **Done (branch)** | `correlation.py`, `intel_models.py` (`exposure_clusters`, `exposure_cluster_members`). Grouping by identical indicator (account, username, secret digest, document, look-alike host), never by domain mentions alone. Confidence High/Medium/Low with written reasons; analysts confirm/reject; confirming reviews only undecided findings. Worker job `auto:correlation` every 10 min. `GET /clusters`, `POST /clusters/{id}/decision`; page **Exposure clusters**. |
| 15 | Source health | **Done (branch)** | `source_health.py`, table `source_health_events` (14-day retention). Per job: Failing / Overdue / Long-running / Degraded / Waiting / Healthy; per source: worst job. Median/p95 duration, failures and rate limits in 24 h, worker heartbeat, pending and dead-letter deliveries. `operations.check` alerts administrators once per overdue job and clears on recovery. `GET /platform/source-health`; admin console **Source health**. |
| 1 | OCR image/PDF leak detection | **Done (branch)** | `frontend/src/lib/ocr.ts`: type from magic bytes; PDF text layer via pdf.js, OCR fallback per page without text; images via Tesseract (eng+rus+aze, LSTM, best_int models). Self-hosted worker, WebAssembly core and language data (`scripts/copy-ocr-assets.mjs` → `public/ocr`, gitignored, run by `npm run build` and `npm run dev`). Limits: PDF 25 MB / 50 pages / 15 OCR pages, image 10 MB, 4,000 px, 120 s; engine terminated on timeout. The text is then filtered and sent exactly like a text dump, label suffixed `(OCR)`; the page shows pages read, pages recognised and mean confidence (warning below 60 %). CSP: `script-src 'self' 'wasm-unsafe-eval'`. |
| 7 | GitHub Gist monitoring | **Done (branch, 1.23.0)** | `collectors/gists.py` (see CHANGELOG 1.23.0). |
| 18 | Executive risk report | **Done (branch, 1.25.0)** | `app/executive.py`, `app/executive_pdf.py`, `components/ExecutiveSummary.tsx`: last 7/30/90 days against the period before; posture level and trend with written reasons; key figures with change; open incidents (clusters); highest-priority findings; response times for both periods; first playbook step per exposure kind. Rejected and false-positive findings are counted apart. `GET /reports/executive`, `GET /reports/executive.pdf`. Tests: `test_executive.py` (5), `executive.test.ts` (2); checked in the browser (EN and AZ) on a seeded local instance. |
| 16 | Exposure timeline | **Done (branch, 1.26.0)** | `app/timeline.py`: published, detected, seen again, also seen (same indicator digest elsewhere in the workspace), correlated, cluster decision, review, investigation; detection lag. Finding drawer and cluster page. |
| 19 | Playbook improvements | **Done (branch, 1.26.0)** | `playbooks.GUIDE`: urgency (hour/day/week), owner team, evidence to keep, done-when; shown in the finding drawer, executive summary and PDF. |
| 17 | Asset ownership graph | **Done (branch, 1.26.0)** | `app/asset_graph.py`, `components/AssetGraph.tsx` (SVG, keyboard accessible): recorded and derived edges, owner teams, software, open findings. |
| 13 | KEV and EPSS | **Done (branch, 1.26.0)** | `app/software.py`, `collectors/kev.py`: Owner-entered inventory matched against the CISA KEV catalog daily, EPSS for matches; `kev_vulnerability` findings. No scanning. |
| 14 | MISP ingestion | **Done (branch, 1.26.0)** | `app/misp_feed.py`, `collectors/pinned.py`: the workspace's own MISP, SSRF-checked pinned requests, attribute allowlist. |
| 12 | Phishing enrichment | **Done (branch, 1.26.0)** | `collectors/phishing.py`: Phishing.Database on; OpenPhish disabled until written consent is recorded. Addresses defanged. |
| 5, 6, 9, 10 | Bluesky, GitLab, Mastodon, Matrix | **Built, disabled until credentials (1.26.0)** | `collectors/social.py`; credentials stored encrypted in platform settings; Matrix never joins rooms. |
| 8 | Common Crawl | **Done (branch, 1.26.0)** | `collectors/common_crawl.py`: CDX index only, weekly per verified domain, serial queries. |
| 11 | Authorized Discord | **Built, disabled until a workspace connects its bot (1.26.0)** | `app/discord_connector.py`: the Owner's own bot, listed channels only. |

## C. Technical changes

**New backend modules:** `app/name_variants.py`, `app/doc_fingerprint.py`, `app/correlation.py`,
`app/source_health.py`, `app/intel_models.py`, `api/routers/clusters.py` (plus `collectors/gists.py`,
`collectors/telegram_snowball.py` from 1.23.0).

**Changed backend modules:** `signals.py`, `pipeline.py`, `risk.py`, `assessment.py`, `context.py`, `playbooks.py`
(new kinds `brand_variant`, `document_similar`, `document_partial`), `auto_monitoring.py` (correlation job, run
timing), `operations.py` (overdue alerts, health pruning), `db.py` (imports `intel_models`), `api/main.py` (router,
CSP), `api/errors.py`, `api/routers/assets.py`, `api/routers/platform.py`.

**New tables (additive):** `document_fingerprints`, `document_profiles`, `exposure_clusters`, `exposure_cluster_members`,
`source_health_events`.

**New endpoints (5; 138 in total):** `GET /assets/{asset_id}/variants`, `POST /assets/document-fingerprints`,
`GET /clusters`, `POST /clusters/{cluster_id}/decision`, `GET /platform/source-health`. `docs/API.md` and
`evidence/openapi.json` updated (the snapshot had fallen behind before this work: 96 → 115 paths).

**Frontend:** `lib/ocr.ts`, `lib/fingerprint.ts`, `components/DocumentFingerprint.tsx`,
`components/PlatformSourceHealth.tsx`, `pages/ClustersPage.tsx`; changes to `LeakDumpCheck.tsx`, `AssetsPage.tsx`,
`AdminPage.tsx`, `App.tsx`, `navigation.ts`, API client and types; translations (EN/AZ/RU) for every new string.

**Environment variables (all optional):** `EXILENS_FINGERPRINT_KEY` (falls back to
`EXILENS_PLATFORM_ENCRYPTION_KEY`, then `EXILENS_TELEGRAM_ENCRYPTION_KEY`), `EXILENS_DOC_MATCH_EXACT`, `_HIGH`,
`_PARTIAL`, `_PARTIAL_MIN`.

**New frontend dependencies:**

| Package | Version | Licence | Use |
|---|---|---|---|
| `tesseract.js` (with `tesseract.js-core`) | 7.0.0 | Apache-2.0 | OCR engine (WebAssembly) |
| `@tesseract.js-data/eng`, `rus`, `aze` | 1.0.0 | MIT packaging of Tesseract `tessdata_best_int` (Apache-2.0) | Language models (2.9, 2.7, 1.7 MB) |
| `pdfjs-dist` | 6.5.438 | Apache-2.0 | PDF text layer and page rendering |

`npm audit --omit=dev`: 0 vulnerabilities (2026-12-04). pdf.js is loaded only when a PDF is checked (444 kB chunk);
the OCR engine and models (~20 MB in `public/ocr`) only when an image or scanned page is recognised. No backend
dependency was added.

## D. Source and licensing matrix

Every source uses an official, documented interface. Terms were checked on 2026-12-04; where a provider requires
credentials, permission or a licence, the connector is built but stays off until it is given.

| Source | Status | Access | Terms and conditions |
|---|---|---|---|
| GitHub public gists | On | Official REST API, operator's GitHub token | — |
| Telegram snowball | On | Existing collection account; public channels only | — |
| Phishing.Database | **On** | Raw list on GitHub (`phishing-links-NEW-today.txt`) | MIT licence |
| OpenPhish community feed | **Off until consent** | Public feed | Free feed for personal/academic use; commercial use needs OpenPhish's prior written consent (recorded by an administrator) |
| CISA KEV | **On** | Public JSON catalog | Public domain (US government work) |
| FIRST EPSS | **On** (for KEV matches) | Public API | Free; attribution "EPSS scores from FIRST.org" shown |
| Common Crawl | **On** (switchable) | CDX index API | Common Crawl terms of use; index only, serial queries, weekly |
| Bluesky | **Off until credentials** | AT Protocol `searchPosts` | Search requires an authenticated session; an app password of a dedicated account |
| GitLab public snippets | **Off until credentials** | GitLab REST API | Listing public snippets requires a token (read_api) |
| Mastodon | **Off until credentials** | One instance's search API | Token with read:search; only opted-in posts are searchable; that instance's rules apply |
| Matrix | **Off until credentials** | Client-Server API, listed rooms only | Never joins; non-world-readable rooms are refused |
| Discord | **Off until a workspace connects** | The workspace Owner's own bot | Discord Developer Terms: Message Content is a privileged intent; arbitrary servers are never read |
| MISP | **Off until a workspace connects** | The workspace's own MISP REST API | The workspace's own sharing and TLP rules |
| PhishTank | Not built | — | Not evaluated in this release |

## E. Testing report (executed on 2026-12-04, Windows, Python venv, Node 24)

| Check | Result |
|---|---|
| Backend suite (`tools/offline_pytest.py`, SQLite, network blocked) | **507 passed** in 148 s |
| New backend tests | `test_name_variants.py` (9), `test_doc_fingerprint.py` (5), `test_correlation.py` (4), `test_source_health.py` (4), `test_auto_discovery.py` (8) — all pass |
| Frontend unit tests (`vitest run`) | **35 passed** (5 files), including `ocr.test.ts` (9) and `fingerprint.test.ts` |
| Type check (`tsc --noEmit`) | clean |
| Production build (`npm run build`) | succeeds; OCR assets copied |
| Translations (`scripts/i18n-keys.mjs`) | 0 missing of 1,459 keys |
| Real OCR, Node | Generated PNG with English, Russian and Azerbaijani lines: all four lines read, confidence 94 %, 0.5 s |
| Real OCR, browser, production CSP | Local backend serving the built bundle with the real CSP header: image and an image-only PDF (pdf.js render → Tesseract) both read at 94 % confidence in 1.4 s; every request went to the same origin |
| `npm audit --omit=dev` | 0 vulnerabilities |

Changed expectations: `test_auto_monitoring.py::test_automatic_jobs_run_once_per_interval_and_can_be_disabled` now
expects 14 first-run jobs instead of 13 and two due jobs after 10 minutes instead of one, because the new correlation
job runs every 10 minutes; the test also asserts that the job is the correlation pass. No test was skipped or removed.

**Not executed:** Playwright end-to-end and accessibility tests, the suite on PostgreSQL (CI runs it), a full upload
through the Leak dumps page in a browser (the built-in browser cannot choose a local file; the OCR path was exercised
with the same engine calls and options instead), load tests.

**Release 1.26.0 (executed on 2026-12-04):** backend suite **537 passed** (new: `test_timeline.py` 3,
`test_playbooks.py` 2, `test_asset_graph.py` 2, `test_kev.py` 3, `test_phishing_misp.py` 5, `test_new_sources.py` 9;
`test_auto_monitoring.py` now expects 17 first-run jobs, the new feed jobs replaced by stubs so no network is used);
`vitest` **41 passed**; `tsc` clean; `npm run build` succeeds; translations 0 missing of 1,679 keys; Playwright
end-to-end: the full run passed 32 of 34; the axe WCAG 2.1 A/AA scan failed on a Label-in-Name problem on asset graph
nodes (and the light-theme scan after it did not run). After naming each node from its visible text, both scans
were rerun and **passed**. Every external provider is exercised in tests
against recorded response shapes, never live; no connector has been run against a real Bluesky, GitLab, Mastodon,
Matrix, Discord or MISP account, because none is configured.

## F. Deployment instructions (operator; not performed)

1. Review and commit the branch, open a pull request, let CI run (backend tests on PostgreSQL, frontend build).
2. Set `EXILENS_FINGERPRINT_KEY` in the web and worker services (a long random value; optional if the platform key
   is set). Keep it stable: changing it makes registered documents unmatchable until re-registered.
3. Deploy web and worker from the same commit. The Docker build runs `npm ci` and `npm run build`, which copies the
   OCR assets; no manual step. New tables are created at start-up by `init_db`.
4. After deploy, check: the page CSP contains `'wasm-unsafe-eval'`; `/ocr/worker.min.js` and
   `/ocr/lang/eng.traineddata.gz` return 200; the admin console's Source health view fills within one worker cycle;
   **Exposure clusters** opens.

**Rollback:** redeploy the previous image. The five new tables are ignored by the old code and can be left in
place (or dropped: `document_fingerprints`, `document_profiles`, `exposure_clusters`, `exposure_cluster_members`,
`source_health_events`). Findings of the new kinds remain readable as ordinary findings.

## G. Documentation updated

`CHANGELOG.md` (1.23.0 to 1.26.0), `docs/API.md` (5 + 15 endpoints, OCR section), `docs/ARCHITECTURE.md`, `docs/KNOWN_LIMITATIONS.md`
(OCR limits, brand variants, document similarity, clusters), `docs/CAPSTONE_COMPLIANCE.md` (F2, F3, beyond the MVP),
`SECURITY.md` (CSP), `README.md` and `.env.example` (new variables), `docs/history/FEATURE_GAP_MATRIX.md` (progress),
`evidence/openapi.json`.
