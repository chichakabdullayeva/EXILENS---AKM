import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ensureWorkspace, signIn } from './helpers';

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });
const OWNER = { company: 'Webhook Works', email: 'owner@webhookworks.example' };

// No request leaves the test machine: only destinations refused before DNS are submitted. Delivery itself is covered
// by backend/tests/test_webhooks_reports.py with substituted DNS and transport.
test('owners manage the webhook and see the weekly report', async ({ page, request }) => {
  await ensureWorkspace(request, OWNER.company, OWNER.email, true);
  await signIn(page, OWNER.email);
  await page.getByTestId('nav-settings').click();
  await page.getByRole('tab', { name: 'Integrations' }).click();
  const card = page.getByTestId('webhook-settings');
  await expect(card).toContainText('Not configured');
  await card.getByLabel('Webhook URL').fill('http://hooks.example/plain-http');
  await card.getByTestId('webhook-save').click();
  await expect(page.getByText('Use a public HTTPS webhook URL on port 443. All destination addresses must be public.').first()).toBeVisible();
  await card.getByLabel('Webhook URL').fill('https://127.0.0.1/internal');
  await card.getByTestId('webhook-save').click();
  await expect(card).toContainText('Not configured');
  await expect(page.getByText('Webhook', { exact: true }).first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/webhook-settings-1920x1080.png` });

  await page.getByTestId('nav-reports').click();
  const weekly = page.getByTestId('weekly-report');
  await expect(weekly).toContainText('Weekly exposure report');
  await expect(weekly).toContainText('Connect a webhook or Telegram to receive the weekly report.');
  await expect(weekly.getByTestId('weekly-send')).toBeDisabled();
  await expect(weekly.getByTestId('weekly-preview')).toContainText('Last seven days');
  const enable = weekly.getByRole('switch', { name: 'Send the weekly report' });
  await expect(enable).toHaveAttribute('aria-checked', 'false');
  await enable.click();
  await expect(enable).toHaveAttribute('aria-checked', 'true');
  await expect(weekly).toContainText('Next report');
  await expect(weekly).not.toContainText('Off');
  await weekly.scrollIntoViewIfNeeded();
  await page.waitForTimeout(400); // let the switch transition finish before the evidence screenshot
  await page.screenshot({ path: `${OUT}/weekly-report-1920x1080.png` });
});
