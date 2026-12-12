import { Download, FileJson, FileText, Loader2, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import { DataTable } from '../components/DataTable';
import { ExecutiveSummary } from '../components/ExecutiveSummary';
import { ReportFiltersBar } from '../components/Filters';
import { WeeklyReportSettings } from '../components/NotificationSettings';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, KeyValue, LoadingState, MetricCard, MetricStrip, Notice, PageHeader, SeverityBadge, SourceBadge, StatusBadge,
} from '../components/ui';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

export default function ReportsPage() {
  const { t, formatShort } = useI18n();
  const { notify } = useToast();
  const { filters, narrowed } = useFilters();
  const { workspace, version, isOwner } = useWorkspace();
  const [busy, setBusy] = useState<'csv' | 'pdf' | 'stix' | 'misp' | null>(null);
  const preview = useApi(() => api.reportPreview(filters), [filters, version]);
  const data = preview.data;

  const exportFile = async (kind: 'csv' | 'pdf' | 'stix' | 'misp') => {
    setBusy(kind);
    try {
      await { csv: api.exportCsv, pdf: api.exportPdf, stix: api.exportStix, misp: api.exportMisp }[kind](filters);
      notify('success', { csv: t('CSV export downloaded.'), pdf: t('PDF report downloaded.'), stix: t('STIX 2.1 bundle downloaded.'),
        misp: t('MISP event downloaded.') }[kind]);
    } catch (error) {
      notify('error', t((error as Error).message));
    } finally {
      setBusy(null);
    }
  };

  const dateLabel = filters.date_from || filters.date_to ? `${filters.date_from ?? '…'} – ${filters.date_to ?? '…'}` : t('All time');

  return (
    <div data-testid="page-reports">
      <PageHeader title={t('Workspace reports')} subtitle={t('{count} findings in the current filter selection', { count: data?.total ?? 0 })}
        actions={<ReportFiltersBar sources={workspace?.sources_present ?? []} />} />
      <div className="mb-4"><Notice tone="info">{t('Exports contain masked indicators only. Raw secrets are never included.')}</Notice></div>
      {preview.error && <div className="ex-card"><ErrorState message={preview.error.message} onRetry={preview.reload} /></div>}
      {!data && !preview.error && <LoadingState />}
      {data && (
        <div className="space-y-4">
          <ExecutiveSummary />
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
            <ChartCard title={t('Report configuration')}>
              <dl className="grid grid-cols-2 gap-4">
                <KeyValue label={t('Workspace')}>{data.company}</KeyValue>
                <KeyValue label={t('Detection dates (UTC)')}>{dateLabel}</KeyValue>
                <KeyValue label={t('Risk')}>{filters.risk.map((r) => t({ HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' }[r] ?? r)).join(', ')}</KeyValue>
                <KeyValue label={t('Sources')}>{filters.source.length ? filters.source.join(', ') : t('All sources')}</KeyValue>
                <KeyValue label={t('Attribution')}>{filters.attribution.map((a) => t(a)).join(', ')}</KeyValue>
                <KeyValue label={t('Synthetic demo data')}>{filters.include_demo && data.has_demo ? t('Included') : t('Excluded')}</KeyValue>
              </dl>
              {narrowed && <p className="mt-4 text-xs text-amber-300">{t('Filters applied')}</p>}
              <div className="mt-6 flex flex-wrap gap-2">
                <button type="button" className="ex-btn-primary" onClick={() => exportFile('csv')} disabled={busy !== null || !data.total} data-testid="export-csv">
                  {busy === 'csv' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Download className="h-4 w-4" aria-hidden="true" />}
                  {t('Download redacted CSV')}
                </button>
                <button type="button" className="ex-btn-secondary" onClick={() => exportFile('pdf')} disabled={busy !== null || !data.total} data-testid="export-pdf">
                  {busy === 'pdf' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FileText className="h-4 w-4" aria-hidden="true" />}
                  {t('Download PDF')}
                </button>
                <button type="button" className="ex-btn-secondary" onClick={() => exportFile('stix')} disabled={busy !== null || !data.total}
                  data-testid="export-stix" title={t('For SIEM and threat intelligence platforms. Look-alike domains are exported as indicators.')}>
                  {busy === 'stix' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FileJson className="h-4 w-4" aria-hidden="true" />}
                  {t('STIX 2.1')}
                </button>
                <button type="button" className="ex-btn-secondary" onClick={() => exportFile('misp')} disabled={busy !== null || !data.total}
                  data-testid="export-misp" title={t('For SIEM and threat intelligence platforms. Look-alike domains are exported as indicators.')}>
                  {busy === 'misp' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FileJson className="h-4 w-4" aria-hidden="true" />}
                  {t('MISP')}
                </button>
              </div>
            </ChartCard>
            <ChartCard title={t('Report preview')} subtitle={t('Summary of the rows that will be exported.')}>
              <MetricStrip>
                <MetricCard label={t('Indicators')} value={data.total} />
                <MetricCard label={t('High')} value={data.risks.HIGH} emphasis />
                <MetricCard label={t('Medium')} value={data.risks.MEDIUM} />
                <MetricCard label={t('Low')} value={data.risks.LOW} />
              </MetricStrip>
              <p className="mt-4 flex items-center gap-2 text-sm text-zinc-300">
                <ShieldCheck className="h-4 w-4 text-zinc-400" aria-hidden="true" />
                {t('Confirmed exposures')}: <span className="font-semibold text-white">{data.confirmed}</span>
                {data.demo_rows > 0 && <StatusBadge label={t('{count} synthetic demo rows', { count: data.demo_rows })} tone="warning" />}
              </p>
            </ChartCard>
          </div>
          <ChartCard title={t('First rows')} subtitle={t('Showing up to 25 rows, ordered by business priority and confidence.')}>
            <DataTable caption={t('Report preview')} rows={data.rows} rowKey={(r) => r.id}
              empty={<EmptyState icon={FileText} title={t('No findings match the current filters.')} />}
              columns={[
                { key: 'indicator', header: t('Masked indicator'), render: (r) => <span className="ex-mono block max-w-[280px] truncate">{r.indicator}</span> },
                { key: 'source', header: t('Source'), render: (r) => <SourceBadge source={r.source} /> },
                { key: 'risk', header: t('Risk'), render: (r) => <SeverityBadge risk={r.risk} /> },
                { key: 'bps', header: 'BPS', hideBelow: 'md', render: (r) => r.bps },
                { key: 'tcs', header: 'TCS', hideBelow: 'md', render: (r) => r.tcs },
                { key: 'attribution', header: t('Attribution'), hideBelow: 'sm', render: (r) => t(r.attribution) },
                { key: 'detected', header: t('Detected'), hideBelow: 'lg', render: (r) => <span className="ex-mono text-zinc-400">{formatShort(r.detected_at)}</span> },
              ]} />
          </ChartCard>
          <WeeklyReportSettings canManage={isOwner} />
        </div>
      )}
    </div>
  );
}
