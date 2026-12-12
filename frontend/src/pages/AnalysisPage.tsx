import { BarChart3, Clock3, Gavel, Radar } from 'lucide-react';
import type { ResponseMetrics } from '../api/types';
import { api } from '../api/endpoints';
import { DistributionBars, FindingsTimeline, SeverityBreakdown } from '../components/Charts';
import { ReportFiltersBar } from '../components/Filters';
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, MetricStrip, PageHeader } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { duration } from '../lib/duration';

/** Median response times for the findings in the report (stat tiles, no chart). */
function ResponseTimes({ r }: { r: ResponseMetrics }) {
  const { t } = useI18n();
  const tiles = [
    { icon: Radar, label: t('Time to detect'), value: duration(r.detection.median_minutes, 'minutes', t),
      note: t('Median from publication to detection · {n} findings', { n: r.detection.samples }) },
    { icon: Clock3, label: t('Time to triage'), value: duration(r.triage.median_hours, 'hours', t),
      note: t('Median from detection to the first decision · {pending} waiting', { pending: r.triage.pending }) },
    { icon: Gavel, label: t('Time to resolve'), value: duration(r.resolution.median_hours, 'hours', t),
      note: t('Median investigation time · {resolved} resolved, {open} open', { resolved: r.resolution.resolved, open: r.resolution.open }) },
  ];
  return (
    <ChartCard title={t('Response times')} testId="response-times" flush
      subtitle={t('How quickly exposures are found, reviewed and closed. Medians, so a few old posts do not distort them.')}>
      <MetricStrip columns={3} bare>
        {tiles.map(({ label, value, note }) => <MetricCard key={label} label={label} value={value} detail={note} />)}
      </MetricStrip>
    </ChartCard>
  );
}

export default function AnalysisPage() {
  const { t } = useI18n();
  const { filters } = useFilters();
  const { workspace, version } = useWorkspace();
  const result = useApi(() => api.analysis(filters), [filters, version]);
  const data = result.data;
  return (
    <div data-testid="page-analysis">
      <PageHeader title={t('Exposure analysis')} subtitle={t('Trends and distributions computed from the findings in the current report filters.')}
        actions={<ReportFiltersBar sources={workspace?.sources_present ?? []} />} />
      {result.error && <div className="ex-card"><ErrorState message={result.error.message} onRetry={result.reload} /></div>}
      {!data && !result.error && <LoadingState />}
      {data && !data.total && (
        <div className="ex-card"><EmptyState icon={BarChart3} title={t('Nothing to analyze yet')}
          description={t('Adjust the report filters or check an approved source to populate these charts.')} /></div>
      )}
      {data && data.total > 0 && (
        <div className="space-y-4">
          {data.response && <ResponseTimes r={data.response} />}
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.85fr)_minmax(0,1fr)]">
            <ChartCard title={t('Detection timeline')} subtitle={t('{count} findings', { count: data.total })}>
              <FindingsTimeline points={data.timeline.points} height={280} />
            </ChartCard>
            <ChartCard title={t('Risk distribution')}>
              <SeverityBreakdown data={data.severity} />
            </ChartCard>
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 2xl:grid-cols-3">
            <ChartCard title={t('Findings by source')}><DistributionBars data={data.sources} /></ChartCard>
            <ChartCard title={t('Findings by category')}><DistributionBars data={data.categories} translate /></ChartCard>
            <ChartCard title={t('Exposure states')}><DistributionBars data={data.exposure} translate /></ChartCard>
            <ChartCard title={t('Attribution')}><DistributionBars data={data.attribution} translate /></ChartCard>
            <ChartCard title={t('Most affected assets')}><DistributionBars data={data.assets} /></ChartCard>
            <ChartCard title={t('Domain coverage')}>
              <p className="font-mono text-[26px] font-medium leading-none text-white">{data.domain_coverage.verified}
                <span className="text-base text-zinc-400"> / {data.domain_coverage.total}</span></p>
              <p className="mt-1.5 text-xs text-zinc-400">{t('Verified domains')}</p>
              <div className="mt-4 h-1.5 overflow-hidden rounded-sm bg-ink-700" aria-hidden="true">
                <div className="h-full bg-emerald-500"
                  style={{ width: `${data.domain_coverage.total ? (data.domain_coverage.verified / data.domain_coverage.total) * 100 : 0}%` }} />
              </div>
            </ChartCard>
          </div>
        </div>
      )}
    </div>
  );
}
