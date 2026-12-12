# Test report

Revision: final codebase, 2026-12-09. Local machine: Windows 11, Python 3.11.9,
Node 24, Microsoft Edge (Playwright channel `msedge`). Run everything with
`powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1`.

## Local run (2026-12-09)

| Suite | Command | Result |
| --- | --- | --- |
| Backend lint (Ruff) | `cd backend; .venv\Scripts\ruff check .` | all checks passed |
| Backend, SQLite (offline socket guard: no test reaches the network) | `backend\.venv\Scripts\python.exe backend\tools\offline_pytest.py -q` | **456 passed**, 61 test modules |
| Frontend lint (ESLint) | `npm run lint` | no errors or warnings |
| Frontend type check | `npm run typecheck` | clean |
| Frontend unit tests (Vitest) | `npx vitest run` | **41 passed** |
| Translation coverage (EN/AZ/RU) | `node scripts/i18n-keys.mjs` | **0 missing** of 1,681 used keys |
| Production build | `npm run build` | built |
| End-to-end, visual and accessibility (Playwright + axe-core, WCAG 2.1 A/AA) | `npx playwright test` | **34 passed** in 9 spec files; axe scans of every workspace page in dark and light themes and of the home page report no serious or critical violations |

The Playwright run also writes the real browser screenshots in `evidence/screenshots/` (121 images: every workspace
page at 1920×1080, 1366×768, tablet and phone sizes, in English, Azerbaijani and Russian, dark and light) and
`evidence/accessibility-axe.json`.

## Continuous integration

Every pull request and every merge to `main` runs `.github/workflows/ci.yml` on GitHub Actions: backend on SQLite,
backend on **PostgreSQL 17**, and the frontend (type check, Vitest, build, Playwright on Chromium). All merges from
#43 to #50 completed successfully, including the PostgreSQL 17 job.

## End-to-end coverage (Playwright)

| Spec | What it covers |
| --- | --- |
| `workflows.spec.ts` (9) | registration, sign-in and sign-out, findings review and attribution, investigations, analyst restrictions, cross-tenant isolation probe |
| `visual.spec.ts` (7) | every page at four viewports and three languages, dialogs and drawers, axe scans, light theme switch and persistence |
| `automatic.spec.ts` (4) | admin console, monitoring catalog and bulk import, customer coverage view, administrators |
| `mfa.spec.ts` (4) | two-factor setup and sign-in, workspace requirement, member removal |
| `email.spec.ts` (4) | email verification, password reset, email change, Google sign-in options |
| `landing.spec.ts` (2) | home page content and gallery, axe in both themes, sign-in and open-platform buttons |
| `phase1.spec.ts` (2) | bulk asset import, onboarding checklist, password security |
| `leakdump.spec.ts` (1) | leak dump upload, filtering in the browser, masked findings |
| `notifications.spec.ts` (1) | webhook settings and test delivery |

## Live checks on https://exilens.site (2026-12-01)

| Check | Result |
| --- | --- |
| Public pages: home, sign-in, registration, admin sign-in, Terms, Privacy | 200, rendered in all three languages |
| `GET /api/v1/health` | 200, database ok |
| Protected endpoints without a session (`/auth/session`, `/findings`, `/platform/dashboard`) | 401 |
| `http://` and `www.` addresses | 301 to `https://exilens.site`, path and query kept |
| TLS | Let's Encrypt certificate, valid to 2027-02-24 |
| Security headers | CSP, HSTS, X-Frame-Options, nosniff, Referrer-Policy, COOP, Permissions-Policy present |
| CORS from a foreign origin | no `Access-Control-*` headers (refused) |
| Worker | catalog Telegram channels, Certificate Transparency, GitHub code search, breach check and ransomware leak sites all reported "Succeeded"; a leak posted in a monitored channel produced findings and a Telegram alert |
| Dependencies | `npm audit` 0 vulnerabilities; `pip-audit -r backend/requirements.txt` "No known vulnerabilities found" |
| Secrets | no tokens or keys in the repository or in the history of `main` |

## Not tested

Load and performance testing, a third-party penetration test, and a manual screen-reader audit.
