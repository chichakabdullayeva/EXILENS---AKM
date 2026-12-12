import { FileText, Loader2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { ExecutiveFigures, ExecutiveSummary as Summary, Tone } from '../api/types';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { duration } from '../lib/duration';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { useToast } from './Toast';
import { ChartCard, ErrorState, KeyValue, LoadingState, MetricCard, MetricStrip, Notice, SeverityBadge, StatusBadge } from './ui';

const PERIODS = [7, 30, 90] as const;
const LEVEL_TONES: Record<Summary['posture']['level'], Tone> = { Critical: 'danger', Elevated: 'danger', Guarded: 'warning', Low: 'success' };
const TREND_TONES: Record<Summary['posture']['trend'], Tone> = { Worsening: 'danger', Stable: 'neutral', Improving: 'success' };
const FIGURES: { key: keyof ExecutiveFigures; label: string; emphasis?: boolean }[] = [
  { key: 'findings', label: 'New findings' },
  { key: 'high', label: 'High risk', emphasis: true },
  { key: 'confirmed', label: 'Confirmed exposures', emphasis: true },
  { key: 'secrets', label: 'Exposed credentials and secrets', emphasis: true },
  { key: 'escalations', label: 'Escalations' },
  { key: 'dismissed', label: 'Rejected or false positive' },
];

/** Change against the previous period, as a signed figure (and percentage when there was something before). */
export function change(now: number, before: number): string {
  if (now === before) return '±0';
  const diff = now - before;
  const sign = diff > 0 ? '+' : '−';
  return before ? `${sign}${Math.abs(diff)} (${sign}${Math.round((Math.abs(diff) / before) * 100)}%)` : `${sign}${Math.abs(diff)}`;
}

/** Management view of the workspace: posture, this period against the previous one, open incidents and next steps. */
export function ExecutiveSummary() {
  const { t, formatShort, formatNumber } = useI18n();
  const { notify } = useToast();
  const { filters } = useFilters();
  const { version } = useWorkspace();
  const [days, setDays] = useState<(typeof PERIODS)[number]>(30);
  const [busy, setBusy] = useState(false);
  const report = useApi(() => api.executiveSummary(days, filters.include_demo), [days, filters.include_demo, version]);
  const data = report.data;

  const download = async () => {
    setBusy(true);
    try {
      await api.exportExecutivePdf(days, filters.include_demo);
      notify('success', t('Executive summary downloaded.'));
    } catch (error) {
      notify('error', t((error as Error).message));
    } finally {
      setBusy(false);
    }
  };

  const actions = (
    <div className="flex flex-wrap items-center gap-2">
      <div role="group" aria-label={t('Period')} className="flex overflow-hidden rounded border border-ink-700">
        {PERIODS.map((value) => (
          <button key={value} type="button" aria-pressed={days === value} onClick={() => setDays(value)}
            className={`px-3 py-1.5 text-xs ${days === value ? 'bg-ink-700 text-white' : 'text-zinc-400 hover:text-zinc-200'}`}>
            {t('{n} days', { n: value })}
          </button>
        ))}
      </div>
      <button type="button" className="ex-btn-secondary" onClick={download} disabled={busy || !data} data-testid="export-executive">
        {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FileText className="h-4 w-4" aria-hidden="true" />}
        {t('Executive PDF')}
      </button>
    </div>
  );

  return (
    <ChartCard testId="executive-summary" title={t('Executive summary')} actions={actions}
      subtitle={t('For management: the last {n} days compared with the {n} days before. Rejected findings and false positives are not counted as risk.', { n: days })}>
      {report.error && <ErrorState message={report.error.message} onRetry={report.reload} />}
      {!data && !report.error && <LoadingState />}
      {data && (
        <div className="space-y-5">
          {(data.demo.findings > 0 || data.coverage.verified_domains === 0) && (
            <div data-testid="executive-demo-notice">
              <Notice tone="warning" title={data.demo.only ? t('Synthetic demo data only') : undefined}>
                {data.demo.only
                  ? t('Every finding in this summary is synthetic training data, not a real exposure of your organisation.')
                  : data.demo.findings > 0 && t('Includes {count} synthetic demo findings. Turn off synthetic demo data in the report filters to see real results only.', { count: data.demo.findings })}
                {data.coverage.verified_domains === 0 && (
                  <> {t('No domain is verified yet, so automatic monitoring is not running.')}{' '}
                    <Link to="/assets" className="font-medium text-accent-400 underline underline-offset-2 hover:text-accent-300">{t('Verify a domain')}</Link></>
                )}
              </Notice>
            </div>
          )}
          <div className="flex flex-wrap items-start gap-3">
            <StatusBadge label={t(data.posture.level)} tone={LEVEL_TONES[data.posture.level]} dot />
            <StatusBadge label={t(data.posture.trend)} tone={TREND_TONES[data.posture.trend]} />
            <p className="min-w-0 flex-1 text-sm text-zinc-300">{t(data.posture.reason)} {t(data.posture.trend_reason)}</p>
          </div>

          <MetricStrip columns={6}>
            {FIGURES.map(({ key, label, emphasis }) => (
              <MetricCard key={key} label={t(label)} value={formatNumber(data.current[key])} emphasis={emphasis && data.current[key] > 0}
                detail={t('Previous period: {count} ({change})', { count: formatNumber(data.previous[key]), change: change(data.current[key], data.previous[key]) })}
                trend={key === 'findings' ? { values: data.daily.map((d) => d.findings), label: t('New findings per day') } : undefined} />
            ))}
          </MetricStrip>

          <div className="grid gap-5 lg:grid-cols-2">
            <section>
              <h3 className="mb-2 text-sm font-medium text-zinc-200">{t('What this means')}</h3>
              <ul className="list-disc space-y-1.5 pl-5 text-sm text-zinc-300">
                {data.messages.map((m) => <li key={m.text}>{t(m.text, m.values)}</li>)}
              </ul>
            </section>
            <section>
              <h3 className="mb-2 text-sm font-medium text-zinc-200">{t('Recommended actions')}</h3>
              {data.actions.length ? (
                <ol className="list-decimal space-y-1.5 pl-5 text-sm text-zinc-300">
                  {data.actions.slice(0, 6).map((a) => (
                    <li key={a.kind}>{t(a.step)} <span className="text-zinc-500">{t('({count} findings)', { count: a.findings })}</span></li>
                  ))}
                </ol>
              ) : <p className="text-sm text-zinc-400">{t('Nothing to act on in this period.')}</p>}
            </section>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <section>
              <h3 className="mb-2 text-sm font-medium text-zinc-200">
                {t('Open incidents seen in several places')} <span className="ex-mono text-zinc-500">{formatNumber(data.open_incidents)}</span>
              </h3>
              {data.incidents.length ? (
                <ul className="divide-y divide-ink-700 rounded border border-ink-700">
                  {data.incidents.map((c) => (
                    <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm">
                      <Link to="/clusters" className="ex-mono text-accent-400 underline underline-offset-2 hover:text-accent-300">{c.display_id}</Link>
                      <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200" title={c.indicator}>{c.indicator}</span>
                      <StatusBadge label={t('{level} confidence', { level: t(c.confidence) })} tone={c.confidence === 'High' ? 'danger' : 'neutral'} />
                      <span className="text-xs text-zinc-400">{t('{count} sources', { count: c.sources.length })}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-zinc-400">{t('No open incidents.')}</p>}
            </section>
            <section>
              <h3 className="mb-2 text-sm font-medium text-zinc-200">{t('Highest-priority findings of the period')}</h3>
              {data.top_findings.length ? (
                <ul className="divide-y divide-ink-700 rounded border border-ink-700">
                  {data.top_findings.map((f) => (
                    <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm">
                      <SeverityBadge risk={f.risk} />
                      <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200" title={f.indicator}>{f.indicator}</span>
                      <span className="text-xs text-zinc-400">{t(f.exposure)}</span>
                      <span className="ex-mono text-xs text-zinc-500">{formatShort(f.detected_at)}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-zinc-400">{t('No findings in this period.')}</p>}
            </section>
          </div>

          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {([['Time to detect', 'detection', 'median_minutes', 'minutes'], ['Time to triage', 'triage', 'median_hours', 'hours'],
              ['Time to resolve', 'resolution', 'median_hours', 'hours']] as const).map(([label, part, field, unit]) => {
              const now = (data.response.current[part] as Record<string, number | null>)[field];
              const before = (data.response.previous[part] as Record<string, number | null>)[field];
              return (
                <KeyValue key={label} label={t(label)}>
                  <span className="ex-mono text-white">{duration(now, unit, t)}</span>
                  <span className="ml-2 text-xs text-zinc-500">{t('Previous period: {value}', { value: duration(before, unit, t) })}</span>
                </KeyValue>
              );
            })}
          </dl>
          <p className="text-xs text-zinc-500">
            {t('Coverage: {domains} verified domains, {assets} assets, findings from {sources} source types.',
              { domains: data.coverage.verified_domains, assets: data.coverage.assets, sources: data.coverage.sources })}
          </p>
        </div>
      )}
    </ChartCard>
  );
}
