/**
 * Hashing that happens only in the browser. Secrets are never sent to the server: the server receives a
 * SHA-256 fingerprint (secret registry) or a five-character SHA-1 prefix (Pwned Passwords k-anonymity).
 */

/** Values the detector can match after `password=` / `api_key=` style assignments (app/signals.py ASSIGN). */
export const MATCHABLE_SECRET = /^[A-Za-z0-9_./+=-]{8,256}$/;

async function digest(algorithm: 'SHA-1' | 'SHA-256', text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const buffer = await globalThis.crypto.subtle.digest(algorithm, bytes);
  return Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, '0')).join('');
}

export function sha256Hex(text: string): Promise<string> {
  return digest('SHA-256', text);
}

export async function sha1Upper(text: string): Promise<string> {
  return (await digest('SHA-1', text)).toUpperCase();
}

export interface SecretLine {
  line: number;
  matchable: boolean;
  digest: string;
  preview: string;
}

/** Hash each non-empty line exactly as typed (surrounding whitespace removed), as the detector does. */
export async function hashSecretLines(text: string): Promise<SecretLine[]> {
  const out: SecretLine[] = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const value = lines[i].trim();
    if (!value) continue;
    out.push({
      line: i + 1,
      matchable: MATCHABLE_SECRET.test(value),
      digest: await sha256Hex(value),
      preview: value.length <= 6 ? '•'.repeat(value.length) : `${value.slice(0, 2)}${'•'.repeat(6)}${value.slice(-2)}`,
    });
  }
  return out;
}

/** Count of the SHA-1 suffix in a Pwned Passwords range body (0 when absent). */
export function countInRange(body: string, sha1: string): number {
  const suffix = sha1.slice(5).toUpperCase();
  for (const line of body.split(/\r?\n/)) {
    const [candidate, count] = line.trim().split(':');
    if (candidate === suffix) return Number.parseInt(count, 10) || 0;
  }
  return 0;
}
