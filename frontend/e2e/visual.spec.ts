import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ANALYST, OWNER, ensureAnalyst, resumeMotion, setLocale, signIn, stillFrame } from './helpers';

// Real browser screenshots for release evidence (no generated images).
const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });
const PAGES = ['overview', 'findings', 'assets', 'attack-surface', 'sources', 'investigations', 'alerts', 'analysis', 'reports', 'settings'];
const VIEWPORTS = {
  '1920x1080': { width: 1920, height: 1080 },
  '1366x768': { width: 1366, height: 768 },
  'tablet-768': { width: 768, height: 1024 },
  'mobile-375': { width: 375, height: 812 },
};

test.describe.configure({ mode: 'serial' });

test.beforeAll(async ({ playwright, baseURL }) => {
  const request = await playwright.request.newContext({ baseURL });
  await ensureAnalyst(request);
  await request.dispose();
});

async function settle(page: Page) {
  await page.waitForLoadState('networkidle');
  await expect(page.locator('[role="status"]:has-text("Loading")')).toHaveCount(0);
  await page.waitForTimeout(250);
}

async function shot(page: Page, name: string, fullPage = true) {
  await settle(page);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage });
}

async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, 'page must not scroll horizontally').toBeLessThanOrEqual(1);
}

test('authentication screens', async ({ page }) => {
  for (const [label, viewport] of Object.entries(VIEWPORTS)) {
    await page.setViewportSize(viewport);
    await page.goto('/login');
    await shot(page, `login-${label}-en`, false);
    await noHorizontalOverflow(page);
  }
  await page.setViewportSize(VIEWPORTS['1920x1080']);
  for (const locale of ['az', 'ru']) {
    await page.goto(`/login?lang=${locale}`);
    await shot(page, `login-1920x1080-${locale}`, false);
  }
  await page.goto('/register?lang=en');
  await shot(page, 'register-1920x1080-en', false);
  await page.setViewportSize(VIEWPORTS['mobile-375']);
  await page.goto('/register');
  await shot(page, 'register-mobile-375-en');
  await noHorizontalOverflow(page);
});

test('all workspace screens at every viewport (Owner, English)', async ({ page }) => {
  await page.setViewportSize(VIEWPORTS['1920x1080']);
  await signIn(page, OWNER.email);
  for (const [label, viewport] of Object.entries(VIEWPORTS)) {
    await page.setViewportSize(viewport);
    for (const name of PAGES) {
      await page.goto(`/${name}`);
      await expect(page.getByTestId(`page-${name}`)).toBeVisible();
      await shot(page, `${name}-${label}-owner-en`, label !== '1920x1080' || name !== 'overview' ? true : false);
      await noHorizontalOverflow(page);
    }
  }
  await page.setViewportSize(VIEWPORTS['1920x1080']);
  await page.goto('/overview');
  await shot(page, 'overview-1920x1080-owner-en-full', true);
});

test('Azerbaijani and Russian layouts', async ({ page }) => {
  await signIn(page, OWNER.email);
  for (const locale of ['az', 'ru'] as const) {
    await setLocale(page, locale);
    for (const [label, viewport] of Object.entries({ '1920x1080': VIEWPORTS['1920x1080'], '1366x768': VIEWPORTS['1366x768'], 'mobile-375': VIEWPORTS['mobile-375'] })) {
      await page.setViewportSize(viewport);
      for (const name of label === '1920x1080' ? PAGES : ['overview', 'findings', 'settings']) {
        await page.goto(`/${name}`);
        await expect(page.getByTestId(`page-${name}`)).toBeVisible();
        await shot(page, `${name}-${label}-owner-${locale}`);
        await noHorizontalOverflow(page);
      }
    }
  }
  await setLocale(page, 'en');
});

test('analyst views', async ({ page }) => {
  await signIn(page, ANALYST.email);
  for (const name of PAGES) {
    await page.goto(`/${name}`);
    await expect(page.getByTestId(`page-${name}`)).toBeVisible();
    await shot(page, `${name}-1920x1080-analyst-en`);
  }
});

test('dialogs, dropdowns, drawers, focus, loading and error states', async ({ page }) => {
  await signIn(page, OWNER.email);
  await page.keyboard.press('Control+k');
  await page.getByTestId('global-search-input').fill('pastebin');
  await expect(page.getByRole('option').first()).toBeVisible();
  await shot(page, 'global-search-1920x1080-en', false);
  await page.keyboard.press('ArrowDown');
  await shot(page, 'global-search-keyboard-1920x1080-en', false);
  await page.keyboard.press('Escape');

  await page.getByTestId('language-selector').click();
  await shot(page, 'language-dropdown-1920x1080', false);
  await page.keyboard.press('Escape');
  await page.getByTestId('report-filters').click();
  await shot(page, 'report-filters-dropdown-1920x1080', false);
  await page.keyboard.press('Escape');
  await page.getByTestId('date-range').click();
  await shot(page, 'date-range-dropdown-1920x1080', false);
  await page.keyboard.press('Escape');

  await page.goto('/findings');
  await page.getByTestId('findings-table').locator('tbody tr').first().click();
  await expect(page.getByTestId('finding-detail')).toBeVisible();
  await shot(page, 'finding-drawer-1920x1080-en', false);
  await page.keyboard.press('Escape');

  await page.goto('/assets');
  await page.getByTestId('assets-table').locator('tbody tr').first().click();
  await expect(page.getByTestId('asset-detail')).toBeVisible();
  await shot(page, 'asset-drawer-dns-1920x1080-en', false);
  await page.keyboard.press('Escape');

  await page.goto('/overview');
  await settle(page);
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  await shot(page, 'keyboard-focus-1920x1080', false);

  await page.route('**/api/v1/overview**', async (route) => {
    await new Promise((r) => setTimeout(r, 1500));
    await route.continue().catch(() => undefined);
  });
  await page.goto('/overview');
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/loading-state-1920x1080.png` });
  await expect(page.getByTestId('kpi-high')).toBeVisible({ timeout: 15_000 });
  await page.unroute('**/api/v1/overview**');
  await page.route('**/api/v1/findings?**', (route) => route.fulfill({
    status: 500, contentType: 'application/json',
    body: JSON.stringify({ error: { status: 500, message: 'Something went wrong. Try again.' } }),
  }));
  await page.goto('/findings');
  await expect(page.getByText('Something went wrong. Try again.')).toBeVisible();
  await page.screenshot({ path: `${OUT}/error-state-1920x1080.png` });
  await page.unroute('**/api/v1/findings?**');

  await page.setViewportSize(VIEWPORTS['mobile-375']);
  await page.goto('/overview');
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await shot(page, 'mobile-navigation-drawer-375', false);
});

test('automated accessibility scan (axe, WCAG 2.1 A/AA)', async ({ page }) => {
  await page.setViewportSize(VIEWPORTS['1920x1080']);
  const report: Record<string, { violations: { id: string; impact: string | null; nodes: number; help: string; targets: string[] }[] }> = {};
  await page.goto('/login');
  await settle(page);
  const scan = async (name: string) => {
    await stillFrame(page);
    const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
    await resumeMotion(page);
    report[name] = { violations: result.violations.map((v) => ({ id: v.id, impact: v.impact ?? null, nodes: v.nodes.length, help: v.help,
      targets: v.nodes.slice(0, 4).map((n) => `${n.target.join(' ')} :: ${(n.failureSummary ?? '').split('\n').slice(1, 2).join('')}`) })) };
  };
  await scan('login');
  await signIn(page, OWNER.email);
  for (const name of PAGES) {
    await page.goto(`/${name}`);
    await settle(page);
    await scan(name);
  }
  writeFileSync(resolve(OUT, '../accessibility-axe.json'), JSON.stringify(report, null, 2));
  const serious = Object.entries(report).flatMap(([name, r]) =>
    r.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious').map((v) => `${name}: ${v.id} (${v.nodes})`));
  expect(serious, serious.join('\n')).toEqual([]);
});

test('light theme: switch, persist and pass the accessibility scan', async ({ page }) => {
  await page.setViewportSize(VIEWPORTS['1920x1080']);
  await page.goto('/login?lang=en');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');            // dark is the default
  await page.getByTestId('theme-selector').click();
  await page.getByTestId('theme-light').click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');           // remembered in this browser
  await expect(page.getByTestId('theme-selector')).toHaveAttribute('aria-label', 'Theme: Light');
  await shot(page, 'light-login-1920x1080', false);

  const report: Record<string, { id: string; nodes: number; targets: string[] }[]> = {};
  const scan = async (name: string) => {
    await stillFrame(page);
    const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
    await resumeMotion(page);
    report[name] = result.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious')
      .map((v) => ({ id: v.id, nodes: v.nodes.length, targets: v.nodes.slice(0, 4).map((n) => n.target.join(' ')) }));
  };
  await scan('login');
  await signIn(page, OWNER.email);
  for (const name of PAGES) {
    await page.goto(`/${name}`);
    await settle(page);
    await scan(name);
    if (name === 'overview' || name === 'findings') await shot(page, `light-${name}-1920x1080`);
  }
  const serious = Object.entries(report).flatMap(([name, items]) => items.map((v) => `${name}: ${v.id} (${v.nodes}) ${v.targets.join(' | ')}`));
  expect(serious, serious.join('\n')).toEqual([]);

  // Back to dark for the following tests and screenshots.
  await page.getByTestId('theme-selector').click();
  await page.getByTestId('theme-dark').click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
});
