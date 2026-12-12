import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ensureWorkspace, PASSWORD, signIn } from './helpers';

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });
// Listed in EXILENS_PLATFORM_ADMINS by playwright.config.ts.
const ADMIN = { company: 'EXILENS Platform', email: 'admin@platform.example' };
const CUSTOMER = { company: 'Customer Ltd', email: 'owner@customer.example' };

test.describe.configure({ mode: 'serial' });

test('platform administrator curates the automatic monitoring catalog', async ({ page, request }) => {
  await ensureWorkspace(request, ADMIN.company, ADMIN.email, false);
  await signIn(page, ADMIN.email);
  await page.getByTestId('nav-admin').click();
  await expect(page.getByTestId('admin-dashboard')).toContainText('Workspaces');
  await page.screenshot({ path: `${OUT}/admin-console-dashboard-1920x1080.png` });
  await page.getByTestId('admin-nav-monitoring').click();
  const settings = page.getByTestId('platform-settings');
  await expect(settings).toContainText('Search providers');
  await expect(settings.getByTestId('key-github_token')).toContainText('Not configured');
  await expect(settings.getByLabel('Keywords (comma-separated)')).toHaveValue(/leak, combolist/);
  await expect(settings).toContainText('No channels are waiting for a decision.');
  const catalog = page.getByTestId('platform-catalog');
  await expect(catalog).toContainText('The catalog is empty.');

  await catalog.getByLabel('Public channel username or HTTPS feed').fill('https://t.me/Leak_Market_Demo');
  await catalog.getByLabel('Label shown to customers').fill('Leak market (demo)');
  await catalog.getByRole('button', { name: 'Add', exact: true }).click();
  const table = page.getByTestId('catalog-table');
  await expect(table).toContainText('Leak market (demo)');
  await expect(table).toContainText('leak_market_demo');
  await expect(table).toContainText('Waiting for the first check');

  // A private invite link is refused by the server.
  await catalog.getByLabel('Public channel username or HTTPS feed').fill('t.me/+AbCdEf');
  await catalog.getByLabel('Label shown to customers').fill('Private');
  await catalog.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByText(/Expected public channel username/)).toBeVisible();
  await page.screenshot({ path: `${OUT}/platform-catalog-1920x1080.png` });

  // Many sources at once: valid ones are added, duplicates and unsupported addresses are reported per line.
  const bulk = page.getByTestId('catalog-bulk');
  await bulk.getByTestId('catalog-bulk-text').fill(['@bulk_leaks_one', 't.me/bulk_leaks_two, Bulk two', '@bulk_leaks_one',
    't.me/+PrivateInvite'].join('\n'));
  await bulk.getByTestId('catalog-bulk-submit').click();
  const results = bulk.getByTestId('catalog-bulk-result');
  await expect(results.getByRole('listitem')).toHaveCount(4);
  await expect(results).toContainText('Already in the catalog');
  await expect(results).toContainText('Not added');
  await expect(table).toContainText('Bulk two');
});

test('customers see automatic coverage by label, and no catalog tab', async ({ page, request }) => {
  await ensureWorkspace(request, CUSTOMER.company, CUSTOMER.email, false);
  await signIn(page, CUSTOMER.email);
  await page.getByTestId('nav-sources').click();
  const card = page.getByTestId('automatic-monitoring');
  await expect(card).toContainText('Automatic monitoring');
  await expect(card).toContainText('Leak market (demo)');
  await expect(card).toContainText('Certificate Transparency');
  await expect(card).toContainText('Your email assets in known data breaches');
  await expect(card).toContainText('Public code that mentions your domain');
  await expect(card).toContainText('Not enabled yet');
  await expect(card).toContainText('Verify a domain in Assets to start automatic monitoring.');
  await expect(card).not.toContainText('leak_market_demo');
  await page.screenshot({ path: `${OUT}/automatic-monitoring-1920x1080.png` });

  await expect(page.getByTestId('nav-admin')).toHaveCount(0);                     // no admin panel for customers
  await page.goto('/admin');
  await expect(page.getByTestId('admin-denied')).toBeVisible();
  const denied = await page.request.get('/api/v1/platform/catalog');
  expect(denied.status()).toBe(404);
});

test('administrators are managed in the admin panel', async ({ page, request }) => {
  await ensureWorkspace(request, ADMIN.company, ADMIN.email, false);
  await ensureWorkspace(request, 'Second Admin Ltd', 'second@admin.example', false);
  await signIn(page, ADMIN.email);
  await page.getByTestId('nav-admin').click();
  await page.getByTestId('admin-nav-admins').click();
  const card = page.getByTestId('admin-admins');
  await expect(card).toContainText(ADMIN.email);
  await expect(card).toContainText('Server setting');
  await card.getByTestId('admin-email').fill('second@admin.example');
  await card.getByTestId('admin-add').click();
  await expect(card).toContainText('second@admin.example');
  await page.screenshot({ path: `${OUT}/admin-panel-1920x1080.png` });
  await card.getByRole('button', { name: 'Remove' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove administrator' }).click();
  await expect(card).not.toContainText('second@admin.example');
});

test('the admin console has its own sign-in page and workspace list', async ({ page, request }) => {
  await ensureWorkspace(request, ADMIN.company, ADMIN.email, false);
  await page.goto('/admin/workspaces?lang=en');
  await expect(page).toHaveURL(/\/admin\/login/);
  await expect(page.getByTestId('admin-login-badge')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Platform administration' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Create a workspace' })).toHaveCount(0);
  await page.screenshot({ path: `${OUT}/admin-console-login-1920x1080.png` });
  await page.getByTestId('login-email').fill(ADMIN.email);
  await page.getByTestId('login-password').fill(PASSWORD);
  await page.getByTestId('login-submit').click();
  await expect(page.getByTestId('admin-dashboard')).toBeVisible();
  await page.getByTestId('admin-nav-workspaces').click();
  await expect(page.getByTestId('admin-workspaces')).toContainText(ADMIN.company);
  await page.getByTestId('admin-to-workspace').click();
  await expect(page).toHaveURL(/\/overview/);
});
