import { BellOff } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/endpoints';
import { DataTable } from '../components/DataTable';
import { TelegramSettings } from '../components/TelegramSettings';
import {
  ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, MetricStrip, Notice, PageHeader, SeverityBadge, StatusBadge,
} from '../components/ui';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const DELIVERY_TONES: Record<string, 'success' | 'warning' | 'danger' | 'neutral' | 'info'> = {
  Sent: 'success', Pending: 'warning', Sending: 'info', Failed: 'danger', Suppressed: 'neutral',
};
const RISKS = ['', 'HIGH', 'MEDIUM', 'LOW'];

export default function AlertsPage() {
  const { t, formatShort } = useI18n();
  const navigate = useNavigate();
  const { filters } = useFilters();
  const { isOwner, version } = useWorkspace();
  const [channel, setChannel] = useState('');
  const [status, setStatus] = useState('');
  const [risk, setRisk] = useState('');
  const list = useApi(() => api.alerts({ channel: channel || undefined, status: status || undefined, include_demo: filters.include_demo }),
    [channel, status, filters.include_demo, version]);
  const data = list.data;
  const items = (data?.items ?? []).filter((item) => !risk || item.risk === risk);

  return (
    <div data-testid="page-alerts">
      <PageHeader title={t('Alerts')} subtitle={t('Notification destinations and delivery history.')} />
      {list.error && <div className="ex-card"><ErrorState message={list.error.message} onRetry={list.reload} /></div>}
      {!data && !list.error && <LoadingState />}
      {data && (
        <div className="space-y-4">
          <MetricStrip>
            <MetricCard label={t('Sent')} value={data.counts.Sent} />
            <MetricCard label={t('Pending')} value={data.counts.Pending + data.counts.Sending} />
            <MetricCard label={t('Retrying after a failed attempt')} value={data.retrying} emphasis={data.retrying > 0} />
            <MetricCard label={t('Suppressed')} value={data.counts.Suppressed} />
          </MetricStrip>
          <p className="text-xs text-zinc-400">{t('Counts are delivery records written by the alert queue and the scheduled worker. Sent means the worker recorded a successful send.')} {t('A failed send stays Pending and is retried with backoff.')}</p>

          <ChartCard title={t('Alert delivery')} subtitle={t('Latest 100 matching delivery records')}
            actions={<div className="flex flex-wrap gap-2">
              <select className="ex-input h-8 w-auto py-1 text-xs" value={risk} onChange={(e) => setRisk(e.target.value)} aria-label={t('Severity')}>
                {RISKS.map((r) => <option key={r} value={r}>{r ? t({ HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' }[r]!) : t('All severities')}</option>)}
              </select>
              <select className="ex-input h-8 w-auto py-1 text-xs" value={channel} onChange={(e) => setChannel(e.target.value)} aria-label={t('Alert channels')}>
                <option value="">{t('All channels')}</option>
                {data.channels.map((c) => <option key={c} value={c}>{t(c)}</option>)}
              </select>
              <select className="ex-input h-8 w-auto py-1 text-xs" value={status} onChange={(e) => setStatus(e.target.value)} aria-label={t('Delivery status')}>
                <option value="">{t('All statuses')}</option>
                {data.states.map((s) => <option key={s} value={s}>{t(s)}</option>)}
              </select>
            </div>}>
            <DataTable testId="alerts-table" caption={t('Alert delivery')} rows={items} rowKey={(d) => `${d.finding_id}-${d.channel}`}
              onRowClick={(d) => navigate(`/findings?id=${d.finding_id}`)}
              empty={<EmptyState icon={BellOff} title={t('No alert deliveries match this view.')}
                description={t('Alerts are queued for confirmed or high-priority exposures on monitored assets.')} />}
              columns={[
                { key: 'finding', header: t('Finding'), render: (d) => <span className="ex-mono text-zinc-400">#{d.finding_id}</span> },
                { key: 'indicator', header: t('Masked indicator'), render: (d) => <span className="ex-mono block max-w-[260px] truncate">{d.indicator}</span> },
                { key: 'risk', header: t('Risk'), render: (d) => <SeverityBadge risk={d.risk} /> },
                { key: 'channel', header: t('Channel'), render: (d) => t(d.channel) },
                { key: 'status', header: t('Status'), render: (d) => <StatusBadge label={d.status} tone={DELIVERY_TONES[d.status] ?? 'neutral'} dot /> },
                { key: 'attempts', header: t('Attempts'), hideBelow: 'md', render: (d) => d.attempts },
                { key: 'detected', header: t('Detected'), hideBelow: 'lg', render: (d) => <span className="ex-mono text-zinc-400">{formatShort(d.detected_at)}</span> },
              ]} />
          </ChartCard>

          {isOwner ? <TelegramSettings /> : (
            <ChartCard title={t('Telegram notification destination')} actions={<StatusBadge label={data.telegram.state} tone={data.telegram.tone} dot />}>
              <Notice>{t('Workspace Owners configure Telegram delivery.')}</Notice>
            </ChartCard>
          )}
        </div>
      )}
    </div>
  );
}
