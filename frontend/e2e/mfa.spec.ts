import { expect, test } from '@playwright/test';
import { createHmac } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ensureWorkspace, PASSWORD, signIn } from './helpers';

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });
const OWNER = { company: 'Second Factor Ltd', email: 'owner@secondfactor.example' };

function base32(secret: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const char of secret.replace(/=+$/, '')) bits += alphabet.indexOf(char).toString(2).padStart(5, '0');
  return Buffer.from(bits.match(/.{8}/g)!.map((byte) => parseInt(byte, 2)));
}

function totp(secret: string, offset = 0): string {
  const step = Math.floor(Date.now() / 30000) + offset;
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const digest = createHmac('sha1', base32(secret)).update(counter).digest();
  const at = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(at) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

test('two-factor sign-in: setup, recovery codes and the code step at sign-in', async ({ page, request }) => {
  await ensureWorkspace(request, OWNER.company, OWNER.email, false);
  await signIn(page, OWNER.email);
  await page.getByTestId('nav-settings').click();
  await page.getByRole('tab', { name: 'Security' }).click();
  const card = page.getByTestId('mfa-settings');
  await expect(card).toContainText('Off');
  await card.getByTestId('mfa-start').click();
  await expect(card.getByTestId('mfa-setup').getByRole('img')).toBeVisible();
  const secret = (await card.getByTestId('mfa-secret').textContent())!.trim();
  await card.getByTestId('mfa-code').fill('000000');
  await card.getByTestId('mfa-confirm').click();
  await expect(card).toContainText('Invalid code.');
  await card.getByTestId('mfa-code').fill(totp(secret));
  await card.getByTestId('mfa-confirm').click();
  const codes = card.getByTestId('mfa-recovery-codes');
  await expect(codes.getByRole('listitem')).toHaveCount(10);
  const recovery = (await codes.getByRole('listitem').first().textContent())!.trim();
  await expect(card).toContainText('Recovery codes left: 10.');
  await page.screenshot({ path: `${OUT}/two-factor-settings-1920x1080.png` });

  // Sign out, then the password alone is not enough.
  await page.getByRole('button', { name: 'Sign out' }).first().click();
  await page.goto('/login?lang=en');
  await page.getByTestId('login-email').fill(OWNER.email);
  await page.getByTestId('login-password').fill(PASSWORD);
  await page.getByTestId('login-submit').click();
  await expect(page.getByTestId('login-mfa')).toBeVisible();
  await page.getByTestId('login-code').fill('123456');
  await page.getByTestId('login-verify').click();
  await expect(page.getByTestId('login-error')).toHaveText('Invalid code.');
  await page.screenshot({ path: `${OUT}/two-factor-sign-in-1920x1080.png` });
  await page.getByTestId('login-code').fill(recovery);
  await page.getByTestId('login-verify').click();
  await expect(page).toHaveURL(/\/overview/);
});

test('terms and privacy are public and translated; registration links to them', async ({ page }) => {
  await page.goto('/terms?lang=en');
  await expect(page.getByTestId('legal-terms')).toContainText('Terms of Service');
  await expect(page.getByTestId('legal-terms')).toContainText('Version 2026-11-27');
  await page.getByRole('link', { name: 'Privacy Policy' }).click();
  await expect(page.getByTestId('legal-privacy')).toContainText('k-anonymity');
  await page.goto('/privacy?lang=az');
  await expect(page.getByTestId('legal-privacy')).toContainText('Məxfilik siyasəti');
  await page.goto('/register?lang=en');
  // The registration form itself links to both documents (the page footer repeats them).
  const form = page.getByRole('main');
  await expect(form.getByRole('link', { name: 'Terms of Service' })).toHaveAttribute('href', '/terms');
  await expect(form.getByRole('link', { name: 'Privacy Policy' })).toHaveAttribute('href', '/privacy');
});

test('an Owner can require two-factor sign-in; members set it up before working', async ({ page, request }) => {
  const owner = { company: 'Policy Works', email: 'owner@policyworks.example' };
  const token = await ensureWorkspace(request, owner.company, owner.email, false);
  expect((await request.post('/api/v1/settings/analysts', {
    data: { email: 'analyst@policyworks.example', password: PASSWORD }, headers: { 'X-CSRF-Token': token } })).status()).toBe(201);
  await signIn(page, owner.email);
  await page.getByTestId('nav-settings').click();
  await page.getByRole('tab', { name: 'Security' }).click();
  const policy = page.getByTestId('mfa-policy');
  await policy.getByRole('switch').click();
  await expect(page.getByText('Turn on two-factor sign-in for your own account first.').first()).toBeVisible();

  const card = page.getByTestId('mfa-settings');
  await card.getByTestId('mfa-start').click();
  const secret = (await card.getByTestId('mfa-secret').textContent())!.trim();
  await card.getByTestId('mfa-code').fill(totp(secret));
  await card.getByTestId('mfa-confirm').click();
  await expect(card.getByTestId('mfa-recovery-codes')).toBeVisible();
  await policy.getByRole('switch').click();
  await expect(policy.getByRole('switch')).toHaveAttribute('aria-checked', 'true');

  const member = await page.context().browser()!.newPage();
  await signInRaw(member, 'analyst@policyworks.example');
  await expect(member.getByTestId('mfa-required')).toBeVisible();
  await expect(member.getByTestId('mfa-required')).toContainText('Your workspace requires two-factor sign-in.');
  await member.close();

  await page.goto('/accept-invite?token=not-a-real-invitation-token-123');
  await expect(page.getByTestId('accept-invite')).toContainText('This invitation is invalid or has expired.');
});

async function signInRaw(page: import('@playwright/test').Page, email: string) {
  await page.goto('/login?lang=en');
  await page.getByTestId('login-email').fill(email);
  await page.getByTestId('login-password').fill(PASSWORD);
  await page.getByTestId('login-submit').click();
}

test('an Owner removes a member; the member can no longer sign in', async ({ page, request }) => {
  const owner = { company: 'Offboarding Ltd', email: 'owner@offboarding.example' };
  const token = await ensureWorkspace(request, owner.company, owner.email, false);
  expect((await request.post('/api/v1/settings/analysts', {
    data: { email: 'leaver@offboarding.example', password: PASSWORD }, headers: { 'X-CSRF-Token': token } })).status()).toBe(201);
  await signIn(page, owner.email);
  await page.getByTestId('nav-settings').click();
  await page.getByRole('tab', { name: 'Security' }).click();
  const table = page.getByTestId('members-security');
  await expect(table).toContainText('leaver@offboarding.example');
  await table.getByRole('button', { name: 'Remove' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove member' }).click();
  await expect(page.getByText('leaver@offboarding.example was removed from the workspace.')).toBeVisible();
  await expect(table).not.toContainText('leaver@offboarding.example');

  const leaver = await page.context().browser()!.newPage();
  await signInRaw(leaver, 'leaver@offboarding.example');
  await expect(leaver.getByTestId('login-error')).toBeVisible();
  await leaver.close();
});
