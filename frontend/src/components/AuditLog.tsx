import { History } from 'lucide-react';
import { api } from '../api/endpoints';
import type { AuditEntry } from '../api/types';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { DataTable } from './DataTable';
import { ChartCard, EmptyState, ErrorState, LoadingState } from './ui';

/** Who changed what, newest first. Workspace events for Owners; platform events in the admin console. */
export function AuditLog({ scope }: { scope: 'workspace' | 'platform' }) {
  const { t, formatDate } = useI18n();
  const log = useApi(() => (scope === 'platform' ? api.platformAudit() : api.audit()), [scope]);
  return (
    <ChartCard title={t('Audit log')} testId={`audit-log-${scope}`}
      subtitle={t('Every change made through EXILENS, with who made it and when. Contents of requests (notes, passwords, keys) are never recorded. Kept for {days} days.',
        { days: log.data?.retention_days ?? 400 })}>
      {log.error && <ErrorState message={log.error.message} onRetry={log.reload} />}
      {!log.data && !log.error && <LoadingState />}
      {log.data && (
        <DataTable testId="audit-table" caption={t('Audit log')} rows={log.data.items} rowKey={(item: AuditEntry) => item.id}
          empty={<EmptyState icon={History} title={t('No changes recorded yet.')} />}
          columns={[
            { key: 'at', header: t('When'), render: (item: AuditEntry) => <span className="ex-mono whitespace-nowrap text-zinc-400">{formatDate(item.at)}</span> },
            { key: 'actor', header: t('Who'), render: (item: AuditEntry) => <span className="block max-w-[220px] truncate" title={item.actor ?? ''}>{item.actor ?? '—'}</span> },
            { key: 'action', header: t('Action'), render: (item: AuditEntry) => t(item.action) },
            { key: 'target', header: t('Target'), hideBelow: 'sm', render: (item: AuditEntry) => <span className="ex-mono text-zinc-300">{item.target || '—'}</span> },
          ]} />
      )}
    </ChartCard>
  );
}
