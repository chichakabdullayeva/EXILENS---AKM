// Takes the product screenshots shown on the landing page from a locally running EXILENS (synthetic demo data only).
//   1. Start the app:   backend\.venv\Scripts\python.exe backend\tools\run_local.py --port 8000
//   2. Run:             node scripts/landing-screenshots.mjs [http://localhost:8000]
// A throw-away workspace with a random password is created on that local server; nothing real is captured.
import { chromium } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const BASE = process.argv[2] ?? 'http://localhost:8000';
const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../src/assets/landing');
mkdirSync(OUT, { recursive: true });

const email = `landing-${randomBytes(4).toString('hex')}@northwind.example`;
const password = randomBytes(18).toString('base64url');
const browser = await chromium.launch({ channel: process.env.EXILENS_E2E_CHANNEL ?? 'msedge' });  // same browser as the E2E tests
const context = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
const page = await context.newPage();

const registered = await page.request.post('/api/v1/auth/register', {
  data: { company: 'Northwind Security', email, password, accept_terms: true },
});
if (registered.status() !== 201) throw new Error(`register failed: ${registered.status()}`);
const csrf = (await registered.json()).csrf;
await page.request.post('/api/v1/settings/demo', { headers: { 'X-CSRF-Token': csrf } });

async function shot(path, name, theme, scrollTo) {
  await page.addInitScript((value) => { localStorage.setItem('exilens.theme', value); localStorage.setItem('exilens.locale', 'en'); }, theme);
  await page.goto(path);
  await page.waitForLoadState('networkidle');
  if (scrollTo) {
    await page.getByTestId(scrollTo).waitFor();
    // Put the element just below the sticky header, so the KPIs and charts fill the frame.
    await page.getByTestId(scrollTo).evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 64));
  }
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${OUT}/${name}.jpg`, type: 'jpeg', quality: 82 });
  console.log('saved', name);
}

await shot('/overview', 'overview-dark', 'dark', 'kpi-high');
await shot('/findings', 'findings-dark', 'dark');
await shot('/analysis', 'analysis-dark', 'dark');
await shot('/overview', 'overview-light', 'light', 'kpi-high');
await browser.close();
