/**
 * Document similarity fingerprints, computed only in the browser (app/doc_fingerprint.py does the same on the
 * server for leaked text). The document is normalised (NFKC, lower case, punctuation and spacing ignored), cut into
 * five-word shingles, each shingle hashed with SHA-256, and winnowing keeps the smallest hash of every window of four
 * shingles. Only those SHA-256 values are sent; the server stores them keyed with HMAC and never sees the text.
 */
import { sha256Hex } from './crypto';

export const SHINGLE = 5;
export const WINDOW = 4;
export const MIN_FINGERPRINTS = 8;
export const MAX_FINGERPRINTS = 5000;

export function tokens(text: string): string[] {
  return text.normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
}

export function winnow(hashes: string[], window = WINDOW): string[] {
  if (hashes.length <= window) return [...new Set(hashes)];
  const selected = new Set<string>();
  for (let start = 0; start + window <= hashes.length; start += 1) {
    const block = hashes.slice(start, start + window);
    selected.add(block.reduce((a, b) => (b < a ? b : a)));
  }
  return [...selected];
}

export async function documentFingerprints(text: string): Promise<string[]> {
  const words = tokens(text);
  const hashes: string[] = [];
  for (let i = 0; i + SHINGLE <= words.length; i += 1) hashes.push(await sha256Hex(words.slice(i, i + SHINGLE).join(' ')));
  return winnow(hashes).sort();
}
