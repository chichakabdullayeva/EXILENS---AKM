/** A median response time in words: minutes under two hours, hours under two days, then days ('—' without data). */
export function duration(value: number | null, unit: 'minutes' | 'hours', t: (key: string, vars?: Record<string, string | number>) => string) {
  if (value === null) return '—';
  const minutes = unit === 'hours' ? value * 60 : value;
  if (minutes < 120) return t('{n} min', { n: Math.round(minutes) });
  if (minutes < 48 * 60) return t('{n} h', { n: Math.round(minutes / 60) });
  return t('{n} days', { n: Math.round(minutes / 1440) });
}
