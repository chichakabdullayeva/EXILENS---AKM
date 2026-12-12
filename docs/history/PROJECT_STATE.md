# Project state — EXILENS React/FastAPI (2026-11-25)

## Resume here

Everything lives in `product/`. Start: `scripts\start-local.ps1 -Seed`. Verify: `scripts\run-tests.ps1`.
Open work is listed in TASK_BOARD.md § Open; nothing is mid-implementation.

## Baseline audit (before changes)

| Item | Finding |
| --- | --- |
| `backend-reference/` | EXILENS Python app at the EXI-005 "final reference pass" (Streamlit UI, services in `app/`, worker `monitor.py`, 37 test modules). Prior docs claim 260 passing tests; the actual default collection is **265** tests. |
| Baseline run | Python 3.11.9 venv, offline guard: first run 214 passed / 51 failed — all failures were the guard blocking asyncio's Python-level `socketpair` on 3.11 (guard written for 3.14). After recognising that helper (D11): **265/265 passed**. |
| `frontend/` (earlier attempt) | Static React prototype with 607 lines of fixture data and a stub API ("No production endpoints are invented or called"). Used only as a reference; not carried over. |
| `design-reference/` | Stitch exports (11 screens + dashboard variants) and Obsidian Sentinel DESIGN.md. Contain fabricated features (trend deltas, uptime, SLA/MTTR, FIPS/HSM, Raw Vault, actor attribution, Tor crawling, invitations) — excluded (D9). |
| Security posture of backend | Strong: account-scoped services, PBKDF2 + throttle, revocable sessions, Fernet-encrypted integration secrets, SSRF-pinned forum transport, masked evidence. Gaps were UI-layer only (Streamlit). |
| Toolchain | Python 3.14.6 and 3.11.9, Node 24.18.1 / npm 12, Docker 29.9 with three existing EXILENS PostgreSQL containers (left untouched), Edge and Chrome installed. |

## Current verified state

| Gate | Result |
| --- | --- |
| Backend suite, SQLite, offline guard | 296 passed, exit 0 (265 legacy + 31 API) |
| Backend suite, PostgreSQL 17.12 (disposable container, loopback port 55432, removed afterwards) | 296 passed, exit 0 |
| Frontend typecheck / Vitest / production build | pass / 16 passed / pass |
| Playwright (Edge, real API + disposable SQLite) | 15 passed (see TEST_REPORT.md) |
| axe-core WCAG 2.1 A/AA (login + 9 pages) | 0 violations |
| npm audit | 0 vulnerabilities |
| Docker image build + Compose smoke (PG17, web healthy, worker running) | pass; stack removed afterwards |
| GitHub Actions ([run #1](https://github.com/exilens-akm/EXILENS/actions/runs/45623910607), commit `6255fa2`) | all 3 jobs succeeded |

Repository: `exilens-akm/EXILENS`, branch `feat/react-fullstack` (based on `ai/integration`), PR #27 into `main`, approved.

## Layout

See ARCHITECTURE.md.
