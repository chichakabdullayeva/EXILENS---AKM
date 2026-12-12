import { Loader2, Pause, Play, Plus, Radar, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { CatalogItem } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useOptionalWorkspace } from '../state/WorkspaceProvider';
import { CheckState } from './AutomaticMonitoring';
import { DataTable } from './DataTable';
import { ConfirmationDialog } from './Modal';
import { useToast } from './Toast';
import {
  ChartCard, EmptyState, ErrorState, FormInput, LoadingState, Notice, Select, SOURCE_LABELS, SourceIcon, StatusBadge,
  TextArea,
} from './ui';

const PLACEHOLDERS: Record<string, string> = { telegram: 'channel_username', forum: 'https://forum.example/feed.xml' };

/** Platform administrators curate the shared sources that automatic monitoring reads for every workspace. */
export function PlatformCatalog() {
  const { t, formatShort } = useI18n();
  const { notify } = useToast();
  const workspace = useOptionalWorkspace();   // absent in the admin console
  const catalog = useApi(() => api.catalog(), []);
  const action = useAction();
  const [form, setForm] = useState({ source: 'telegram', location: '', label: '' });
  const [busy, setBusy] = useState<number | null>(null);
  const [removing, setRemoving] = useState<CatalogItem | null>(null);
  const [bulk, setBulk] = useState('');
  const [bulkResult, setBulkResult] = useState<{ line: string; source: string; status: string; message: string | null }[] | null>(null);
  const data = catalog.data;

  const run = async (id: number | null, task: () => Promise<unknown>, success?: string) => {
    setBusy(id);
    const result = await action.run(task);
    setBusy(null);
    if (result.ok && success) notify('success', t(success));
    if (!result.ok) notify('error', t(result.error.message));
    catalog.reload();
    workspace?.bump();
    return result;
  };

  const check = async (item: CatalogItem) => {
    const result = await run(item.id, () => api.checkCatalog(item.id));
    if (result.ok) notify('success', t('Check complete. New findings: {count}.', { count: (result.value as { new_findings: number }).new_findings }));
  };

  return (
    <div className="space-y-4" data-testid="platform-catalog">
      <ChartCard title={t('Automatic monitoring catalog')}
        subtitle={t('Shared public sources. The worker reads each one once per cycle and matches it against every workspace’s verified domains.')}>
        {catalog.error && <ErrorState message={catalog.error.message} onRetry={catalog.reload} />}
        {!data && !catalog.error && <LoadingState />}
        {data && (
          <>
            {!data.enabled && <div className="mb-4"><Notice tone="warning">{t('Automatic monitoring is switched off on this server (EXILENS_AUTO_MONITORING=0).')}</Notice></div>}
            <p className="mb-4 text-sm text-zinc-300">{t('Verified domains covered: {count}', { count: data.verified_domains })}</p>
            <DataTable testId="catalog-table" caption={t('Automatic monitoring catalog')} rows={data.items} rowKey={(item) => item.id}
              empty={<EmptyState icon={Radar} title={t('The catalog is empty.')} description={t('Add public Telegram channels or forum feeds where leaks are published.')} />}
              columns={[
                { key: 'source', header: t('Source'), render: (item) => (
                  <span className="flex min-w-0 items-center gap-3">
                    <SourceIcon source={item.source} />
                    <span className="min-w-0">
                      <span className="block text-zinc-100">{item.label}</span>
                      <span className="ex-mono block max-w-[280px] truncate text-zinc-400" title={item.location}>{item.location}</span>
                    </span>
                  </span>) },
                { key: 'state', header: t('Health'), render: (item) => (
                  <span className="flex flex-col items-start gap-1">
                    {item.enabled ? <CheckState status={item.last_status} /> : <span className="text-xs text-zinc-400">{t('Paused')}</span>}
                    {item.last_error && <span className="max-w-[260px] text-xs text-crimson-400">{t(item.last_error)}</span>}
                  </span>) },
                { key: 'last', header: t('Last check'), hideBelow: 'lg', render: (item) => (
                  <span className="ex-mono text-zinc-400">{item.last_checked ? formatShort(item.last_checked) : '—'}{item.last_findings !== null ? ` · ${item.last_findings}` : ''}</span>) },
                { key: 'actions', header: t('Actions'), className: 'text-right', render: (item) => (
                  <span className="flex flex-wrap justify-end gap-2">
                    <button type="button" className="ex-btn-secondary px-2.5 py-1.5 text-xs" disabled={busy !== null || !item.enabled}
                      onClick={() => check(item)} data-testid={`catalog-check-${item.id}`}>
                      {busy === item.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
                      {t('Check now')}
                    </button>
                    <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs" disabled={busy !== null}
                      onClick={() => run(item.id, () => api.toggleCatalog(item.id, !item.enabled))}>
                      {item.enabled ? <Pause className="h-3.5 w-3.5" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
                      {item.enabled ? t('Pause') : t('Resume')}
                    </button>
                    <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs text-crimson-400" disabled={busy !== null}
                      onClick={() => setRemoving(item)} aria-label={`${t('Remove')} ${item.label}`}>
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </span>) },
              ]} />
          </>
        )}
      </ChartCard>

      <ChartCard title={t('Add a catalog source')}>
        <form className="grid gap-3 md:grid-cols-[230px_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end" onSubmit={async (event) => {
          event.preventDefault();
          const result = await run(null, () => api.addCatalog(form.source, form.location.trim(), form.label.trim()), 'Catalog source added.');
          if (result.ok) setForm({ ...form, location: '', label: '' });
        }}>
          <Select label={t('Source type')} value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })}
            options={(data?.types ?? ['telegram', 'forum']).map((type) => ({ value: type, label: t(SOURCE_LABELS[type] ?? type) }))} />
          <FormInput label={t('Public channel username or HTTPS feed')} value={form.location} maxLength={300}
            placeholder={PLACEHOLDERS[form.source]} onChange={(e) => setForm({ ...form, location: e.target.value })} />
          <FormInput label={t('Label shown to customers')} value={form.label} maxLength={80}
            onChange={(e) => setForm({ ...form, label: e.target.value })} />
          <button type="submit" className="ex-btn-primary h-[42px]" disabled={action.pending || !form.location.trim() || !form.label.trim()}>
            <Plus className="h-4 w-4" aria-hidden="true" /> {t('Add')}
          </button>
        </form>
        <p className="mt-3 text-xs text-zinc-400">{t('Add only public sources you are allowed to monitor. Private invite links (t.me/+…) are not supported. Customers see the label, not the address.')}</p>
      </ChartCard>

      <ChartCard title={t('Add many sources')} testId="catalog-bulk"
        subtitle={t('One source per line, optionally followed by a comma and a label. Telegram: @channel, t.me/channel or channel. Forums: the https:// address of their RSS/Atom feed.')}>
        <form className="space-y-3" onSubmit={async (event) => {
          event.preventDefault();
          const result = await action.run(() => api.bulkCatalog(bulk));
          if (result.ok) {
            setBulkResult(result.value.items);
            notify('success', t('Sources added: {count}.', { count: result.value.added }));
            if (result.value.added) setBulk('');
            catalog.reload();
            workspace?.bump();
          } else notify('error', t(result.error.message));
        }}>
          <TextArea label={t('Sources')} value={bulk} rows={6} maxLength={30000} data-testid="catalog-bulk-text"
            placeholder={'@leak_channel\nt.me/another_channel, Another channel\nhttps://forum.example/feed.xml, Example forum'}
            onChange={(e) => setBulk(e.target.value)} />
          <button type="submit" className="ex-btn-primary" disabled={action.pending || !bulk.trim()} data-testid="catalog-bulk-submit">
            <Plus className="h-4 w-4" aria-hidden="true" /> {t('Add all')}
          </button>
        </form>
        {bulkResult && (
          <ul className="mt-4 divide-y divide-ink-700 rounded border border-ink-700 text-sm" data-testid="catalog-bulk-result">
            {bulkResult.map((item, index) => (
              <li key={`${index}-${item.line}`} className="flex flex-wrap items-center gap-3 px-3 py-2">
                <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200">{item.line}</span>
                <StatusBadge label={item.status === 'added' ? t('Added') : item.status === 'exists' ? t('Already in the catalog') : t('Not added')}
                  tone={item.status === 'added' ? 'success' : item.status === 'exists' ? 'neutral' : 'danger'} />
                {item.status === 'invalid' && item.message && <span className="w-full text-xs text-crimson-400">{t(item.message)}</span>}
              </li>
            ))}
          </ul>
        )}
      </ChartCard>

      <ConfirmationDialog open={removing !== null} danger title={t('Remove catalog source')} pending={action.pending}
        message={t('Automatic monitoring stops reading this source. Findings already recorded stay in each workspace.')}
        confirmLabel={t('Remove')} onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          const item = removing;
          setRemoving(null);
          if (item) await run(item.id, () => api.removeCatalog(item.id), 'Catalog source removed.');
        }} />
    </div>
  );
}
