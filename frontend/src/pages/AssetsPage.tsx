import { Check, Copy, FileLock, FileStack, Globe, Plus, RefreshCw, Trash2, Upload } from 'lucide-react';
import { AssetGraph } from '../components/AssetGraph';
import { SoftwareInventory } from '../components/SoftwareInventory';
import { BulkImport } from '../components/BulkImport';
import { DocumentFingerprint } from '../components/DocumentFingerprint';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { AssetItem, PriorityChange } from '../api/types';
import { DataTable } from '../components/DataTable';
import { ConfirmationDialog, Drawer, Modal } from '../components/Modal';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, FormInput, KeyValue, LoadingState, Notice, PageHeader, Select, SeverityBadge,
  StatusBadge, TextArea,
} from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

function CopyValue({ value }: { value: string }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  return (
    <button type="button" className="ex-btn-ghost p-1.5" aria-label={t('Copy')}
      onClick={() => navigator.clipboard?.writeText(value).then(() => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      })}>
      {copied ? <Check className="h-4 w-4 text-emerald-400" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
    </button>
  );
}

function AssetDrawer({ id, canManage, priorities, onClose, onChanged }: {
  id: number; canManage: boolean; priorities: string[]; onClose: () => void; onChanged: () => void;
}) {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const navigate = useNavigate();
  const detail = useApi(() => api.asset(id), [id]);
  const action = useAction();
  const [priority, setPriority] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const asset = detail.data?.asset;
  const remove = async () => {
    const result = await action.run(() => api.deleteAsset(id));
    setDeleting(false);
    if (result.ok) {
      notify('success', t('Asset deleted.'));
      onChanged();
      onClose();
    } else notify('error', t(result.error.message));
  };
  const verify = async () => {
    const result = await action.run(() => api.verifyDomain(id));
    if (result.ok) {
      notify('success', t('Domain ownership verified.'));
      detail.reload();
      onChanged();
    } else notify('error', t(result.error.message));
  };
  const savePriority = async () => {
    if (!priority) return;
    const result = await action.run(() => api.setPriority(id, priority));
    if (result.ok) {
      notify('success', t('Priority updated.'));
      detail.reload();
      onChanged();
    } else notify('error', t(result.error.message));
  };
  return (
    <Drawer open onClose={onClose} title={asset ? `${t(asset.kind)} · ${asset.value}` : t('Asset')}>
      {detail.error && <ErrorState message={detail.error.message} onRetry={detail.reload} />}
      {!asset && !detail.error && <LoadingState />}
      {asset && (
        <div className="space-y-4" data-testid="asset-detail">
          <dl className="grid grid-cols-2 gap-4">
            <KeyValue label={t('Asset ID')}>#{asset.id}</KeyValue>
            <KeyValue label={t('Asset type')}>{t(asset.kind)}</KeyValue>
            <KeyValue label={t('Value')}><span className="ex-mono break-all">{asset.value}</span></KeyValue>
            <KeyValue label={t('Business priority')}>{t(asset.priority)}</KeyValue>
            {asset.kind === 'Canary email' && <KeyValue label={t('Given to')}>{asset.given_to ?? '—'}</KeyValue>}
            {asset.kind === 'Domain' && (
              <KeyValue label={t('Status')}>
                <StatusBadge label={asset.verified ? 'Verified' : 'Awaiting DNS verification'} tone={asset.verified ? 'success' : 'warning'} />
                {asset.verified_at && <span className="ml-2 text-xs text-zinc-400">{formatDate(asset.verified_at)}</span>}
              </KeyValue>
            )}
          </dl>
          {asset.dns_record && (
            <section className="rounded border border-amber-500/30 bg-amber-500/5 p-4" data-testid="dns-instructions">
              <h3 className="text-sm font-semibold text-white">{t('Publish this DNS TXT record, then verify.')}</h3>
              <dl className="mt-3 space-y-2 text-sm">
                {[[t('Name'), asset.dns_record.name], [t('Type'), 'TXT'], [t('Value'), asset.dns_record.value]].map(([label, value]) => (
                  <div key={label} className="flex items-center gap-2">
                    <dt className="w-16 shrink-0 text-xs text-zinc-400">{label}</dt>
                    <dd className="ex-mono min-w-0 flex-1 break-all text-zinc-100">{value}</dd>
                    <CopyValue value={value} />
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-xs text-zinc-400">{t('DNS changes can take time to propagate. Verification checks the live record; it never succeeds without it.')}</p>
              <button type="button" className="ex-btn-primary mt-3" onClick={verify} disabled={action.pending} data-testid="verify-dns">
                <RefreshCw className={`h-4 w-4 ${action.pending ? 'animate-spin' : ''}`} aria-hidden="true" /> {t('Verify DNS')}
              </button>
            </section>
          )}
          {canManage && (
            <section className="flex flex-wrap items-end gap-3">
              <Select className="w-72" label={t('Priority')} value={priority ?? asset.priority} onChange={(e) => setPriority(e.target.value)}
                hint={t('Medium and above send alerts; Low only records findings.')}
                options={priorities.map((p) => ({ value: p, label: t(p) }))} />
              <button type="button" className="ex-btn-secondary" onClick={savePriority}
                disabled={action.pending || !priority || priority === asset.priority}>{t('Update priority')}</button>
            </section>
          )}
          <section>
            <h3 className="mb-2 text-sm font-semibold text-white">{t('Associated findings')}</h3>
            {detail.data!.findings.length ? (
              <ul className="divide-y divide-ink-700">
                {detail.data!.findings.map((row) => (
                  <li key={row.id}>
                    <button type="button" className="flex w-full items-center gap-3 py-2 text-left hover:bg-[var(--ex-row-hover)]"
                      onClick={() => navigate(`/findings?id=${row.id}`)}>
                      <span className="ex-mono w-10 text-zinc-400">#{row.id}</span>
                      <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200">{row.indicator}</span>
                      <SeverityBadge risk={row.risk} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-zinc-400">{t('No findings for this asset.')}</p>}
          </section>
          {canManage && (
            <section className="border-t border-ink-700 pt-4">
              <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-sm text-crimson-400" onClick={() => setDeleting(true)}
                disabled={action.pending} data-testid="delete-asset">
                <Trash2 className="h-4 w-4" aria-hidden="true" /> {t('Delete asset')}
              </button>
            </section>
          )}
        </div>
      )}
      <ConfirmationDialog open={deleting} title={t('Delete asset')} danger pending={action.pending}
        message={t('{value} and its {count} findings will be permanently deleted, with their evidence, reviews and alerts. A domain must be verified again before it is monitored. This cannot be undone.',
          { value: asset?.value ?? '', count: asset?.findings ?? 0 })}
        confirmLabel={t('Delete asset')} onConfirm={remove} onCancel={() => setDeleting(false)} />
    </Drawer>
  );
}

function AddAsset({ open, kinds, priorities, onClose, onSaved }: {
  open: boolean; kinds: string[]; priorities: string[]; onClose: () => void; onSaved: (id: number) => void;
}) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [kind, setKind] = useState('Domain');
  const [value, setValue] = useState('');
  const [priority, setPriority] = useState('Medium');
  const [givenTo, setGivenTo] = useState('');
  const [error, setError] = useState<string | null>(null);
  const canary = kind === 'Canary email';
  const chooseKind = (next: string) => {
    setKind(next);
    // A canary address is proof of a leak by one known party: alert at the highest priority by default.
    if (next === 'Canary email') setPriority('Critical');
  };
  const submit = async () => {
    setError(null);
    const result = await action.run(() => api.createAsset(kind, value.trim(), priority, canary ? givenTo.trim() : undefined));
    if (result.ok) {
      notify('success', t('Asset saved.'));
      setValue('');
      setGivenTo('');
      onSaved(result.value.id);
    } else setError(t(result.error.message));
  };
  return (
    <Modal open={open} onClose={onClose} title={t('Add an asset')} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="ex-btn-primary" onClick={submit}
          disabled={action.pending || !value.trim() || (canary && !givenTo.trim())} data-testid="save-asset">{t('Save asset')}</button>
      </>}>
      <div className="space-y-4">
        <Select label={t('Asset type')} value={kind} onChange={(e) => chooseKind(e.target.value)} options={kinds.map((k) => ({ value: k, label: t(k) }))}
          data-testid="asset-kind" />
        <FormInput label={t('Value (use only a label for key identifiers)')} value={value} maxLength={254}
          onChange={(e) => setValue(e.target.value)} error={error} data-testid="asset-value"
          placeholder={kind === 'Domain' ? 'company.example' : canary ? 'crm-vendor@company.example' : undefined} />
        {canary && (
          <>
            <FormInput label={t('Given to')} value={givenTo} maxLength={120} onChange={(e) => setGivenTo(e.target.value)}
              placeholder={t('For example: CRM vendor, payroll provider')} data-testid="canary-given-to" />
            <p className="text-xs text-zinc-400">{t('A canary is an address you create for one vendor or system only. If it ever appears in a leak, EXILENS knows exactly who leaked it. Use an address on one of your registered domains.')}</p>
          </>
        )}
        <Select label={t('Business priority')} value={priority} onChange={(e) => setPriority(e.target.value)}
          hint={t('Medium and above send alerts; Low only records findings.')}
          options={priorities.map((p) => ({ value: p, label: t(p) }))} />
        {kind === 'Domain' && <p className="text-xs text-zinc-400">{t('After saving, publish the DNS TXT record shown for the domain and verify it to unlock live sources.')}</p>}
      </div>
    </Modal>
  );
}

function PriorityImport({ open, onClose, onApplied }: { open: boolean; onClose: () => void; onApplied: () => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [csv, setCsv] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [changes, setChanges] = useState<PriorityChange[] | null>(null);
  const form = () => {
    const data = new FormData();
    if (file) data.append('file', file);
    else data.append('csv', csv);
    return data;
  };
  const preview = async () => {
    const result = await action.run(() => api.previewPriorities(form()));
    if (result.ok) setChanges(result.value.changes);
    else notify('error', t(result.error.message));
  };
  const apply = async () => {
    const result = await action.run(() => api.applyPriorities(form()));
    if (result.ok) {
      notify('success', t('{count} asset priorities updated.', { count: result.value.updated }));
      setChanges(null);
      onApplied();
      onClose();
    } else notify('error', t(result.error.message));
  };
  return (
    <Modal wide open={open} onClose={onClose} title={t('Bulk priority update')} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={preview} disabled={action.pending || (!csv.trim() && !file)}>{t('Preview')}</button>
        <button type="button" className="ex-btn-primary" onClick={apply} disabled={action.pending || !changes?.length}>{t('Apply priority changes')}</button>
      </>}>
      <p className="mb-4 text-sm text-zinc-400">{t("Upload a CSV with the header asset_id,priority, or a text PDF with lines such as 'Asset ID 12: Critical'. Review the preview before applying.")}</p>
      <TextArea label={t('Paste priority CSV')} value={csv} placeholder={'asset_id,priority\n12,High'} maxLength={64000}
        onChange={(e) => { setCsv(e.target.value); setChanges(null); }} disabled={Boolean(file)} />
      <label className="mt-4 flex items-center gap-3 text-sm text-zinc-300">
        <Upload className="h-4 w-4" aria-hidden="true" />
        <span>{t('Policy file')}</span>
        <input type="file" accept=".csv,.pdf" className="text-xs" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setChanges(null); }} />
      </label>
      {changes && (changes.length ? (
        <div className="mt-4">
          <DataTable caption={t('Preview')} rows={changes} rowKey={(c) => c.id} columns={[
            { key: 'id', header: 'ID', render: (c) => `#${c.id}` },
            { key: 'value', header: t('Value'), render: (c) => <span className="ex-mono">{c.value}</span> },
            { key: 'current', header: t('Current'), render: (c) => t(c.current) },
            { key: 'new', header: t('New'), render: (c) => <span className="text-white">{t(c.new)}</span> },
          ]} />
        </div>
      ) : <p className="mt-4 text-sm text-zinc-400">{t('Priorities are up to date.')}</p>)}
    </Modal>
  );
}

export default function AssetsPage() {
  const { t } = useI18n();
  const { version, bump } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [bulk, setBulk] = useState(false);
  const [registering, setRegistering] = useState(false);
  const list = useApi(() => api.assets(), [version]);
  const selected = Number(params.get('id')) || null;
  const data = list.data;
  const domains = data?.items.filter((a) => a.kind === 'Domain') ?? [];
  const verified = domains.filter((a) => a.verified).length;

  return (
    <div data-testid="page-assets">
      <PageHeader title={t('Asset registry')} subtitle={t('Register a domain and verify its DNS ownership before checking live sources.')}
        actions={data?.can_manage && <>
          <button type="button" className="ex-btn-secondary" onClick={() => setImporting(true)} disabled={!data.items.length}>
            <Upload className="h-4 w-4" aria-hidden="true" /> {t('Bulk priority update')}
          </button>
          <button type="button" className="ex-btn-secondary" onClick={() => setRegistering(true)} data-testid="register-document">
            <FileLock className="h-4 w-4" aria-hidden="true" /> {t('Register a document')}
          </button>
          <button type="button" className="ex-btn-secondary" onClick={() => setBulk(true)} data-testid="import-assets">
            <FileStack className="h-4 w-4" aria-hidden="true" /> {t('Import assets')}
          </button>
          <button type="button" className="ex-btn-primary" onClick={() => setAdding(true)} data-testid="add-asset">
            <Plus className="h-4 w-4" aria-hidden="true" /> {t('Add an asset')}
          </button>
        </>} />
      {data && !data.can_manage && (
        <div className="mb-5"><Notice tone="info">{t('Analyst access: you can review assets. Owners register assets, verify domains and change priorities.')}</Notice></div>
      )}
      {list.error && <div className="ex-card"><ErrorState message={list.error.message} onRetry={list.reload} /></div>}
      {!data && !list.error && <LoadingState />}
      {data && (
        <ChartCard title={t('{count} assets', { count: data.items.length })}
          actions={domains.length ? <StatusBadge label={t('{verified} of {total} verified', { verified, total: domains.length })}
            tone={verified === domains.length ? 'success' : 'warning'} /> : undefined}>
          <DataTable testId="assets-table" caption={t('Asset registry')} rows={data.items} rowKey={(a) => a.id}
            onRowClick={(a) => setParams({ id: String(a.id) })}
            empty={<EmptyState icon={Globe} title={t('No assets registered in this workspace.')}
              description={t('Owners can add a domain above, publish the DNS TXT record and verify it to unlock live sources.')} />}
            columns={[
              { key: 'id', header: 'ID', render: (a: AssetItem) => <span className="ex-mono text-zinc-400">#{a.id}</span> },
              { key: 'kind', header: t('Type'), render: (a: AssetItem) => t(a.kind) },
              { key: 'value', header: t('Value'), render: (a: AssetItem) => <span className="ex-mono block max-w-[320px] truncate" title={a.value}>{a.value}</span> },
              { key: 'priority', header: t('Priority'), render: (a: AssetItem) => t(a.priority) },
              { key: 'status', header: t('Status'), render: (a: AssetItem) => a.kind === 'Domain'
                ? <StatusBadge label={a.verified ? 'Verified' : 'Awaiting DNS verification'} tone={a.verified ? 'success' : 'warning'} />
                : <span className="text-zinc-400">—</span> },
              { key: 'findings', header: t('Findings'), hideBelow: 'sm', render: (a: AssetItem) => <span className="tabular-nums">{a.findings}</span> },
            ]} />
        </ChartCard>
      )}
      {data && data.items.length > 0 && <div className="mt-5"><AssetGraph canManage={data.can_manage} /></div>}
      {data && <div className="mt-5"><SoftwareInventory canManage={data.can_manage} assets={data.items} /></div>}
      {data && (
        <>
          <AddAsset open={adding} kinds={data.kinds} priorities={data.priorities} onClose={() => setAdding(false)}
            onSaved={(id) => { setAdding(false); bump(); setParams({ id: String(id) }); }} />
          <PriorityImport open={importing} onClose={() => setImporting(false)} onApplied={bump} />
          <BulkImport open={bulk} onClose={() => setBulk(false)} onImported={bump} priorities={data.priorities} />
          <DocumentFingerprint open={registering} onClose={() => setRegistering(false)} onSaved={bump} priorities={data.priorities} />
          {selected && <AssetDrawer id={selected} canManage={data.can_manage} priorities={data.priorities}
            onClose={() => setParams({})} onChanged={bump} />}
        </>
      )}
    </div>
  );
}
