import { describe, expect, it } from 'vitest';
import { MATCHABLE_SECRET, countInRange, hashSecretLines, sha1Upper, sha256Hex } from '../lib/crypto';

describe('browser-side hashing', () => {
  it('computes standard SHA-256 and SHA-1 digests', async () => {
    expect(await sha256Hex('abc')).toBe('ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
    expect(await sha1Upper('password')).toBe('5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8');
  });

  it('hashes each secret line exactly once, trimmed, and never keeps the plain value', async () => {
    const lines = await hashSecretLines('  sk_live_EXAMPLE_ONLY_0123456789  \n\nshort\n');
    expect(lines).toHaveLength(2);
    expect(lines[0].digest).toBe(await sha256Hex('sk_live_EXAMPLE_ONLY_0123456789'));
    expect(lines[0].matchable).toBe(true);
    expect(lines[1].matchable).toBe(false); // shorter than 8 characters
    expect(JSON.stringify(lines)).not.toContain('EXAMPLE_ONLY');
  });

  it('matches the detector character set', () => {
    expect(MATCHABLE_SECRET.test('AKIAEXAMPLE1234/+=_-.')).toBe(true);
    expect(MATCHABLE_SECRET.test('has space inside')).toBe(false);
    expect(MATCHABLE_SECRET.test('x'.repeat(257))).toBe(false);
  });

  it('finds a suffix in a Pwned Passwords range body', () => {
    const sha1 = '5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8';
    const body = '0018A45C4D1DEF81644B54AB7F969B88D65:1\r\n1E4C9B93F3F0682250B6CF8331B7EE68FD8:9659365\r\n';
    expect(countInRange(body, sha1)).toBe(9659365);
    expect(countInRange('0018A45C4D1DEF81644B54AB7F969B88D65:1', sha1)).toBe(0);
  });
});
