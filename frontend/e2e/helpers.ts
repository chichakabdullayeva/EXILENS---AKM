import { expect, type APIRequestContext, type Page } from '@playwright/test';

// Synthetic accounts created by the tests in a disposable database.
export const PASSWORD = 'e2e-synthetic-password';
export const OWNER = { company: 'Northwind Security', email: 'owner@northwind.example' };
export const ANALYST = { email: 'analyst@northwind.example' };
export const OTHER = { company: 'Contoso Labs', email: 'owner@contoso.example' };

async function csrf(request: APIRequestContext): Promise<string> {
  const session = await request.get('/api/v1/auth/session');
  expect(session.ok()).toBeTruthy();
  return (await session.json()).csrf as string;
}

/** Create a workspace through the API (idempotent per run) and leave the request context signed in. */
export async function ensureWorkspace(request: APIRequestContext, company: string, email: string, demo = true) {
  const registered = await request.post('/api/v1/auth/register', { data: { company, email, password: PASSWORD, accept_terms: true } });
  if (registered.status() === 201) {
    const token = (await registered.json()).csrf as string;
    if (demo) expect((await request.post('/api/v1/settings/demo', { headers: { 'X-CSRF-Token': token } })).status()).toBe(201);
    await request.post('/api/v1/assets', { data: { kind: 'Domain', value: email.split('@')[1], priority: 'High' }, headers: { 'X-CSRF-Token': token } });
    return token;
  }
  const login = await request.post('/api/v1/auth/login', { data: { email, password: PASSWORD } });
  expect(login.ok()).toBeTruthy();
  return csrf(request);
}

export async function ensureAnalyst(request: APIRequestContext) {
  const token = await ensureWorkspace(request, OWNER.company, OWNER.email);
  await request.post('/api/v1/settings/analysts', { data: { email: ANALYST.email, password: PASSWORD }, headers: { 'X-CSRF-Token': token } });
}

export async function signIn(page: Page, email: string, locale = 'en') {
  await page.goto(`/login?lang=${locale}`);
  await page.getByTestId('login-email').fill(email);
  await page.getByTestId('login-password').fill(PASSWORD);
  await page.getByTestId('login-submit').click();
  await expect(page).toHaveURL(/\/overview/);
  await expect(page.getByTestId('kpi-high')).toBeVisible();
}

export async function setLocale(page: Page, locale: 'en' | 'az' | 'ru') {
  await page.evaluate((value) => window.localStorage.setItem('exilens.locale', value), locale);
}

/** Brings the public-page motion (fade-ins, the example detection feed) to its final frame before a contrast scan.
 *  axe measures one still moment, so a card caught half-faded would be reported against a frame no visitor reads.
 *  Every animation ends in exactly the state reduced motion shows, and with it the sections that have not scrolled
 *  into view yet are visible too, so the scan covers the whole page. Call `resumeMotion` afterwards. */
export async function stillFrame(page: Page) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => document.getAnimations()
    .every((animation) => animation.playState !== 'running' || animation.effect?.getTiming().iterations === Infinity));
}

export async function resumeMotion(page: Page) {
  await page.emulateMedia({ reducedMotion: null });
}
