import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { ANALYST, OTHER, OWNER, PASSWORD, ensureAnalyst, ensureWorkspace, signIn } from './helpers';

test.describe.configure({ mode: 'serial' });

test.beforeAll(async ({ playwright, baseURL }) => {
  const request = await playwright.request.newContext({ baseURL });
  await ensureAnalyst(request);
  const other = await playwright.request.newContext({ baseURL });
  await ensureWorkspace(other, OTHER.company, OTHER.email);
  await request.dispose();
  await other.dispose();
});

test('register, sign out and sign in again', async ({ page }) => {
  await page.goto('/register');
  await page.getByTestId('register-company').fill('E2E Registration');
  await page.getByTestId('register-email').fill('owner@e2e-registration.example');
  await page.getByTestId('register-password').fill('short');
  await page.getByTestId('register-confirm').fill('short');
  await page.getByTestId('register-submit').click();
  await expect(page.getByText('Use a password of 12 to 256 characters.')).toBeVisible();
  await expect(page.getByText('Accept the Terms of Service and Privacy Policy to continue.')).toBeVisible();
  await page.getByTestId('register-password').fill(PASSWORD);
  await page.getByTestId('register-confirm').fill(PASSWORD);
  await page.getByTestId('register-terms').check();
  await page.getByTestId('register-submit').click();
  await expect(page).toHaveURL(/\/overview/);
  await expect(page.getByRole('heading', { name: 'E2E Registration' })).toBeVisible();
  await expect(page.getByText('Welcome to EXILENS.')).toBeVisible();
  // The session cookie is HttpOnly: page script cannot read it.
  expect(await page.evaluate(() => document.cookie)).not.toContain('exilens');
  expect(await page.evaluate(() => JSON.stringify(window.localStorage))).not.toMatch(/csrf|session/i);
  await page.getByTestId('sign-out').click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto('/overview');
  await expect(page).toHaveURL(/\/login/);
  await signIn(page, 'owner@e2e-registration.example');
});

test('wrong password shows an error and does not sign in', async ({ page }) => {
  await page.goto('/login');
  await page.getByTestId('login-email').fill(OWNER.email);
  await page.getByTestId('login-password').fill('not-the-password');
  await page.getByTestId('login-submit').click();
  await expect(page.getByTestId('login-error')).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test('overview shows real counts that match the findings list', async ({ page }) => {
  await signIn(page, OWNER.email);
  const high = await page.getByTestId('kpi-high').locator('p').nth(1).innerText();
  const total = await page.getByTestId('kpi-indicators').locator('p').nth(1).innerText();
  await page.getByTestId('nav-findings').click();
  await expect(page.getByTestId('findings-table')).toBeVisible();
  await expect(page.getByText(`${total} matching findings`)).toBeVisible();
  await page.getByTestId('report-filters').click();
  await page.getByRole('button', { name: 'Medium', exact: true }).click();
  await page.getByRole('button', { name: 'Low', exact: true }).click();
  await page.keyboard.press('Escape');
  await expect(page.getByText(`${high} matching findings`)).toBeVisible();
  await page.getByTestId('report-filters').click();
  await page.getByRole('button', { name: 'Reset filters' }).click();
  await page.keyboard.press('Escape');
  await expect(page.getByText(`${total} matching findings`)).toBeVisible();
});

test('search, open a finding, record a decision and create an investigation', async ({ page }) => {
  await signIn(page, OWNER.email);
  await page.keyboard.press('Control+k');
  const input = page.getByTestId('global-search-input');
  await expect(input).toBeFocused();
  await input.fill('training');
  const option = page.getByRole('option').first();
  await expect(option).toBeVisible();
  await expect(page.getByRole('dialog', { name: 'Global search' })).not.toContainText('FAKE_ONLY');
  await input.press('Escape');
  await expect(page.getByRole('dialog', { name: 'Global search' })).toBeHidden();

  await page.getByTestId('nav-findings').click();
  await page.getByTestId('findings-search').fill('pastebin');
  await page.getByTestId('findings-table').locator('tbody tr').first().click();
  const drawer = page.getByTestId('finding-detail');
  await expect(drawer).toBeVisible();
  await expect(drawer).not.toContainText('FAKE_ONLY');
  await drawer.getByLabel('Attribution decision').selectOption('Needs evidence');
  await drawer.getByLabel('Decision reason').fill('E2E: awaiting the original post.');
  await drawer.getByRole('button', { name: 'Save decision' }).click();
  await expect(page.getByText('Attribution decision saved.')).toBeVisible();
  await expect(drawer.getByText('E2E: awaiting the original post.')).toBeVisible();

  await drawer.getByTestId('create-investigation').click();
  await page.getByLabel('Investigation note').fill('Opened by the E2E workflow.');
  await page.getByTestId('create-investigation-submit').click();
  await expect(page.getByText(/Investigation #\d+ opened\./)).toBeVisible();
  await expect(drawer.getByRole('link', { name: /#\d+ · / })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('drawer')).toBeHidden();

  await page.getByTestId('nav-investigations').click();
  await page.getByTestId('cases-table').locator('tbody tr').first().click();
  const detail = page.getByTestId('case-detail');
  await expect(detail).toContainText('Opened by the E2E workflow.');
  await expect(page.getByTestId('jira-panel')).toContainText('Not configured');
  await page.getByTestId('edit-case').click();
  const form = page.getByTestId('case-form');
  await form.getByLabel('Incident status').selectOption('Investigating');
  await form.getByLabel('Investigation note').fill('Moved to investigating.');
  await page.getByTestId('save-case').click();
  await expect(page.getByText('Investigation updated.')).toBeVisible();
  await expect(page.getByTestId('case-detail')).toContainText('Moved to investigating.');
});

test('assets show DNS instructions and sources require a verified domain', async ({ page }) => {
  await signIn(page, OWNER.email);
  await page.getByTestId('nav-assets').click();
  await page.getByTestId('add-asset').click();
  await page.getByTestId('asset-value').fill('e2e-new.example');
  await page.getByTestId('save-asset').click();
  await expect(page.getByTestId('dns-instructions')).toContainText('_exilens.e2e-new.example');
  await expect(page.getByTestId('dns-instructions')).toContainText(/exilens=/);
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('assets-table')).toContainText('Awaiting DNS verification');
  await page.getByTestId('nav-sources').click();
  await expect(page.getByText('Verify a domain in Assets to schedule a source.')).toBeVisible();
});

test('alerts and reports use real records and download a masked CSV', async ({ page }) => {
  await signIn(page, OWNER.email);
  await page.getByTestId('nav-alerts').click();
  await expect(page.getByTestId('page-alerts')).toBeVisible();
  await expect(page.getByTestId('telegram-settings')).toContainText('Not configured');
  await page.getByTestId('nav-reports').click();
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByTestId('export-csv').click()]);
  const csv = readFileSync((await download.path())!, 'utf8');
  expect(csv).toContain('Indicator (masked)');
  expect(csv).not.toContain('FAKE_ONLY');
  expect(csv.toLowerCase()).not.toContain('contoso');
  const [pdf] = await Promise.all([page.waitForEvent('download'), page.getByTestId('export-pdf').click()]);
  expect(readFileSync((await pdf.path())!).subarray(0, 4).toString()).toBe('%PDF');
});

test('language switch translates the shell and persists', async ({ page }) => {
  await signIn(page, OWNER.email);
  await page.getByTestId('language-selector').click();
  await page.getByTestId('language-az').click();
  await expect(page.getByTestId('nav-findings')).toContainText('Tapıntılar');
  await page.reload();
  await expect(page.getByTestId('nav-findings')).toContainText('Tapıntılar');
  await page.getByTestId('language-selector').click();
  await page.getByTestId('language-ru').click();
  await expect(page.getByTestId('nav-findings')).toContainText('Находки');
  await page.getByTestId('language-selector').click();
  await page.getByTestId('language-en').click();
});

test('analyst sees the workspace but not owner controls', async ({ page }) => {
  await signIn(page, ANALYST.email);
  await expect(page.getByTestId('workspace-identity')).toContainText('Analyst');
  await page.getByTestId('nav-assets').click();
  await expect(page.getByTestId('add-asset')).toHaveCount(0);
  await expect(page.getByText(/Analyst access/)).toBeVisible();
  await page.getByTestId('nav-alerts').click();
  await expect(page.getByText('Workspace Owners configure Telegram delivery.')).toBeVisible();
  await page.getByTestId('nav-settings').click();
  await expect(page.getByText('Add an analyst')).toHaveCount(0);
  // The server refuses owner actions even if the UI is bypassed.
  const status = await page.evaluate(async () => {
    const session = await (await fetch('/api/v1/auth/session')).json();
    const response = await fetch('/api/v1/assets', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf },
      body: JSON.stringify({ kind: 'Domain', value: 'bypass.example' }),
    });
    return response.status;
  });
  expect(status).toBe(403);
});

test('one tenant cannot read another tenant through the browser session', async ({ page }) => {
  await signIn(page, OTHER.email);
  const result = await page.evaluate(async () => {
    const own = await (await fetch('/api/v1/findings?page_size=100')).json();
    const probes = [];
    for (let id = 1; id <= 60; id += 1) {
      if (own.items.some((f: { id: number }) => f.id === id)) continue;
      probes.push((await fetch(`/api/v1/findings/${id}`)).status);
    }
    const search = await (await fetch('/api/v1/search?q=northwind')).json();
    return { probes, search: search.total };
  });
  expect(result.probes.every((status: number) => status === 404)).toBeTruthy();
  expect(result.search).toBe(0);
});
