import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ensureWorkspace, OWNER, resumeMotion, signIn, stillFrame } from './helpers';

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });

async function serious(page: Page) {
  await stillFrame(page);
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  await resumeMotion(page);
  return result.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious')
    .map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`);
}

test('the home page introduces EXILENS and leads to sign-in', async ({ page }) => {
  await page.goto('/?lang=en');
  const landing = page.getByTestId('landing');
  await expect(landing.getByRole('heading', { level: 1 })).toHaveText('See leaked company data before attackers use it');
  await expect(landing.getByRole('heading', { name: 'Everything a security team needs to catch leaks' })).toBeVisible();
  await expect(landing.getByRole('link', { name: 'Terms of Service' })).toBeVisible();
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: `${OUT}/landing-1920x1080.png` });
  expect(await serious(page)).toEqual([]);

  // Screen gallery switches between real product screenshots.
  await page.getByTestId('landing-screen-findings').click();
  await expect(page.getByTestId('landing-screen-findings')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('img', { name: /findings list/ })).toBeVisible();

  // Light theme passes the same scan.
  await page.getByTestId('theme-selector').click();
  await page.getByTestId('theme-light').click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.waitForTimeout(400);                       // let the button colour transitions finish before measuring contrast
  expect(await serious(page)).toEqual([]);
  await page.getByTestId('theme-selector').click();
  await page.getByTestId('theme-dark').click();

  await page.getByTestId('landing-sign-in').click();
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByTestId('login-email')).toBeVisible();
});

test('signed in, the home page button opens the platform', async ({ page, request }) => {
  await ensureWorkspace(request, OWNER.company, OWNER.email);
  await signIn(page, OWNER.email);
  await page.goto('/');
  await expect(page.getByTestId('landing')).toBeVisible();
  await expect(page.getByTestId('landing-sign-in')).toHaveCount(0);
  await page.getByTestId('landing-open-platform').click();
  await expect(page).toHaveURL(/\/overview/);
  await expect(page.getByTestId('kpi-high')).toBeVisible();
});
