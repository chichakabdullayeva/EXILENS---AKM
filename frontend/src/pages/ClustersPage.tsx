import { GitMerge } from 'lucide-react';
import { ClusterTimeline } from '../components/ExposureTimeline';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { ExposureCluster, Risk, Tone } from '../api/types';
import { Modal } from '../components/Modal';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, KeyValue, LoadingState, PageHeader, SeverityBadge, SOURCE_LABELS, SourceIcon, StatusBadge,
  TextArea,
} from '../components/ui';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const STATUS_TONE: Record<string, Tone> = { Open: 'warning', Confirmed: 'danger', Rejected: 'neutral' };
const CONFIDENCE_TONE: Record<string, Tone> = { High: 'danger', Medium: 'warning', Low: 'neutral' };
const GROUP_LABELS: Record<string, string> = {
  account: 'Account', username: 'Username', secret: 'Secret', document: 'Registered document', 'lookalike host': 'Look-alike host',
};
const GROUP_WORDS: Record<string, string> = {
  account: 'address', username: 'username', secret: 'secret (compared by SHA-256 digest)', document: 'registered document',
  'lookalike host': 'look-alike host',
};

/** The server's reasons, rebuilt from the cluster's fields so they are shown in the interface language. */
function reasons(cluster: ExposureCluster, t: (key: string, params?: Record<string, string | number>) => string): string[] {
  const out = [t('The same {what} appears at {locations} locations in {count} independent source types: {sources}.', {
    what: t(GROUP_WORDS[cluster.group] ?? cluster.group), locations: cluster.locations, count: cluster.sources.length,
    sources: cluster.sources.map((s) => t(SOURCE_LABELS[s] ?? s)).join(', '),
  })];
  if (cluster.exact_proof) out.push(t('At least one observation is exact proof (credential pair, registered secret or document, or canary address).'));
  if (cluster.sources.length === 1) out.push(t('All locations are in one source type, so they may be reposts of one leak.'));
  return out;
}

function Decide({ cluster, onClose, onDone }: { cluster: ExposureCluster | null; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const [decision, setDecision] = useState<'Confirmed' | 'Rejected' | 'Open'>('Confirmed');
  const [note, setNote] = useState('');
  const [pending, setPending] = useState(false);
  const save = async () => {
    if (!cluster) return;
    setPending(true);
    try {
      const reply = await api.decideCluster(cluster.id, decision, note);
      notify('success', decision === 'Confirmed'
        ? t('Cluster confirmed; {count} findings without a decision were confirmed.', { count: reply.findings_confirmed })
        : t('Cluster updated.'));
      setNote('');
      onDone();
      onClose();
    } catch (err) {
      notify('error', t((err as Error).message));
    } finally {
      setPending(false);
    }
  };
  return (
    <Modal open={Boolean(cluster)} onClose={onClose} title={t('Decide on {id}', { id: cluster?.display_id ?? '' })} footer={
      <button type="button" className="ex-btn-primary" onClick={save} disabled={pending || !note.trim()}>{t('Save decision')}</button>}>
      <div className="space-y-4">
        <fieldset className="flex flex-wrap gap-4">
          <legend className="ex-label">{t('Decision')}</legend>
          {(['Confirmed', 'Rejected', 'Open'] as const).map((value) => (
            <label key={value} className="flex items-center gap-2 text-sm">
              <input type="radio" name="cluster-decision" className="accent-crimson-600" checked={decision === value}
                onChange={() => setDecision(value)} /> {t(value === 'Open' ? 'Reopen' : value)}
            </label>
          ))}
        </fieldset>
        <p className="text-xs text-zinc-400">{t('Confirming records a Confirmed review on each finding of the cluster that has no decision yet. Rejecting only marks the grouping as wrong; every finding keeps its own decision.')}</p>
        <TextArea label={t('Reason')} value={note} maxLength={900} onChange={(e) => setNote(e.target.value)} />
      </div>
    </Modal>
  );
}

function ClusterCard({ cluster, onDecide }: { cluster: ExposureCluster; onDecide: () => void }) {
  const { t, formatDate } = useI18n();
  const [timeline, setTimeline] = useState(false);   // loaded only once the section is opened
  return (
    <ChartCard testId={`cluster-${cluster.id}`} title={`${cluster.display_id} · ${cluster.indicator}`}
      subtitle={t(GROUP_LABELS[cluster.group] ?? cluster.group)}
      actions={<div className="flex items-center gap-2">
        <StatusBadge label={t(cluster.status)} tone={STATUS_TONE[cluster.status] ?? 'neutral'} />
        <button type="button" className="ex-btn-secondary" onClick={onDecide}>{t('Decide')}</button>
      </div>}>
      <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <KeyValue label={t('Related findings')}>{cluster.findings}</KeyValue>
        <KeyValue label={t('Independent sources')}>{cluster.sources.length}</KeyValue>
        <KeyValue label={t('First seen')}>{cluster.first_seen ? formatDate(cluster.first_seen) : '—'}</KeyValue>
        <KeyValue label={t('Latest observation')}>{cluster.last_seen ? formatDate(cluster.last_seen) : '—'}</KeyValue>
        <KeyValue label={t('Confidence')}><StatusBadge label={t(cluster.confidence)} tone={CONFIDENCE_TONE[cluster.confidence]} /></KeyValue>
        <KeyValue label={t('Business priority')}>{t(cluster.business_priority)}</KeyValue>
      </div>
      <div className="mt-4 flex flex-wrap gap-2" aria-label={t('Sources')}>
        {cluster.sources.map((source) => (
          <span key={source} className="inline-flex items-center gap-1.5 rounded border border-ink-700 px-2 py-1 text-xs">
            <SourceIcon source={source} /> {t(SOURCE_LABELS[source] ?? source)}
          </span>
        ))}
      </div>
      <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-zinc-300">
        {reasons(cluster, t).map((reason) => <li key={reason}>{reason}</li>)}
      </ul>
      <table className="mt-4 w-full text-left text-sm">
        <caption className="sr-only">{t('Related findings')}</caption>
        <thead className="text-xs text-zinc-400"><tr>
          <th className="py-1 font-normal">{t('Finding')}</th><th className="py-1 font-normal">{t('Source')}</th>
          <th className="py-1 font-normal">{t('Indicator')}</th><th className="py-1 font-normal">{t('Risk')}</th>
          <th className="hidden py-1 font-normal sm:table-cell">{t('Found')}</th>
        </tr></thead>
        <tbody>
          {cluster.members.map((m) => (
            <tr key={m.finding_id} className="border-t border-ink-800">
              <td className="py-1.5"><Link className="ex-mono text-crimson-300 hover:underline" to={`/findings?id=${m.finding_id}`}>#{m.finding_id}</Link></td>
              <td className="py-1.5">{m.source_name}</td>
              <td className="ex-mono py-1.5">{m.indicator}</td>
              <td className="py-1.5"><SeverityBadge risk={m.risk as Risk} /></td>
              <td className="hidden py-1.5 text-zinc-400 sm:table-cell">{m.found ? formatDate(m.found) : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <details className="mt-4 rounded border border-ink-700 px-3 py-2" data-testid={`cluster-timeline-${cluster.id}`}
        onToggle={(event) => setTimeline(event.currentTarget.open)}>
        <summary className="cursor-pointer text-sm font-medium text-zinc-200">{t('Exposure timeline')}</summary>
        {timeline && <div className="mt-3"><ClusterTimeline id={cluster.id} /></div>}
      </details>
    </ChartCard>
  );
}

export default function ClustersPage() {
  const { t } = useI18n();
  const { version, bump } = useWorkspace();
  const list = useApi(() => api.clusters(), [version]);
  const [deciding, setDeciding] = useState<ExposureCluster | null>(null);
  return (
    <div data-testid="page-clusters">
      <PageHeader title={t('Exposure clusters')}
        subtitle={t('The same exposed account, secret or document found in several sources, grouped with the reasons and confidence.')} />
      {list.error && <div className="ex-card"><ErrorState message={list.error.message} onRetry={list.reload} /></div>}
      {!list.data && !list.error && <LoadingState />}
      {list.data && !list.data.items.length && (
        <div className="ex-card"><EmptyState icon={GitMerge} title={t('No exposure clusters yet.')}
          description={t('A cluster appears when the same account, secret, document or look-alike host is found at two or more locations. Domain mentions and IP addresses alone are never grouped.')} /></div>
      )}
      <div className="space-y-5">
        {list.data?.items.map((cluster) => <ClusterCard key={cluster.id} cluster={cluster} onDecide={() => setDeciding(cluster)} />)}
      </div>
      <Decide cluster={deciding} onClose={() => setDeciding(null)} onDone={bump} />
    </div>
  );
}
