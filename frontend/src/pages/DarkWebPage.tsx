import { Skull } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { Confidence, DarkwebItem } from '../api/types';
import { DataTable } from '../components/DataTable';
import {
  ChartCard, EmptyState, ErrorState, FormInput, LoadingState, MetricCard, MetricStrip, Notice, PageHeader, Select, SeverityBadge,
  SourceIcon, StatusBadge, sourceColor,
} from '../components/ui';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

// Confidence is how sure the match is, not how bad the finding is: it never uses the risk colours.
const CONFIDENCE_TONE: Record<Confidence, 'info' | 'neutral'> = { HIGH: 'info', MEDIUM: 'neutral', LOW: 'neutral' };
const CONFIDENCE_LABEL: Record<Confidence, string> = { HIGH: 'High confidence', MEDIUM: 'Medium confidence', LOW: 'Low confidence' };
const VERIFICATION: Record<string, ['danger' | 'warning' | 'neutral' | 'info', string]> = {
  'Confirmed exposure': ['danger', 'Confirmed exposure'],
  'Likely exposure': ['warning', 'Unverified claim'],
  'Unverified finding': ['info', 'Unverified mention'],
  'False positive': ['neutral', 'False positive'],
};

function Verification({ state }: { state: string }) {
  const { t } = useI18n();
  const [tone, label] = VERIFICATION[state] ?? ['neutral', state];
  return <StatusBadge dot label={t(label)} tone={tone} />;
}

function Address({ url }: { url: string }) {
  // Onion addresses are shown as text only: they are never opened from EXILENS.
  if (url.startsWith('https://') && !url.includes('.onion')) {
    return <a href={url} target="_blank" rel="noopener noreferrer nofollow" className="ex-mono block max-w-[240px] truncate text-zinc-300 underline-offset-2 hover:underline" title={url} onClick={(e) => e.stopPropagation()}>{url}</a>;
  }
  return <span className="ex-mono block max-w-[240px] truncate text-zinc-400" title={url}>{url}</span>;
}

export default function DarkWebPage() {
  const { t, formatDate, formatShort, formatNumber } = useI18n();
  const navigate = useNavigate();
  const { version } = useWorkspace();
  const data = useApi(() => api.darkweb(), [version]);
  const [filters, setFilters] = useState({ source: '', risk: '', verification: '', organization: '', from: '', to: '' });

  const items = useMemo(() => data.data?.items ?? [], [data.data]);
  const organizations = useMemo(() => [...new Set(items.map((item) => item.organization))].sort(), [items]);
  const shown = useMemo(() => items.filter((item) => {
    const day = item.created_at.slice(0, 10);
    return (!filters.source || item.source_type === filters.source) && (!filters.risk || item.risk_level === filters.risk)
      && (!filters.verification || item.verification === filters.verification)
      && (!filters.organization || item.organization === filters.organization)
      && (!filters.from || day >= filters.from) && (!filters.to || day <= filters.to);
  }), [items, filters]);
  const set = (name: keyof typeof filters) => (event: { target: { value: string } }) => setFilters({ ...filters, [name]: event.target.value });
  const max = Math.max(1, ...(data.data?.distribution ?? []).map((row) => row.count));
  const s = data.data?.summary;

  return (
    <div data-testid="page-darkweb">
      <PageHeader title={t('Dark web')}
        subtitle={t('Ransomware leak-site claims and mentions on reviewed dark-web pages that name your verified domains or company. EXILENS never downloads leaked data and never opens these pages from your browser.')} />
      {data.error && <div className="ex-card"><ErrorState message={data.error.message} onRetry={data.reload} /></div>}
      {!data.data && !data.error && <LoadingState />}
      {data.data && s && (
        <div className="space-y-4">
          <Notice tone="warning" title={t('Claims are not confirmed breaches')}>
            {t('A ransomware group or a dark-web page can be wrong or lying. Every finding stays unverified until your team reviews it; confidence (how sure the match is) is shown separately from the risk score.')}
          </Notice>
          <MetricStrip columns={6}>
            <MetricCard label={t('Dark-web findings')} value={formatNumber(s.total)} testId="darkweb-total" />
            <MetricCard label={t('New in the last 7 days')} value={formatNumber(s.new)} emphasis={s.new > 0} />
            <MetricCard label={t('Ransomware claims')} value={formatNumber(s.ransomware_claims)} emphasis={s.ransomware_claims > 0} />
            <MetricCard label={t('Monitored onion pages')} value={formatNumber(s.onion_sources)} />
            <MetricCard label={t('High risk')} value={formatNumber(s.high_risk)} emphasis={s.high_risk > 0} />
            <MetricCard label={t('Last successful collection')} value={<span className="text-base">{s.last_success ? formatShort(s.last_success) : '—'}</span>} />
          </MetricStrip>
          <div className="grid gap-4 xl:grid-cols-2">
            <ChartCard title={t('Source distribution')} subtitle={t('Dark-web findings by source.')} testId="darkweb-distribution">
              {data.data.distribution.length ? (
                <ul className="space-y-3">
                  {data.data.distribution.map((row) => (
                    <li key={row.source_type} className="grid grid-cols-[minmax(0,160px)_minmax(0,1fr)_40px] items-center gap-3 text-sm">
                      <span className="flex min-w-0 items-center gap-2 text-zinc-200"><SourceIcon source={row.source_type} /><span className="truncate">{row.label}</span></span>
                      <span className="h-1.5 rounded-sm bg-ink-700" aria-hidden="true">
                        <span className="block h-1.5 rounded-sm" style={{ width: `${(row.count / max) * 100}%`, background: sourceColor(row.source_type) }} />
                      </span>
                      <span className="ex-mono text-right text-zinc-200">{formatNumber(row.count)}</span>
                    </li>
                  ))}
                </ul>
              ) : <EmptyState icon={Skull} title={t('No dark-web findings yet.')} />}
            </ChartCard>
            <ChartCard title={t('Collectors')} subtitle={t('Which dark-web sources run for your workspace.')} testId="darkweb-collectors">
              <ul className="divide-y divide-ink-700">
                {data.data.collectors.map((c) => (
                  <li key={c.source_type} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                    <span className="flex items-center gap-2 text-zinc-200"><SourceIcon source={c.source_type} />{c.label}</span>
                    <span className="flex items-center gap-3">
                      <span className="text-xs text-zinc-400">{c.last_success ? t('Last run {date}', { date: formatDate(c.last_success) }) : ''}</span>
                      <StatusBadge dot label={c.enabled ? t('Active') : t('Off')} tone={c.enabled ? 'success' : 'neutral'} />
                    </span>
                  </li>
                ))}
              </ul>
            </ChartCard>
          </div>
          <ChartCard title={t('Recent dark-web detections')} testId="darkweb-detections"
            subtitle={t('Open a row to review it, record your decision or start an investigation.')}>
            <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
              <Select label={t('Source')} value={filters.source} onChange={set('source')}
                options={[{ value: '', label: t('All sources') }, ...data.data.collectors.map((c) => ({ value: c.source_type, label: c.label }))]} />
              <Select label={t('Risk')} value={filters.risk} onChange={set('risk')}
                options={[{ value: '', label: t('All') }, { value: 'HIGH', label: t('High') }, { value: 'MEDIUM', label: t('Medium') }, { value: 'LOW', label: t('Low') }]} />
              <Select label={t('Verification')} value={filters.verification} onChange={set('verification')}
                options={[{ value: '', label: t('All') }, ...Object.entries(VERIFICATION).map(([value, [, label]]) => ({ value, label: t(label) }))]} />
              <Select label={t('Organization')} value={filters.organization} onChange={set('organization')}
                options={[{ value: '', label: t('All') }, ...organizations.map((o) => ({ value: o, label: o }))]} />
              <FormInput label={t('From')} type="date" value={filters.from} onChange={set('from')} />
              <FormInput label={t('To')} type="date" value={filters.to} onChange={set('to')} />
            </div>
            <DataTable caption={t('Recent dark-web detections')} rows={shown} rowKey={(row: DarkwebItem) => row.id}
              onRowClick={(row) => navigate(`/findings?id=${row.id}`)}
              empty={<EmptyState icon={Skull} title={items.length ? t('No detections match these filters.') : t('No dark-web findings yet.')}
                description={items.length ? undefined : t('Verified domains are checked against ransomware leak sites every hour.')}
                action={items.length ? undefined : <Link to="/assets" className="ex-btn-secondary">{t('Open Assets')}</Link>} />}
              columns={[
                { key: 'matched', header: t('Matched'), render: (row) => (
                  <span className="block max-w-[220px] truncate text-zinc-100" title={row.matched}>{row.matched}
                    <span className="block truncate text-xs text-zinc-400">{[row.organization, row.group].filter(Boolean).join(' · ')}</span></span>) },
                { key: 'confidence', header: t('Confidence'), render: (row) => (
                  <span title={row.corroborated_by.length ? t('Also reported by {sources}', { sources: row.corroborated_by.join(', ') }) : undefined}>
                    <StatusBadge label={t(CONFIDENCE_LABEL[row.confidence])} tone={CONFIDENCE_TONE[row.confidence]} /></span>) },
                { key: 'risk', header: t('Risk'), render: (row) => <span className="flex items-center gap-2"><SeverityBadge risk={row.risk_level} /><span className="ex-mono text-xs text-zinc-400">{row.risk_score}</span></span> },
                { key: 'verification', header: t('Verification'), render: (row) => <Verification state={row.verification} /> },
                { key: 'source', header: t('Source'), hideBelow: 'md', render: (row) => (
                  <span className="flex min-w-0 items-center gap-2"><SourceIcon source={row.source_type} /><span className="truncate">{row.source_label}</span></span>) },
                { key: 'discovered', header: t('Discovered'), hideBelow: 'lg', render: (row) => <span className="ex-mono text-zinc-400">{row.discovered ? row.discovered.slice(0, 10) : '—'}</span> },
                { key: 'seen', header: t('First / last seen'), hideBelow: 'lg', render: (row) => (
                  <span className="ex-mono text-xs text-zinc-400">{formatShort(row.first_seen)}<br />{formatShort(row.last_seen)}</span>) },
                { key: 'url', header: t('Source address'), hideBelow: 'xl', render: (row) => <Address url={row.source_url} /> },
              ]} />
          </ChartCard>
        </div>
      )}
    </div>
  );
}
