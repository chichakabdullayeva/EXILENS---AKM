import { describe, expect, it } from 'vitest';
import { change } from '../components/ExecutiveSummary';
import { duration } from '../lib/duration';

const t = (key: string, vars?: Record<string, string | number>) =>
  key.replace(/\{(\w+)\}/g, (_, name: string) => String(vars?.[name] ?? ''));

describe('executive summary helpers', () => {
  it('shows the change against the previous period with a sign and a percentage', () => {
    expect(change(14, 9)).toBe('+5 (+56%)');
    expect(change(2, 4)).toBe('−2 (−50%)');
    expect(change(3, 0)).toBe('+3');
    expect(change(5, 5)).toBe('±0');
  });

  it('formats response times in the largest sensible unit', () => {
    expect(duration(null, 'hours', t)).toBe('—');
    expect(duration(42, 'minutes', t)).toBe('42 min');
    expect(duration(5.5, 'hours', t)).toBe('6 h');
    expect(duration(72, 'hours', t)).toBe('3 days');
  });
});
