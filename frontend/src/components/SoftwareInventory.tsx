import { Package, Plus, Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { api } from '../api/endpoints';
import type { AssetItem, KevMatch } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { useToast } from './Toast';
import { ChartCard, EmptyState, ErrorState, FormInput, LoadingState, Notice, Select, StatusBadge } from './ui';

/** EPSS as a percentage with one decimal ("91.2 %"), or null when not scored. */
export function epssText(value: number | null, formatNumber: (n: number) => string): string | null {
  if (value === null || value === undefined) return null;
  return `${formatNumber(Math.round(value * 1000) / 10)} %`;
}

function Match({ match }: { match: KevMatch }) {
  const { t, formatNumber } = useI18n();
  const epss = epssText(match.epss, formatNumber);
  return (
    <li className="rounded border border-ink-700 px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <a href={match.url} target="_blank" rel="noopener noreferrer nofollow"
          className="ex-mono text-sky-300 underline underline-offset-2 hover:text-sky-200">{match.cve}</a>
        <span className="text-zinc-200">{match.name}</span>
        {match.ransomware === 'Known' && <StatusBadge label={t('Used in ransomware campaigns')} tone="danger" />}
        {epss && <StatusBadge label={t('EPSS {value}', { value: epss })} tone={match.epss! >= 0.1 ? 'warning' : 'neutral'} />}
      </div>
      <p className="mt-1 text-xs text-zinc-400">
        {t('Added to the CISA catalog on {date}.', { date: match.date_added })}
        {match.due_date && <> {t('CISA due date: {date}.', { date: match.due_date })}</>}
        {' '}{t('Check whether your version is affected.')}
      </p>
    </li>
  );
}

/** Products the workspace runs, matched daily against the CISA KEV catalog, with FIRST EPSS scores. */
export function SoftwareInventory({ canManage, assets }: { canManage: boolean; assets: AssetItem[] }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const { version, bump } = useWorkspace();
  const list = useApi(() => api.software(), [version]);
  const action = useAction();
  const [form, setForm] = useState({ vendor: '', product: '', version: '', asset: '' });
  const domains = assets.filter((a) => a.kind === 'Domain');
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await action.run(() => api.addSoftware({ vendor: form.vendor.trim(), product: form.product.trim(),
      version: form.version.trim(), asset_id: form.asset ? Number(form.asset) : null }));
    if (result.ok) {
      notify('success', t('Product added to the software inventory.'));
      setForm({ vendor: '', product: '', version: '', asset: '' });
      bump();
    } else notify('error', t(result.error.message));
  };
  const remove = async (id: number) => {
    const result = await action.run(() => api.deleteSoftware(id));
    if (result.ok) bump();
    else notify('error', t(result.error.message));
  };
  const data = list.data;
  return (
    <ChartCard testId="software-inventory" title={t('Software inventory')}
      subtitle={t('Products you run, checked every day against the CISA Known Exploited Vulnerabilities catalog. EXILENS does not scan your systems.')}
      actions={data ? <StatusBadge label={t('{count} with known exploited vulnerabilities', { count: data.matched })}
        tone={data.matched ? 'danger' : 'success'} /> : undefined}>
      {list.error && <ErrorState message={list.error.message} onRetry={list.reload} />}
      {!data && !list.error && <LoadingState />}
      {data && (
        <div className="space-y-4">
          {canManage && (
            <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_120px_1fr_auto] lg:items-end" data-testid="software-form">
              <FormInput label={t('Vendor')} value={form.vendor} maxLength={80} required placeholder="Microsoft"
                onChange={(e) => setForm({ ...form, vendor: e.target.value })} />
              <FormInput label={t('Product')} value={form.product} maxLength={120} required placeholder="Exchange Server"
                onChange={(e) => setForm({ ...form, product: e.target.value })} />
              <FormInput label={t('Version')} value={form.version} maxLength={40}
                onChange={(e) => setForm({ ...form, version: e.target.value })} />
              <Select label={t('Runs on (optional)')} value={form.asset} onChange={(e) => setForm({ ...form, asset: e.target.value })}
                options={[{ value: '', label: t('Not specified') }, ...domains.map((a) => ({ value: String(a.id), label: a.value }))]} />
              <button type="submit" className="ex-btn-primary" disabled={action.pending || !form.vendor.trim() || !form.product.trim()}>
                <Plus className="h-4 w-4" aria-hidden="true" /> {t('Add product')}
              </button>
            </form>
          )}
          {!data.catalog_loaded && data.items.length > 0 && (
            <Notice tone="info">{t('The CISA catalog is read by the worker once a day; matches appear after its next run.')}</Notice>
          )}
          {data.items.length ? (
            <ul className="space-y-3">
              {data.items.map((item) => (
                <li key={item.id} className="rounded border border-ink-700 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-white">{item.vendor} {item.product}</span>
                    {item.version && <span className="ex-mono text-xs text-zinc-400">{item.version}</span>}
                    <StatusBadge label={item.matches.length ? t('{count} known exploited', { count: item.matches.length }) : t('No known exploited vulnerability')}
                      tone={item.matches.length ? 'danger' : 'success'} />
                    {canManage && (
                      <button type="button" className="ex-btn-ghost ml-auto p-1.5" onClick={() => remove(item.id)} disabled={action.pending}
                        aria-label={t('Remove {name}', { name: `${item.vendor} ${item.product}` })}>
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                  {item.matches.length > 0 && <ul className="mt-3 space-y-2">{item.matches.map((m) => <Match key={m.cve} match={m} />)}</ul>}
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={Package} title={t('No products in the inventory.')}
              description={t('Add the products you run, for example your VPN gateway, mail server or firewall, to be told when one has a vulnerability that attackers exploit.')} />
          )}
          <p className="text-xs text-zinc-500">{t(data.attribution)}</p>
        </div>
      )}
    </ChartCard>
  );
}
