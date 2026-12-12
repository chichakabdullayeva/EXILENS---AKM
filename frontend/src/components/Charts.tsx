import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import type { NamedCount, Risk, TimelinePoint } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';
import { useTheme } from '../state/ThemeProvider';

/** Flat series colours, stepped separately for each theme. The risk scale (red, amber, blue) passes the dataviz
 *  validator in both themes (red/amber is in the 6-8 CVD band, so every chart also names the risk in a legend with
 *  counts). The other tones are single solid colours for one-measure bars. */
const SERIES = {
  dark: {
    red: ['#e8505b'], amber: ['#c4880f'], blue: ['#3d8bd4'], violet: ['#3d8bd4'], cyan: ['#3d8bd4'], pink: ['#e8505b'],
    neutral: ['#8b95a3'],
  },
  light: {
    red: ['#e11d48'], amber: ['#c27803'], blue: ['#2563eb'], violet: ['#2563eb'], cyan: ['#2563eb'], pink: ['#e11d48'],
    neutral: ['#64748b'],
  },
} as const;
export type SeriesTone = keyof typeof SERIES.dark;

/** Axis, grid, tooltip and series colours for the current theme (SVG attributes need concrete colours). */
function useChartColors() {
  const light = useTheme().theme === 'light';
  const series = SERIES[light ? 'light' : 'dark'];
  return {
    series,
    risk: { HIGH: series.red[0], MEDIUM: series.amber[0], LOW: series.blue[0] } as Record<Risk, string>,
    axis: { fill: light ? '#52525b' : '#a1a1aa', fontSize: 11 },
    grid: light ? 'rgba(15,23,42,0.07)' : 'rgba(255,255,255,0.05)',
    empty: light ? 'rgba(15,23,42,0.08)' : 'rgba(255,255,255,0.07)',
    surface: light ? '#ffffff' : '#0f1217',
    tooltip: {
      contentStyle: {
        background: light ? '#ffffff' : '#151a22',
        border: `1px solid ${light ? '#e1e5eb' : '#2f3744'}`, borderRadius: 6,
        color: light ? '#18181b' : '#e6e8eb', fontSize: 12, boxShadow: '0 4px 12px rgba(0,0,0,0.18)',
      },
      labelStyle: { color: light ? '#3f3f46' : '#d4d4d8' },
      cursor: { stroke: light ? 'rgba(15,23,42,0.15)' : 'rgba(255,255,255,0.15)', fill: light ? 'rgba(15,23,42,0.03)' : 'rgba(255,255,255,0.03)' },
    },
  };
}
const RISKS: Risk[] = ['HIGH', 'MEDIUM', 'LOW'];
const RISK_NAMES: Record<Risk, string> = { HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' };

export function RiskLegend() {
  const { t } = useI18n();
  const c = useChartColors();
  return (
    <div className="flex flex-wrap gap-4 text-xs text-zinc-300" aria-hidden="true">
      {RISKS.map((risk) => (
        <span key={risk} className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-sm" style={{ background: c.risk[risk] }} />
          {t(RISK_NAMES[risk])}
        </span>
      ))}
    </div>
  );
}

/** Findings per day (or week) by risk as smooth stacked areas with a fading fill. */
export function FindingsTimeline({ points, height = 260 }: { points: TimelinePoint[]; height?: number }) {
  const { t, locale } = useI18n();
  const format = new Intl.DateTimeFormat(locale === 'en' ? 'en-GB' : locale === 'az' ? 'az-Latn-AZ' : 'ru-RU',
    { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const data = points.map((point) => ({
    ...point,
    label: format.format(new Date(`${point.date}T00:00:00Z`)),
  }));
  const total = points.reduce((sum, p) => sum + p.HIGH + p.MEDIUM + p.LOW, 0);
  const c = useChartColors();
  return (
    <div>
      <RiskLegend />
      <div className="mt-4" style={{ height }} role="img"
        aria-label={t('Findings over time: {count} findings in the selected period', { count: total })}>
        <ResponsiveContainer width="100%" height="100%" aria-hidden="true">
          <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -18 }} barCategoryGap="22%">
            <CartesianGrid stroke={c.grid} vertical={false} />
            <XAxis dataKey="label" tick={c.axis} tickLine={false} axisLine={{ stroke: c.grid }} interval="preserveStartEnd" minTickGap={18} />
            <YAxis tick={c.axis} tickLine={false} axisLine={false} allowDecimals={false} />
            <Tooltip {...c.tooltip} cursor={{ fill: c.empty }} />
            {RISKS.map((risk) => (
              <Bar key={risk} dataKey={risk} name={t(RISK_NAMES[risk])} stackId="risk" fill={c.risk[risk]} maxBarSize={22}
                stroke={c.surface} strokeWidth={1} isAnimationActive={false} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

/** Large severity donut with the total in the centre and a counted legend. */
/** Risk split as one segmented bar and a three-row table (count and share), instead of a ring chart. */
export function SeverityBreakdown({ data }: { data: { risk: Risk; count: number; share: number }[] }) {
  const { t } = useI18n();
  const total = data.reduce((sum, item) => sum + item.count, 0);
  const c = useChartColors();
  return (
    <div className="flex h-full flex-col">
      <p className="font-mono text-[26px] font-medium leading-none tabular-nums text-white">{total}
        <span className="ml-2 font-sans text-xs font-normal text-zinc-400">{t('Findings')}</span></p>
      <div className="mt-4 flex h-2 gap-[2px] overflow-hidden rounded-sm" role="img"
        aria-label={`${t('Severity distribution')}: ${data.map((d) => `${t(RISK_NAMES[d.risk])} ${d.count}`).join(', ')}`}>
        {total ? data.filter((item) => item.count > 0).map((item) => (
          <span key={item.risk} className="h-full" style={{ width: `${item.share * 100}%`, background: c.risk[item.risk] }} />
        )) : <span className="h-full w-full" style={{ background: c.empty }} />}
      </div>
      <table className="mt-4 w-full text-[13px]">
        <caption className="sr-only">{t('Severity distribution')}</caption>
        <tbody>
          {data.map((item) => (
            <tr key={item.risk} className="border-t border-ink-700 first:border-t-0">
              <th scope="row" className="py-2 text-left font-normal text-zinc-200">
                <span className="mr-2 inline-block h-2 w-2 rounded-[1px] align-middle" style={{ background: c.risk[item.risk] }} aria-hidden="true" />
                {t(RISK_NAMES[item.risk])}
              </th>
              <td className="w-16 py-2 text-right font-mono tabular-nums text-white">{item.count}</td>
              <td className="w-14 py-2 text-right font-mono tabular-nums text-zinc-400">{Math.round(item.share * 100)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Horizontal bars for a named distribution (sources, categories, exposure states). */
export function DistributionBars({ data, translate = false, tone = 'neutral' }: {
  data: NamedCount[]; translate?: boolean; tone?: SeriesTone;
}) {
  const { t } = useI18n();
  const [color] = useChartColors().series[tone];
  const max = Math.max(1, ...data.map((item) => item.count));
  return (
    <ul className="space-y-3">
      {data.map((item) => (
        <li key={item.name}>
          <div className="mb-1 flex justify-between gap-3 text-sm">
            <span className="truncate text-zinc-200" title={translate ? t(item.name) : item.name}>{translate ? t(item.name) : item.name}</span>
            <span className="tabular-nums text-zinc-400">{item.count}</span>
          </div>
          <div className="h-1.5 rounded-sm bg-ink-700" aria-hidden="true">
            <div className="h-full rounded-sm" style={{ width: `${(item.count / max) * 100}%`, background: color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Succeeded and failed source checks per day (admin console). */
export function ChecksChart({ points, height = 260 }: { points: { date: string; ok: number; failed: number }[]; height?: number }) {
  const { t, locale } = useI18n();
  const format = new Intl.DateTimeFormat(locale === 'en' ? 'en-GB' : locale === 'az' ? 'az-Latn-AZ' : 'ru-RU',
    { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const data = points.map((point) => ({ ...point, label: format.format(new Date(`${point.date}T00:00:00Z`)) }));
  const total = points.reduce((sum, p) => sum + p.ok + p.failed, 0);
  const c = useChartColors();
  return (
    <div style={{ height }} role="img" aria-label={t('Source checks: {count} in the last 14 days', { count: total })}>
      <ResponsiveContainer width="100%" height="100%" aria-hidden="true">
        <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -18 }} barCategoryGap="22%">
          <CartesianGrid stroke={c.grid} vertical={false} />
          <XAxis dataKey="label" tick={c.axis} tickLine={false} axisLine={false} interval="preserveStartEnd" minTickGap={18} />
          <YAxis tick={c.axis} tickLine={false} axisLine={false} allowDecimals={false} />
          <Tooltip {...c.tooltip} />
          <Bar dataKey="ok" name={t('Succeeded')} stackId="checks" fill={c.series.blue[0]} maxBarSize={14} isAnimationActive={false} />
          <Bar dataKey="failed" name={t('Failed')} stackId="checks" fill={c.series.red[0]} radius={[2, 2, 0, 0]} maxBarSize={14} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
