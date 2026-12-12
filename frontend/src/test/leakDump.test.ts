import { describe, expect, it } from 'vitest';
import { batches, MAX_BATCH_LINES, MAX_LINE, relevantParts, scanText, uploadId } from '../lib/leakDump';

async function* chunks(...parts: string[]) {
  for (const part of parts) yield part;
}

describe('leak dump reading', () => {
  it('keeps only lines that mention a verified domain, across chunk boundaries', async () => {
    const scan = await scanText(chunks('id,email\nops@north', 'wind.example:pass1\r\nother@else.example:x\n\nFIN@NORTHWIND.EXAMPLE;y'),
      ['Northwind.example ']);
    expect(scan.lines).toEqual(['ops@northwind.example:pass1', 'FIN@NORTHWIND.EXAMPLE;y']);
    expect(scan.totalLines).toBe(5);
    expect(scan.truncated).toBe(false);
  });

  it('sends windows around mentions instead of a very long line', () => {
    const line = `${'x'.repeat(5000)}a@northwind.example${'y'.repeat(5000)}b@northwind.example${'z'.repeat(3000)}`;
    const parts = relevantParts(line, ['northwind.example']);
    expect(parts).toHaveLength(2);
    parts.forEach((part) => {
      expect(part.length).toBeLessThanOrEqual(MAX_LINE);
      expect(part).toContain('@northwind.example');
    });
    expect(relevantParts('nothing here', ['northwind.example'])).toEqual([]);
  });

  it('splits into batches the API accepts and identifies a dump by its content', async () => {
    const lines = Array.from({ length: MAX_BATCH_LINES + 10 }, (_, i) => `user${i}@northwind.example:p${i}`);
    const parts = batches(lines);
    expect(parts.map((part) => part.length)).toEqual([MAX_BATCH_LINES, 10]);
    expect(parts.flat()).toEqual(lines);
    const big = Array.from({ length: 1200 }, () => 'a'.repeat(1900));
    expect(batches(big).every((part) => part.length * 1903 <= 1_500_000)).toBe(true);
    expect(await uploadId(lines)).toMatch(/^[0-9a-f]{64}$/);
    expect(await uploadId(lines)).toBe(await uploadId([...lines]));
    expect(await uploadId(lines)).not.toBe(await uploadId(lines.slice(1)));
  });
});
