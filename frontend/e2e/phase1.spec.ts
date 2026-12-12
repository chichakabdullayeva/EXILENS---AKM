import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { PASSWORD, signIn } from './helpers';

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });
const OWNER = 'owner@phase1.example';

test.describe.configure({ mode: 'serial' });

test('registration with profile, checklist and bulk import', async ({ page }) => {
  await page.goto('/register');
  await page.getByTestId('register-company').fill('Phase One Ltd');
  await page.getByTestId('register-domain').fill('phase1.example');
  await page.getByTestId('register-industry').selectOption('Finance');
  await page.getByTestId('register-email').fill(OWNER);
  await page.getByTestId('register-password').fill(PASSWORD);
  await page.getByTestId('register-confirm').fill(PASSWORD);
  await page.getByTestId('register-terms').check();
  await page.screenshot({ path: `${OUT}/register-profile-1366x768.png`, fullPage: true });
  await page.getByTestId('register-submit').click();
  await expect(page).toHaveURL(/\/overview/);

  const checklist = page.getByTestId('onboarding');
  await expect(checklist).toBeVisible();
  await expect(page.getByTestId('onboarding-domain')).toHaveAttribute('data-done', 'true');
  await expect(page.getByTestId('onboarding-verify')).toHaveAttribute('data-done', 'false');
  await page.screenshot({ path: `${OUT}/onboarding-checklist-1920x1080.png` });

  await page.getByTestId('nav-assets').click();
  await page.getByTestId('import-assets').click();
  await page.getByTestId('bulk-text').fill('security@phase1.example\n203.0.113.9\nphase1-org/web\nBrand,Phase One\nphase1.example\nnot valid');
  await page.getByTestId('bulk-preview').click();
  const result = page.getByTestId('bulk-result');
  await expect(result).toContainText('Will be added: 4');
  await expect(result).toContainText('Already registered: 1');
  await expect(result).toContainText('Invalid: 1');
  await page.screenshot({ path: `${OUT}/bulk-import-preview-1920x1080.png` });
  await page.getByTestId('bulk-apply').click();
  await expect(page.getByText('4 assets added.')).toBeVisible();

  await page.getByRole('tab', { name: 'Secret fingerprints' }).click();
  await page.getByTestId('bulk-secrets').fill('sk_live_EXAMPLE_ONLY_0123456789');
  const requests: string[] = [];
  page.on('request', (request) => requests.push(request.postData() ?? ''));
  await page.getByTestId('bulk-preview').click();
  await expect(result).toContainText('Will be added: 1');
  await page.getByTestId('bulk-apply').click();
  await expect(page.getByText('1 assets added.')).toBeVisible();
  expect(requests.join('\n')).not.toContain('sk_live_EXAMPLE_ONLY');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('assets-table')).toContainText('Secret SHA-256');
  await expect(page.getByTestId('assets-table')).toContainText('security@phase1.example');

  await page.getByTestId('nav-overview').click();
  await expect(page.getByTestId('onboarding-assets')).toHaveAttribute('data-done', 'true');
  await expect(page.getByTestId('onboarding-secrets')).toHaveAttribute('data-done', 'true');
});

test('security settings, owner-required password change and forced change screen', async ({ page, browser }) => {
  await signIn(page, OWNER);
  await page.getByTestId('nav-settings').click();
  await page.getByRole('tab', { name: 'Team' }).click();
  await page.getByLabel('Analyst email').fill('analyst@phase1.example');
  await page.getByLabel('Analyst password (12+ characters)').fill(PASSWORD);
  await page.getByRole('button', { name: 'Create analyst' }).click();
  await expect(page.getByText('Analyst added.')).toBeVisible();

  await page.getByRole('tab', { name: 'Security' }).click();
  const table = page.getByTestId('members-security');
  await expect(table).toContainText('analyst@phase1.example');
  await page.screenshot({ path: `${OUT}/settings-security-1920x1080.png`, fullPage: true });
  await table.getByRole('button', { name: 'Require password change' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Require password change' }).click();
  await expect(table).toContainText('Requested by Owner');

  const context = await browser.newContext();
  const analyst = await context.newPage();
  await analyst.goto('/login');
  await analyst.getByTestId('login-email').fill('analyst@phase1.example');
  await analyst.getByTestId('login-password').fill(PASSWORD);
  await analyst.getByTestId('login-submit').click();
  await expect(analyst.getByTestId('forced-password-change')).toBeVisible();
  await analyst.screenshot({ path: `${OUT}/forced-password-change-1366x768.png` });
  await analyst.getByTestId('pw-current').fill(PASSWORD);
  await analyst.getByTestId('pw-new').fill('a-brand-new-password-1');
  await analyst.getByTestId('pw-confirm').fill('a-brand-new-password-1');
  await analyst.getByTestId('pw-submit').click();
  await expect(analyst.getByTestId('kpi-high')).toBeVisible();
  await context.close();
});
