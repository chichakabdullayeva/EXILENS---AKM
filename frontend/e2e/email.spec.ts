import { expect, test } from '@playwright/test';
import { ensureWorkspace, signIn } from './helpers';

// The E2E server has no email provider, so no message leaves the machine. Sending, tokens and the verification gate
// are covered by backend/tests/test_email_flows.py with a substituted Resend endpoint.
test('email link pages and the forgot-password entry point', async ({ page }) => {
  await page.goto('/login?lang=en');
  await expect(page.getByTestId('login-submit')).toBeVisible();
  await expect(page.getByTestId('login-forgot')).toHaveCount(0);           // hidden while email is not configured

  await page.goto('/verify-email?token=not-a-real-token-1234567890');
  await expect(page.getByTestId('verify-email')).toContainText('The link did not work');
  await expect(page.getByTestId('verify-email')).toContainText('This link is invalid or has expired. Request a new one.');

  await page.goto('/reset-password?token=not-a-real-token-1234567890');
  await page.getByTestId('reset-password-new').fill('a-brand-new-passphrase-2026');
  await page.getByTestId('reset-password-confirm').fill('a-brand-new-passphrase-2026');
  await page.getByTestId('reset-submit').click();
  await expect(page.getByRole('alert')).toHaveText('This link is invalid or has expired. Request a new one.');

  await page.goto('/forgot-password');
  await page.getByTestId('forgot-email').fill('owner@northwind.example');
  await page.getByTestId('forgot-submit').click();
  await expect(page.getByTestId('forgot-password')).toContainText('Password reset by email is not available on this server.');
});

test('platform administrators see the email settings', async ({ page, request }) => {
  await ensureWorkspace(request, 'EXILENS Platform', 'admin@platform.example', false);
  await signIn(page, 'admin@platform.example');
  await page.getByTestId('nav-admin').click();
  await page.getByTestId('admin-nav-access').click();
  const card = page.getByTestId('email-settings');
  await expect(card).toContainText('Not configured');
  await card.getByTestId('email-from').fill('not an address');
  await card.getByTestId('email-save').click();
  await expect(page.getByText('Enter a sender such as EXILENS <no-reply@exilens.site>.').first()).toBeVisible();
});

test('Google sign-in entry points without a configured client', async ({ page, request }) => {
  await page.goto('/login?lang=en');
  await expect(page.getByTestId('login-submit')).toBeVisible();
  await expect(page.getByTestId('google-sign-in')).toHaveCount(0);            // hidden until configured
  await page.goto('/login?error=google');
  await expect(page.getByTestId('login-error')).toHaveText('Google sign-in did not complete. Try again.');
  await page.goto('/register/google#token=not-a-real-signup-token-1234567');
  await expect(page.getByTestId('google-signup')).toContainText('This Google sign-up expired. Start again.');
  expect(page.url()).not.toContain('token=');                                // the token left the address bar

  await ensureWorkspace(request, 'EXILENS Platform', 'admin@platform.example', false);
  await signIn(page, 'admin@platform.example');
  await page.getByTestId('nav-admin').click();
  await page.getByTestId('admin-nav-access').click();
  const card = page.getByTestId('google-settings');
  await expect(card).toContainText('Not configured');
  await card.getByTestId('google-client-id').fill('not-a-client-id');
  await card.getByTestId('google-save').click();
  await expect(page.getByText('Paste the client ID exactly as Google shows it.').first()).toBeVisible();
});

test('email address change card and confirmation page', async ({ page, request }) => {
  await ensureWorkspace(request, 'Address Change Ltd', 'owner@addresschange.example', false);
  await signIn(page, 'owner@addresschange.example');
  await page.getByTestId('nav-settings').click();
  await page.getByRole('tab', { name: 'Security' }).click();
  const card = page.getByTestId('change-email');
  await expect(card).toContainText('owner@addresschange.example');
  await expect(card).toContainText('Email is not configured on this server.');   // no provider in this test run
  await page.goto('/confirm-email-change?token=not-a-real-change-token-1234567');
  await expect(page.getByTestId('confirm-email-change')).toContainText('This link is invalid or has expired. Request a new one.');
});
