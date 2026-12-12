import { ArrowRight, Check, FlaskConical } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { FindingRow, Overview, Tone } from '../api/types';
import { DistributionBars, FindingsTimeline, SeverityBreakdown } from '../components/Charts';
import { DataTable } from '../components/DataTable';
import { ReportFiltersBar } from '../components/Filters';
import { OnboardingChecklist } from '../components/OnboardingChecklist';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, MetricStrip, PageHeader, SeverityBadge, SourceBadge,
  StatusBadge, StatusDot,
} from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

export function findingTitle(row: FindingRow, t: (s: string) => string): string {
  return `${t(row.category)} · ${row.indicator}`;
}

interface Attention { key: string; tone: Tone; count: number; text: string; to: string; action: string }

/** What needs a person now, worst first. Every row is counted from the overview response; nothing is estimated. */
function attentionItems(data: Overview, t: (s: string, v?: Record<string, string | number>) => string): Attention[] {
  const failed = data.source_health.filter((item) => item.tone === 'danger').length;
  const unverified = data.domain_coverage.total - data.domain_coverage.verified;
  const items: Attention[] = [
    { key: 'high', tone: 'danger', count: data.metrics.high, to: '/findings', action: t('Review'),
      text: t('High-risk findings in the current filters') },
    { key: 'failed', tone: 'danger', count: failed, to: '/sources', action: t('Open'),
      text: t('Sources whose last check failed') },
    { key: 'review', tone: 'warning', count: data.metrics.awaiting_review, to: '/findings', action: t('Review'),
      text: t('Findings awaiting an attribution decision') },
    { key: 'domains', tone: 'warning', count: unverified, to: '/assets', action: t('Verify'),
      text: t('Domains awaiting DNS verification') },
    { key: 'alerts', tone: 'warning', count: data.telegram_deliveries.pending, to: '/alerts', action: t('Open'),
      text: t('Alerts waiting to be delivered') },
    { key: 'cases', tone: 'info', count: data.open_investigations, to: '/investigations', action: t('Open'),
      text: t('Open investigations') },
  ];
  return items.filter((item) => item.count > 0);
}

const TONE_RULE: Record<Tone, string> = {
  danger: 'bg-[#e8505b]', warning: 'bg-[#c4880f]', info: 'bg-[#3d8bd4]', success: 'bg-emerald-500', neutral: 'bg-zinc-500',
};

export default function OverviewPage() {
  const { t, formatDate, formatShort, formatRelative } = useI18n();
  const navigate = useNavigate();
  const { filters } = useFilters();
  const { workspace, isOwner, version, bump } = useWorkspace();
  const { notify } = useToast();
  const demo = useAction();
  const { data, error, loading, reload } = useApi(() => api.overview(filters), [filters, version]);

  const loadDemo = async () => {
    const result = await demo.run(() => api.loadDemo());
    if (result.ok) {
      notify('success', t('Synthetic demo data loaded: {count} fictional findings.', { count: result.value.new_findings }));
      bump();
    } else notify('error', t(result.error.message));
  };

  const status = data && (() => {
    const { active, total } = data.source_counts;
    const automatic = data.automatic_monitoring;
    const check = data.latest_check;
    const running = active > 0 || automatic;
    const tone: Tone = running ? 'success' : total ? 'warning' : 'neutral';
    return (
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1" data-testid="monitoring-status">
        <StatusDot tone={tone} />
        <span className="text-zinc-200">{running ? t('Monitoring active') : total ? t('Monitoring paused') : t('No monitoring sources')}</span>
        {automatic && <><span className="text-zinc-600" aria-hidden="true">/</span><span>{t('Automatic monitoring')}</span></>}
        {total > 0 && <><span className="text-zinc-600" aria-hidden="true">/</span>
          <span>{t('{active} of {total} sources running', { active, total })}</span></>}
        {check?.started && <><span className="text-zinc-600" aria-hidden="true">/</span>
          <span title={formatDate(check.started)}>{t('Last check {time}', { time: formatRelative(check.started) })}
            {check.status === 'Failed' && <span className="ml-1 text-crimson-400">({t('Failed')})</span>}</span></>}
      </span>
    );
  })();

  const header = (
    <PageHeader title={data?.company ?? workspace?.company ?? t('Overview')} subtitle={status}
      actions={<ReportFiltersBar sources={workspace?.sources_present ?? []} />} />
  );

  if (error) return <>{header}<div className="ex-card"><ErrorState message={error.message} onRetry={reload} /></div></>;
  if (!data) return <>{header}<LoadingState /></>;

  const m = data.metrics;
  const empty = m.total === 0 && !data.filters_narrowed;
  const viewAll = (to: string) => (
    <Link to={to} className="flex items-center gap-1 whitespace-nowrap text-zinc-400 hover:text-white">
      {t('View all')} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
    </Link>
  );
  const attention = attentionItems(data, t);
  const points = data.timeline.points;
  const trendLabel = t('Trend in the selected range');
  const row = 'flex items-center justify-between gap-3 border-t border-ink-700 py-2 first:border-t-0 first:pt-0 text-[13px]';

  return (
    <div data-testid="page-overview" aria-busy={loading} className="space-y-4">
      {header}
      <OnboardingChecklist />
      {empty && (
        <div className="ex-card p-5">
          <h2 className="text-[15px] font-semibold text-white">{t('Welcome to EXILENS.')}</h2>
          <p className="mt-1 text-[13px] text-zinc-300">
            {t('Register and verify your domain in Assets, then add approved sources in Sources to start monitoring.')}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to="/assets" className="ex-btn-primary">{t('Register a domain')}</Link>
            {isOwner && !data.has_demo && (
              <button type="button" className="ex-btn-secondary" onClick={loadDemo} disabled={demo.pending} data-testid="load-demo">
                <FlaskConical className="h-4 w-4" aria-hidden="true" /> {t('Load synthetic demo data')}
              </button>
            )}
          </div>
        </div>
      )}

      <MetricStrip>
        <MetricCard testId="kpi-high" label={t('High risk')} value={m.high} emphasis
          trend={{ values: points.map((point) => point.HIGH), label: trendLabel }}
          hint={m.high_critical_priority ? t('{count} on Critical-priority assets', { count: m.high_critical_priority }) : undefined} />
        <MetricCard testId="kpi-indicators" label={t('Matching indicators')} value={m.total}
          trend={{ values: points.map((point) => point.HIGH + point.MEDIUM + point.LOW), label: trendLabel }}
          detail={t('{count} new in 7 days', { count: m.new_recent })} />
        <MetricCard testId="kpi-sources" label={t('Data sources')} value={m.sources} detail={t('With findings in the current filters')} />
        <MetricCard testId="kpi-confirmed" label={t('Confirmed exposures')} value={m.confirmed}
          detail={t('{count} awaiting review', { count: m.awaiting_review })} />
      </MetricStrip>

      <section className="ex-card overflow-hidden" data-testid="needs-attention" aria-labelledby="attention-title">
        <header className="flex items-center justify-between gap-3 rounded-t border-b border-ink-700 bg-[var(--ex-th)] px-4 py-2">
          <h2 id="attention-title" className="text-[13px] font-semibold text-white">{t('Needs attention')}</h2>
          {attention.length > 0 && <span className="font-mono text-xs text-zinc-400">{attention.length}</span>}
        </header>
        {attention.length ? (
          <ul className="-mb-px grid grid-cols-1 lg:grid-cols-2">
            {attention.map((item) => (
              <li key={item.key} className="border-b border-ink-700 lg:odd:border-r">
                <Link to={item.to} className="group flex items-center gap-3 px-4 py-2.5 text-[13px] hover:bg-[var(--ex-row-hover)]">
                  <span className={`h-5 w-[3px] shrink-0 rounded-sm ${TONE_RULE[item.tone]}`} aria-hidden="true" />
                  <span className="w-10 shrink-0 text-right font-mono text-[15px] font-medium tabular-nums text-white">{item.count}</span>
                  <span className="min-w-0 flex-1 truncate text-zinc-200">{item.text}</span>
                  <span className="flex shrink-0 items-center gap-1 text-xs text-zinc-400 group-hover:text-white">
                    {item.action} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="flex items-center gap-2 px-4 py-3 text-[13px] text-zinc-300">
            <Check className="h-4 w-4 text-emerald-400" aria-hidden="true" /> {t('Nothing needs attention right now.')}
          </p>
        )}
      </section>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)]">
        <ChartCard title={t('Findings over time')}
          subtitle={data.timeline.granularity === 'week' ? t('Weekly totals, UTC') : t('Daily totals, UTC')} testId="chart-timeline"
          actions={<span className="font-mono text-xs text-zinc-400">{t('{count} in range', { count: points.reduce((sum, point) => sum + point.HIGH + point.MEDIUM + point.LOW, 0) })}</span>}>
          <FindingsTimeline points={data.timeline.points} />
        </ChartCard>
        <ChartCard title={t('Severity distribution')} testId="chart-severity">
          <SeverityBreakdown data={data.severity} />
        </ChartCard>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)]">
        <ChartCard title={t('Recent findings')} testId="recent-findings" flush actions={viewAll('/findings')}>
          <DataTable caption={t('Recent findings')} rows={data.recent} rowKey={(item) => item.id}
            onRowClick={(item) => navigate(`/findings?id=${item.id}`)}
            empty={<EmptyState title={t('No findings yet')} description={t('New findings appear after an approved source check.')} />}
            columns={[
              { key: 'id', header: '#', hideBelow: 'md', className: 'w-14',
                render: (item) => <span className="ex-mono text-zinc-400">{item.id}</span> },
              { key: 'title', header: t('Title'), render: (item) => (
                <span className="block min-w-0">
                  <span className="block truncate">{t(item.category)}</span>
                  <span className="ex-mono block truncate text-zinc-400">{item.indicator}</span>
                </span>) },
              { key: 'source', header: t('Source'), render: (item) => <SourceBadge source={item.source} />, hideBelow: 'sm' },
              { key: 'risk', header: t('Risk'), render: (item) => <SeverityBadge risk={item.risk} /> },
              { key: 'detected', header: t('Detected'), className: 'text-right', hideBelow: 'md',
                render: (item) => <span className="ex-mono whitespace-nowrap text-zinc-400">{formatShort(item.detected_at)}</span> },
            ]} />
        </ChartCard>
        <ChartCard title={t('Data sources')} testId="data-sources" actions={viewAll('/sources')}>
          {data.sources_summary.length ? (
            <ul>
              {data.sources_summary.map((item) => (
                <li key={item.name} className={row}>
                  <span className="min-w-0 flex-1"><SourceBadge source={item.name} /></span>
                  {item.state && (
                    <span className="hidden items-center gap-1.5 text-xs text-zinc-400 sm:flex">
                      <StatusDot tone={item.state === 'Active' ? 'success' : 'neutral'} /> {t(item.state)}
                    </span>
                  )}
                  <span className="w-10 text-right font-mono tabular-nums text-white" title={t('{count} findings', { count: item.count })}>{item.count}</span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title={t('No findings to summarize.')} description={t('Distribution appears after the first finding is detected.')} />
          )}
          <p className="mt-3 border-t border-ink-700 pt-2.5 text-xs text-zinc-400">
            {t('{active} active · {paused} paused monitoring sources', { active: data.source_counts.active, paused: data.source_counts.paused })}
          </p>
        </ChartCard>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 2xl:grid-cols-4">
        <ChartCard title={t('Domain coverage')} testId="domain-coverage"
          actions={<span className="font-mono text-zinc-300">{data.domain_coverage.verified}/{data.domain_coverage.total} {t('Verified domains').toLowerCase()}</span>}>
          <ul>
            {data.domain_coverage.domains.slice(0, 5).map((domain) => (
              <li key={domain.id} className={row}>
                <span className="ex-mono truncate text-zinc-200">{domain.value}</span>
                <StatusBadge label={domain.verified ? 'Verified' : 'Awaiting DNS verification'} tone={domain.verified ? 'success' : 'warning'} />
              </li>
            ))}
          </ul>
          {!data.domain_coverage.total && <p className="text-[13px] text-zinc-400">{t('No domains registered')}</p>}
        </ChartCard>

        <ChartCard title={t('Monitoring health')} testId="monitoring-health">
          <ul>
            <li className={row}>
              <span className="text-zinc-300">{t('Latest source check')}</span>
              {data.latest_check
                ? <StatusBadge label={({ OK: 'Succeeded', Failed: 'Failed', Interrupted: 'Interrupted', Running: 'Running' } as Record<string, string>)[data.latest_check.status] ?? data.latest_check.status}
                    tone={data.latest_check.status === 'OK' ? 'success' : data.latest_check.status === 'Failed' ? 'danger' : 'warning'} />
                : <StatusBadge label="No checks" />}
            </li>
            {data.latest_check && <li className="ex-mono -mt-1 pb-2 text-xs text-zinc-400">{data.latest_check.source} · {formatDate(data.latest_check.started)}</li>}
            {data.source_health.slice(0, 4).map((item) => (
              <li key={item.id} className={row}>
                <span className="truncate text-zinc-200" title={item.location}>{item.location}</span>
                <StatusBadge label={item.state} tone={item.tone} />
              </li>
            ))}
            {!data.source_health.length && <li className="text-[13px] text-zinc-400">{t('No sources have been saved for scheduled monitoring.')}</li>}
          </ul>
        </ChartCard>

        <ChartCard title={t('Open investigations')} testId="open-investigations" actions={viewAll('/investigations')}>
          <p className="font-mono text-[26px] font-medium leading-none tabular-nums text-white">{data.open_investigations}
            <span className="ml-2 font-sans text-xs font-normal text-zinc-400">{t('{count} incidents in total', { count: data.investigations_total })}</span></p>
          <dl className="mt-4 text-[13px]">
            <div className={row}><dt className="text-zinc-300">{t('Awaiting review')}</dt><dd className="font-mono text-white">{m.awaiting_review}</dd></div>
            <div className={row}><dt className="text-zinc-300">{t('New in 7 days')}</dt><dd className="font-mono text-white">{m.new_recent}</dd></div>
          </dl>
        </ChartCard>

        <ChartCard title={t('Integration status')} testId="integration-status">
          <ul>
            {data.integrations.map((item) => (
              <li key={item.name} className={row}>
                <span className="truncate text-zinc-200">{item.name}</span>
                <StatusBadge label={item.state} tone={item.tone} />
              </li>
            ))}
            <li className={`${row} text-xs text-zinc-400`}>
              <span>{t('Telegram deliveries')}</span>
              <span className="font-mono">{t('{sent} sent · {queued} pending', { sent: data.telegram_deliveries.sent, queued: data.telegram_deliveries.pending })}</span>
            </li>
          </ul>
        </ChartCard>
      </div>

      {data.categories.length > 0 && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <ChartCard title={t('Top exposure categories')}>
            <DistributionBars data={data.categories} translate />
          </ChartCard>
          <ChartCard title={t('Triage queue')} subtitle={t('Findings awaiting an attribution decision')} flush>
            {data.awaiting_review.length ? (
              <ul className="divide-y divide-ink-700">
                {data.awaiting_review.map((item) => (
                  <li key={item.id}>
                    <button type="button" className="flex w-full items-center gap-3 px-4 py-2 text-left text-[13px] hover:bg-[var(--ex-row-hover)]"
                      onClick={() => navigate(`/findings?id=${item.id}`)}>
                      <span className="ex-mono w-10 text-zinc-400">{item.id}</span>
                      <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200">{item.indicator}</span>
                      <SeverityBadge risk={item.risk} />
                      <StatusBadge label={item.attribution} tone="warning" />
                    </button>
                  </li>
                ))}
              </ul>
            ) : <EmptyState title={t('Nothing awaiting review.')} />}
          </ChartCard>
        </div>
      )}
      <p className="text-xs text-zinc-500">
        {t('Awaiting review and New in 7 days follow the report filters. Sources and incidents cover the whole workspace.')}
      </p>
    </div>
  );
}
