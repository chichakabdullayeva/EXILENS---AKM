import { describe, expect, it } from 'vitest';
import { documentFingerprints, tokens, winnow } from '../lib/fingerprint';

// The same text and values are asserted in backend/tests/test_doc_fingerprint.py: browser and server must agree.
const SAMPLE = 'Ödəniş cədvəli: Q3 PAYROLL — İşçi maaşları, bonuslar və vergi tutulmaları; CONFIDENTIAL internal-only report 2026.';

describe('document fingerprints', () => {
  it('match the server implementation', async () => {
    const prints = await documentFingerprints(SAMPLE);
    expect(prints).toHaveLength(4);
    expect(prints.slice(0, 2)).toEqual([
      '096c9d4e1cc6cd3a0ff0254a23e90eb2b5df791e8d422027e4b6c6e3b4676af5',
      '2aad94e0093569622a627c15de78350c23389fcddd6399012f3278410615ff26',
    ]);
  });

  it('ignore case, punctuation and spacing', async () => {
    expect(tokens('Hello,   WORLD!\nfoo-bar')).toEqual(['hello', 'world', 'foo', 'bar']);
    const a = await documentFingerprints('one two three four five six seven eight nine ten eleven');
    const b = await documentFingerprints('ONE two,  three\nfour five six seven eight nine ten eleven.');
    expect(a).toEqual(b);
  });

  it('keep the smallest hash of every window', () => {
    expect(winnow(['d', 'c', 'b', 'a', 'e', 'f'], 4).sort()).toEqual(['a']);
    expect(winnow(['b', 'a'], 4).sort()).toEqual(['a', 'b']);
  });
});
