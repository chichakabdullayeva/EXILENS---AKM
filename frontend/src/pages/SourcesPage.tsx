import { Loader2, Pause, Play, Plus, Radar } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { SourceHealth } from '../api/types';
import { AutomaticMonitoring } from '../components/AutomaticMonitoring';
import { DataTable } from '../components/DataTable';
import { LeakDumpCheck } from '../components/LeakDumpCheck';
import { WorkspaceConnectors } from '../components/WorkspaceConnectors';
import { Modal } from '../components/Modal';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, FormInput, LoadingState, Notice, PageHeader, Select, SOURCE_LABELS, SourceIcon,
  StatusBadge, Tabs,
} from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const RUN_STATES: Record<string, [string, 'success' | 'danger' | 'warning' | 'info' | 'neutral']> = {
  OK: ['Succeeded', 'success'], Failed: ['Failed', 'danger'], Interrupted: ['Interrupted', 'warning'], Running: ['Running', 'info'],
};
const PLACEHOLDERS: Record<string, string> = {
  paste: 'https://pastebin.com/raw/…', telegram: 'channel_username', forum: 'https://forum.example/feed.xml',
  github_public: 'owner/repository', reddit: 'netsec',
};

function AddSource({ open, onClose, domains, types, onSaved }: {
  open: boolean; onClose: () => void; domains: { id: number; value: string }[]; types: string[]; onSaved: () => void;
}) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [asset, setAsset] = useState<number | null>(null);
  const [source, setSource] = useState('paste');
  const [location, setLocation] = useState('');
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    setError(null);
    const result = await action.run(() => api.createSource(asset ?? domains[0].id, source, location.trim()));
    if (result.ok) {
      notify('success', t('Scheduled source saved.'));
      setLocation('');
      onSaved();
      onClose();
    } else setError(t(result.error.message));
  };
  return (
    <Modal open={open} onClose={onClose} title={t('Save scheduled source')} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="ex-btn-primary" onClick={submit} disabled={action.pending || !location.trim()}>
          {action.pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Save scheduled source')}
        </button>
      </>}>
      <div className="space-y-4">
        <Select label={t('Domain for scheduled monitoring')} value={String(asset ?? domains[0]?.id ?? '')}
          onChange={(e) => setAsset(Number(e.target.value))} options={domains.map((d) => ({ value: String(d.id), label: d.value }))} />
        <Select label={t('Scheduled source type')} value={source} onChange={(e) => setSource(e.target.value)}
          options={types.map((type) => ({ value: type, label: t(SOURCE_LABELS[type] ?? type) }))} />
        <FormInput label={t('Approved raw URL or public channel username')} value={location} maxLength={300}
          placeholder={PLACEHOLDERS[source]} onChange={(e) => setLocation(e.target.value)} error={error} />
        <p className="text-xs text-zinc-400">{t('Paste: raw URL · Telegram: channel username · Forum: HTTPS RSS/Atom feed · GitHub: owner/repository · Reddit: subreddit or *')}</p>
        <p className="text-xs text-zinc-400">{t('Only approved public sources are accepted. Forum feeds must resolve to a public HTTPS destination.')}</p>
      </div>
    </Modal>
  );
}

function PasteCheck({ domains }: { domains: { id: number; value: string }[] }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const { bump } = useWorkspace();
  const action = useAction();
  const [asset, setAsset] = useState<number | null>(null);
  const [url, setUrl] = useState('');
  const submit = async () => {
    const result = await action.run(() => api.checkPaste(asset ?? domains[0].id, url.trim()));
    if (result.ok) {
      notify('success', t('Check complete. New findings: {count}.', { count: result.value.new_findings }));
      setUrl('');
      bump();
    } else notify('error', t(result.error.message));
  };
  return (
    <ChartCard title={t('Check a public paste')} subtitle={t('One-off check of an approved raw paste for a verified domain.')}>
      <div className="grid gap-3 md:grid-cols-[220px_minmax(0,1fr)_auto] md:items-end">
        <Select label={t('Verified domain')} value={String(asset ?? domains[0]?.id ?? '')} onChange={(e) => setAsset(Number(e.target.value))}
          options={domains.map((d) => ({ value: String(d.id), label: d.value }))} />
        <FormInput label={t('Raw paste URL')} value={url} maxLength={300} placeholder="https://pastebin.com/raw/…"
          onChange={(e) => setUrl(e.target.value)} />
        <button type="button" className="ex-btn-primary h-[42px]" onClick={submit} disabled={action.pending || url.trim().length < 8}>
          {action.pending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Radar className="h-4 w-4" aria-hidden="true" />}
          {action.pending ? t('Checking the approved source…') : t('Check paste')}
        </button>
      </div>
    </ChartCard>
  );
}

export default function SourcesPage() {
  const { t, formatDate, formatShort } = useI18n();
  const { notify } = useToast();
  const { version, bump } = useWorkspace();
  const [tab, setTab] = useState<'sources' | 'runs' | 'observations'>('sources');
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  const list = useApi(() => api.sources(), [version]);
  const data = list.data;

  const checkNow = async (source: SourceHealth) => {
    setBusy(source.id);
    try {
      const result = await api.checkSource(source.id);
      notify('success', t('Check complete. New findings: {count}.', { count: result.new_findings }));
    } catch (error) {
      const message = (error as Error).message;
      notify('error', message.startsWith('Source check failed')
        ? message.replace('Source check failed', t('Source check failed'))
        : t('Source check failed: {reason}', { reason: t(message) }));
    } finally {
      setBusy(null);
      bump();
    }
  };
  const toggle = async (source: SourceHealth) => {
    setBusy(source.id);
    try {
      await api.toggleSource(source.id, !source.enabled);
      bump();
    } catch (error) {
      notify('error', t((error as Error).message));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div data-testid="page-sources">
      <PageHeader title={t('Sources and collection')} subtitle={t('Approved sources checked for your verified domains.')}
        actions={data?.can_manage && (
          <button type="button" className="ex-btn-primary" onClick={() => setAdding(true)} disabled={!data.verified_domains.length}>
            <Plus className="h-4 w-4" aria-hidden="true" /> {t('Save scheduled source')}
          </button>)} />
      {list.error && <div className="ex-card"><ErrorState message={list.error.message} onRetry={list.reload} /></div>}
      {!data && !list.error && <LoadingState />}
      {data && (
        <>
          {!data.can_manage && <div className="mb-5"><Notice>{t('Analyst access: source configuration is managed by workspace Owners.')}</Notice></div>}
          {data.can_manage && !data.verified_domains.length && (
            <div className="mb-5"><Notice tone="warning">{t('Verify a domain in Assets to schedule a source.')}</Notice></div>
          )}
          <Tabs active={tab} onChange={setTab} tabs={[
            { id: 'sources', label: t('Scheduled sources') },
            { id: 'runs', label: t('Monitoring execution history') },
            { id: 'observations', label: t('Content versions') },
          ]} />
          {tab === 'sources' && (
            <div className="space-y-4">
              <AutomaticMonitoring coverage={data.automatic} />
              <WorkspaceConnectors canManage={data.can_manage} />
              <ChartCard title={t('Scheduled sources')} subtitle={t('The scheduled worker checks enabled sources; Check now runs one immediately.')}>
                <DataTable testId="sources-table" caption={t('Scheduled sources')} rows={data.items} rowKey={(s) => s.id}
                  empty={<EmptyState icon={Radar} title={t('No sources have been saved for scheduled monitoring.')} />}
                  columns={[
                    { key: 'source', header: t('Source'), render: (s) => (
                      <span className="flex min-w-0 items-center gap-3">
                        <SourceIcon source={s.source} />
                        <span className="min-w-0">
                          <span className="block text-zinc-100">{t(SOURCE_LABELS[s.source] ?? s.source)}</span>
                          <span className="ex-mono block max-w-[300px] truncate text-zinc-400" title={s.location}>{s.location}</span>
                        </span>
                      </span>) },
                    { key: 'domain', header: t('Domain'), hideBelow: 'md', render: (s) => s.domain ?? t('Unavailable domain') },
                    { key: 'state', header: t('Health'), render: (s) => (
                      <span className="flex flex-col gap-1">
                        <StatusBadge label={s.state} tone={s.tone} />
                        {s.error && <span className="text-xs text-crimson-400">{s.error}</span>}
                      </span>) },
                    { key: 'last', header: t('Last check'), hideBelow: 'lg', render: (s) => (
                      <span className="ex-mono text-zinc-400">{formatShort(s.finished ?? s.started)}{s.findings !== null ? ` · ${s.findings}` : ''}</span>) },
                    ...(data.can_manage ? [{ key: 'actions', header: t('Actions'), className: 'text-right', render: (s: SourceHealth) => (
                      <span className="flex justify-end gap-2">
                        <button type="button" className="ex-btn-secondary px-2.5 py-1.5 text-xs" onClick={() => checkNow(s)} disabled={busy !== null}
                          data-testid={`check-${s.id}`}>
                          {busy === s.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
                          {t('Check now')}
                        </button>
                        <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs" onClick={() => toggle(s)} disabled={busy !== null}>
                          {s.enabled ? <Pause className="h-3.5 w-3.5" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
                          {s.enabled ? t('Pause') : t('Resume')}
                        </button>
                      </span>) }] : []),
                  ]} />
              </ChartCard>
              {data.can_manage && data.verified_domains.length > 0 && <PasteCheck domains={data.verified_domains} />}
              {data.can_manage && data.verified_domains.length > 0 && <LeakDumpCheck domains={data.verified_domains} />}
            </div>
          )}
          {tab === 'runs' && (
            <ChartCard title={t('Monitoring execution history')} subtitle={t('Latest 100 checks for this workspace.')}>
              <DataTable caption={t('Monitoring execution history')} rows={data.runs} rowKey={(r) => r.id}
                empty={<EmptyState title={t('No source checks yet.')} description={t('Check a paste or save a scheduled source to record the first check.')} />}
                columns={[
                  { key: 'source', header: t('Source'), render: (r) => <span className="flex items-center gap-2"><SourceIcon source={r.source} />{t(SOURCE_LABELS[r.source] ?? r.source)}</span> },
                  { key: 'location', header: t('Location'), hideBelow: 'md', render: (r) => <span className="ex-mono block max-w-[260px] truncate">{r.location}</span> },
                  { key: 'started', header: t('Started UTC'), render: (r) => <span className="ex-mono text-zinc-400">{formatShort(r.started)}</span> },
                  { key: 'status', header: t('Status'), render: (r) => <StatusBadge label={(RUN_STATES[r.status] ?? [r.status])[0]} tone={(RUN_STATES[r.status] ?? [r.status, 'neutral'])[1]} /> },
                  { key: 'findings', header: t('New findings'), hideBelow: 'sm', render: (r) => r.findings },
                  { key: 'error', header: t('Error'), hideBelow: 'lg', render: (r) => r.error ?? '—' },
                ]} />
            </ChartCard>
          )}
          {tab === 'observations' && (
            <ChartCard title={t('Content versions')} subtitle={t('Matching content versions recorded for this workspace (URLs without query strings).')}>
              <DataTable caption={t('Content versions')} rows={data.observations} rowKey={(o) => o.id}
                empty={<EmptyState title={t('No content versions recorded yet.')} />}
                columns={[
                  { key: 'id', header: 'ID', render: (o) => `#${o.id}` },
                  { key: 'source', header: t('Source'), render: (o) => o.source },
                  { key: 'url', header: 'URL', render: (o) => <span className="ex-mono block max-w-[300px] truncate">{o.url}</span> },
                  { key: 'received', header: t('Received UTC'), hideBelow: 'md', render: (o) => formatDate(o.received) },
                  { key: 'digest', header: 'SHA-256', hideBelow: 'lg', render: (o) => <span className="ex-mono text-zinc-400">{o.digest.slice(0, 12)}…</span> },
                ]} />
            </ChartCard>
          )}
          {data.can_manage && data.verified_domains.length > 0 && (
            <AddSource open={adding} onClose={() => setAdding(false)} domains={data.verified_domains} types={data.types} onSaved={bump} />
          )}
        </>
      )}
    </div>
  );
}
