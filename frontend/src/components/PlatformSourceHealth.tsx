import { api } from '../api/endpoints';
import type { Tone } from '../api/types';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { DataTable } from './DataTable';
import { ChartCard, ErrorState, LoadingState, MetricCard, MetricStrip, Notice, StatusBadge } from './ui';

const STATE_TONE: Record<string, Tone> = {
  Failing: 'danger', Overdue: 'danger', 'Long-running': 'warning', Degraded: 'warning', Waiting: 'neutral', Healthy: 'success',
};

function seconds(ms: number | null) {
  return ms === null ? '—' : `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)} s`;
}

/** Admin view: whether every scheduled source actually completes on time (not merely whether the process runs). */
export function PlatformSourceHealth() {
  const { t, formatDate } = useI18n();
  const health = useApi(() => api.sourceHealth(), []);
  if (health.error) return <ChartCard title={t('Source health')}><ErrorState message={health.error.message} onRetry={health.reload} /></ChartCard>;
  if (!health.data) return <LoadingState />;
  const d = health.data;
  const unhealthy = d.sources.filter((s) => ['Failing', 'Overdue', 'Long-running'].includes(s.state)).length;
  return (
    <div className="space-y-5">
      <Notice tone="info">{t('A source counts as healthy only when its scheduled checks complete on time. Failing: three or more failures in a row. Overdue: no success for more than twice its interval. Degraded: a failure or a provider rate limit in the last 24 hours.')}</Notice>
      <MetricStrip columns={4}>
        <MetricCard label={t('Worker')} value={d.worker.stale ? t('Stopped') : t('Running')}
          hint={d.worker.stale ? t('No activity for 30 minutes') : undefined}
          detail={d.worker.last_seen ? t('Last activity {time}', { time: formatDate(d.worker.last_seen) }) : t('Never')} />
        <MetricCard label={t('Sources needing attention')} value={unhealthy} hint={unhealthy ? t('Failing, overdue or long-running') : undefined} />
        <MetricCard label={t('Alerts waiting for delivery')} value={d.deliveries.pending} />
        <MetricCard label={t('Dead-letter alerts')} value={d.deliveries.dead_letter}
          hint={d.deliveries.dead_letter ? t('Eight or more failed delivery attempts') : undefined} />
      </MetricStrip>
      <ChartCard title={t('Sources')} flush>
        <DataTable testId="source-health" caption={t('Source health')} rows={d.sources} rowKey={(s) => s.source}
          columns={[
            { key: 'name', header: t('Source'), render: (s) => t(s.name) },
            { key: 'state', header: t('State'), render: (s) => <StatusBadge label={t(s.state)} tone={STATE_TONE[s.state] ?? 'neutral'} /> },
            { key: 'jobs', header: t('Checks'), render: (s) => <span className="tabular-nums">{s.jobs}</span> },
            { key: 'last', header: t('Last success'), render: (s) => (s.last_success ? formatDate(s.last_success) : '—') },
            { key: 'runs', header: t('Runs (24 h)'), hideBelow: 'sm', render: (s) => <span className="tabular-nums">{s.runs_24h}</span> },
            { key: 'failed', header: t('Failed (24 h)'), hideBelow: 'sm', render: (s) => <span className="tabular-nums">{s.failed_24h}</span> },
            { key: 'rate', header: t('Rate limited (24 h)'), hideBelow: 'md', render: (s) => <span className="tabular-nums">{s.rate_limited_24h}</span> },
            { key: 'p95', header: t('Slowest run (p95)'), hideBelow: 'md', render: (s) => seconds(s.p95_ms) },
          ]} />
      </ChartCard>
      <ChartCard title={t('Checks needing attention')} flush>
        <DataTable testId="job-health" caption={t('Checks needing attention')}
          rows={d.jobs.filter((j) => j.state !== 'Healthy' && j.state !== 'Waiting')} rowKey={(j) => j.key}
          empty={<p className="p-4 text-sm text-zinc-400">{t('Every scheduled check completed on time.')}</p>}
          columns={[
            { key: 'label', header: t('Check'), render: (j) => <span className="ex-mono text-xs">{j.label}</span> },
            { key: 'state', header: t('State'), render: (j) => <StatusBadge label={t(j.state)} tone={STATE_TONE[j.state] ?? 'neutral'} /> },
            { key: 'failures', header: t('Failures in a row'), render: (j) => <span className="tabular-nums">{j.failures}</span> },
            { key: 'error', header: t('Last error'), render: (j) => <span className="text-xs text-zinc-300">{j.last_error ?? '—'}</span> },
            { key: 'retry', header: t('Next retry'), hideBelow: 'sm', render: (j) => (j.retry_at ? formatDate(j.retry_at) : '—') },
          ]} />
      </ChartCard>
    </div>
  );
}
