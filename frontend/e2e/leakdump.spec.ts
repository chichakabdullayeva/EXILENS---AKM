import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { ensureWorkspace, signIn } from './helpers';

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../evidence/screenshots');
mkdirSync(OUT, { recursive: true });
const OWNER = { company: 'Dump Check Ltd', email: 'owner@dumpcheck.example' };

const DUMP = [
  'id,email,password',
  'ops@dumpcheck.example:Summer2024!x',
  'someone@unrelated.example:secret-of-another-company',
  `${'x'.repeat(6000)} finance@dumpcheck.example ${'y'.repeat(6000)}`,
  'random noise',
].join('\n');

/**
 * DNS verification cannot happen in a disposable test run, so the Sources response is given one verified domain and
 * the leak dump answer is recorded. The server side (scanning, masking, isolation) is covered by
 * backend/tests/test_leak_dumps.py; this test proves what the browser reads and what it sends.
 */
test('a leak dump is read in the browser and only matching lines are sent', async ({ page, request }) => {
  await ensureWorkspace(request, OWNER.company, OWNER.email, false);
  await signIn(page, OWNER.email);
  await page.route('**/api/v1/sources', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, verified_domains: [{ id: 1, value: 'dumpcheck.example' }] } });
  });
  const sent: { upload_id: string; label: string; visibility: string; lines: string[] }[] = [];
  await page.route('**/api/v1/sources/leak-dump', async (route) => {
    const body = route.request().postDataJSON();
    sent.push(body);
    await route.fulfill({ json: {
      received: body.lines.length, matched: body.lines.length, ignored: 0, new_findings: 3,
      domains: [{ domain: 'dumpcheck.example', lines: body.lines.length, new_findings: 3 }],
      kinds: { credential_pair: 1, email: 2, domain: 1 },
    } });
  });

  await page.getByTestId('nav-sources').click();
  const card = page.getByTestId('leak-dump');
  await expect(card).toContainText('Check a leak dump');
  await card.getByTestId('leak-dump-file').setInputFiles({
    name: 'forum-dump.txt.gz', mimeType: 'application/gzip', buffer: gzipSync(Buffer.from(DUMP)) });
  await expect(card.getByLabel('Name of this dump')).toHaveValue('forum-dump');
  await card.getByLabel('Name of this dump').fill('Forum dump, 27 November');
  await card.getByTestId('leak-dump-run').click();

  const result = page.getByTestId('leak-dump-result');
  await expect(result).toContainText('Lines that mention your domains');
  await expect(result).toContainText('Email and password pairs: 1');
  await expect(result).toContainText('Passwords are never stored');
  expect(sent).toHaveLength(1);
  const [batch] = sent;
  expect(batch.label).toBe('Forum dump, 27 November');
  expect(batch.visibility).toBe('public');
  expect(batch.upload_id).toMatch(/^[0-9a-f]{64}$/);
  expect(batch.lines[0]).toBe('ops@dumpcheck.example:Summer2024!x');
  expect(batch.lines).toHaveLength(2);
  expect(batch.lines[1].length).toBeLessThanOrEqual(2000);   // a window around the mention, not the whole line
  expect(batch.lines[1]).toContain('finance@dumpcheck.example');
  expect(JSON.stringify(sent)).not.toContain('unrelated.example');
  expect(JSON.stringify(sent)).not.toContain('random noise');
  await page.screenshot({ path: `${OUT}/leak-dump-1920x1080.png` });

  // A file without any mention sends nothing and says so.
  await card.getByTestId('leak-dump-file').setInputFiles({
    name: 'other.csv', mimeType: 'text/csv', buffer: Buffer.from('a@unrelated.example:x\nb@unrelated.example:y\n') });
  await card.getByTestId('leak-dump-run').click();
  await expect(card).toContainText('None of the 2 lines mention your verified domains. Nothing was sent.');
  expect(sent).toHaveLength(1);
});
