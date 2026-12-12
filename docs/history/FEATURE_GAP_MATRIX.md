# Feature-gap matrix (expansion programme, Phase 0)

Audit of `main` at `ee29190` (release 1.22.0, 2026-12-03) plus the uncommitted branch `feat/snowball-and-gists`
(release 1.23.0, not deployed). Production (https://exilens.site) runs `main`; nothing in this branch is live until it
is merged and deployed by the operator.

## Architecture in one paragraph

One FastAPI web service (`backend/api`, React SPA served from the same origin) and one worker (`backend/monitor.py`)
share a PostgreSQL 17 database (SQLite in tests). The worker runs every automatic job under a database lease
(`leases.py`, table `monitor_state`), so each source is read once per interval. Shared sources are read once and
matched against every verified domain (`auto_monitoring.fan_out`); every text, from any source, goes through one
pipeline: `pipeline.ingest_text` → `signals.workspace_entities` / `detector.extract_entities` → `risk.score_finding`
→ masked `Finding` + `Observation` + `Evidence` → `context.classify` (TCS × BPS → exposure state) →
`context.queue_alert` → `dispatch.py`. Tables are created additively by `Base.metadata.create_all` in `db.init_db`
(new modules must be imported there); there is no Alembic. Tenancy: every query resolves the company from the
authenticated account (`workspaces.member`), and findings are linked to assets through `finding_assets`.

## Status legend

**Done** already implemented · **Partial** some of it exists · **Missing** not implemented · **Branch** implemented
on this branch, not deployed · **External** needs a provider's permission or a paid plan before it can be switched on.

## Matrix

| # | Feature | Status before this programme | What already exists | Gap |
|---|---|---|---|---|
| 1 | OCR image/PDF leak detection | Missing | Leak dump upload filtered in the browser (`frontend/src/lib/leakDump.ts`, `.gz` and text); `pypdf` used server-side for priority import only | Images and PDFs cannot be checked |
| 2 | Fuzzy document fingerprinting | Partial | "Document SHA-256" assets: exact SHA-256 of a whole line (`signals.py`), hashed in the browser (`BulkImport.tsx`) | No similarity, no modified-text detection; plain SHA-256 is dictionary-attackable |
| 3 | Cross-source correlation (exposure clusters) | Missing | Dedup per source/url/entity (`pipeline.finding_fingerprint`), `entity_sha256` stored per finding, cases group findings manually (`cases.py`) | No automatic grouping of the same entity across sources |
| 4 | Multilingual and homoglyph matching | Partial | NFKC + a 13-letter Cyrillic/Greek confusable map, punycode decode, edit-distance look-alikes (`signals.looks_similar`); Brand assets matched literally | No TR39-style skeleton, no aliases/transliteration, Brand matching misses Cyrillic or spaced variants |
| 5 | Bluesky connector | Missing | — | External: verify API access/terms |
| 6 | GitLab public snippets | Missing | — | Verify API access/terms |
| 7 | GitHub Gist monitoring | Branch | `collectors/gists.py`, every 10 min, fan-out, tests | Deploy |
| 8 | Common Crawl historical exposure | Missing | — | Verify terms; batch, not real time |
| 9 | Mastodon | Missing | — | Instance-specific search |
| 10 | Matrix public rooms | Missing | — | — |
| 11 | Authorized Discord (customer's own server) | Missing | Discord is an alert destination only; arbitrary servers refused by design | Bot install + OAuth flow |
| 12 | Phishing intelligence enrichment | Partial | Look-alike domains (CT, DNS, MX), takedown requests (`typosquat.py`, `takedown.py`) | No phishing-feed check — External: PhishTank/OpenPhish commercial terms |
| 13 | Vulnerability intelligence (KEV, EPSS) | Missing | No software-version inventory exists | Requires evidence of versions; no scanning allowed |
| 14 | MISP feed ingestion | Missing | MISP **export** only (`threat_export.py`) | Import module |
| 15 | Source health and worker reliability | Partial | Worker heartbeat + external ping URL, stopped-worker and 3×-failure admin alerts (`operations.py`), last error per job (`job_errors`), failures/back-off per job (`monitor_state`) | No per-source health history, latency, missed-run detection or admin health view |
| 16 | Exposure timeline | Partial | Case events, response metrics (detect/triage/resolve medians) | No per-exposure lifecycle view |
| 17 | Asset ownership graph | Partial | `asset_relations` table, DNS TXT proof for domains | No graph view, no per-category verification rules |
| 18 | Executive risk report | Partial | Weekly report, PDF/CSV, response metrics | No period comparison/management summary |
| 19 | Playbook improvements | Partial | Per-indicator steps (`playbooks.py`) | No severity, owner team, evidence and resolution criteria per template |

## Progress (2026-12-04)

| # | Feature | Now |
|---|---|---|
| 1 | OCR image/PDF | **Branch** — pdf.js + Tesseract in the browser, self-hosted assets, CSP `'wasm-unsafe-eval'` |
| 2 | Fuzzy document fingerprinting | **Branch** — winnowed shingles, per-workspace HMAC, `document_similar` / `document_partial` |
| 3 | Cross-source correlation | **Branch** — exposure clusters, explained confidence, analyst decision |
| 4 | Multilingual and homoglyph matching | **Branch** — `name_variants.py`, `brand_variant` findings, variants endpoint |
| 7 | GitHub Gist monitoring | **Branch** (1.23.0) |
| 15 | Source health | **Branch** — run history, per-source state, overdue alerts, admin view |
| 18 | Executive risk report | **Branch** (1.25.0) — period comparison, posture and trend, incidents, response times, actions, PDF |
| 16 | Exposure timeline | **Branch** (1.26.0) — finding and cluster timelines, detection lag |
| 19 | Playbook improvements | **Branch** (1.26.0) — urgency, owner team, evidence, done-when per playbook |
| 17 | Asset ownership graph | **Branch** (1.26.0) — graph view, owner teams, derived edges |
| 13 | Vulnerability intelligence (KEV, EPSS) | **Branch** (1.26.0) — Owner-entered software inventory, no scanning |
| 14 | MISP ingestion | **Branch** (1.26.0) — the workspace's own MISP instance |
| 12 | Phishing enrichment | **Branch** (1.26.0) — Phishing.Database on; OpenPhish **External** (written consent) |
| 5, 6, 9, 10 | Bluesky, GitLab snippets, Mastodon, Matrix | **Branch** (1.26.0) — **External**: off until operator credentials are entered |
| 8 | Common Crawl | **Branch** (1.26.0) — index only, weekly |
| 11 | Authorized Discord | **Branch** (1.26.0) — the workspace's own bot only |

## Order of work

Phase 1 (this branch): 4 → 2 → 3 → 15 → 1, because homoglyph normalisation and fingerprints feed correlation, and
OCR needs new frontend dependencies. Phase 2 sources are added only after their terms are checked; any source whose
terms need permission is built as a disabled connector. Results are recorded in
[EXPANSION_REPORT.md](EXPANSION_REPORT.md).
