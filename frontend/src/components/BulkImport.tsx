import { Download, FileUp, Loader2 } from 'lucide-react';
import { useState } from 'react';
import { api, type BulkBody } from '../api/endpoints';
import type { BulkResult, BulkRow, BulkStatus, Tone } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';
import { hashSecretLines, type SecretLine } from '../lib/crypto';
import { DataTable } from './DataTable';
import { Modal } from './Modal';
import { useToast } from './Toast';
import { Notice, Select, StatusBadge, Tabs } from './ui';

const STATUS_TONE: Record<BulkStatus, Tone> = {
  new: 'info', created: 'success', exists: 'neutral', duplicate: 'neutral', invalid: 'danger',
};
const STATUS_LABEL: Record<BulkStatus, string> = {
  new: 'Will be added', created: 'Added', exists: 'Already registered', duplicate: 'Duplicate in list', invalid: 'Invalid',
};
const TEMPLATE = 'type,value,priority\nDomain,example.com,Critical\nEmail,security@example.com,High\nIP,203.0.113.10,Medium\nRepository,example-org/website,Medium\nBrand,Example Corp,Medium\n';
const MAX_FILE_BYTES = 64_000;

function downloadTemplate() {
  const url = URL.createObjectURL(new Blob([TEMPLATE], { type: 'text/csv' }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = 'exilens-assets-template.csv';
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Owner tool: import many assets from a list or CSV, or register secret fingerprints hashed in the browser. */
export function BulkImport({ open, onClose, onImported, priorities }: {
  open: boolean; onClose: () => void; onImported: () => void; priorities: string[];
}) {
  const { t } = useI18n();
  const { notify } = useToast();
  const [tab, setTab] = useState<'list' | 'secrets'>('list');
  const [text, setText] = useState('');
  const [secrets, setSecrets] = useState('');
  const [hashed, setHashed] = useState<SecretLine[] | null>(null);
  const [priority, setPriority] = useState('High');
  const [kind, setKind] = useState<'Secret SHA-256' | 'Document SHA-256'>('Secret SHA-256');
  const [result, setResult] = useState<BulkResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const reset = () => {
    setResult(null);
    setError(null);
  };

  const body = async (): Promise<BulkBody> => {
    if (tab === 'list') return { text, default_priority: priority };
    const lines = hashed ?? await hashSecretLines(secrets);
    setHashed(lines);
    return { items: lines.map((line) => ({ kind, value: line.digest })), default_priority: priority };
  };

  const run = async (apply: boolean) => {
    setPending(true);
    setError(null);
    try {
      const payload = await body();
      const response = apply ? await api.bulkApply(payload) : await api.bulkPreview(payload);
      setResult(response);
      if (apply) {
        notify('success', t('{count} assets added.', { count: response.counts.created }));
        onImported();
        if (tab === 'secrets') setSecrets('');
      }
    } catch (err) {
      setError(t((err as Error).message));
    } finally {
      setPending(false);
    }
  };

  const readFile = (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      setError(t('Upload a CSV file of up to 64 KB.'));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      setText(String(reader.result ?? ''));
      reset();
    };
    reader.readAsText(file);
  };

  const label = (row: BulkRow) => {
    if (tab === 'secrets' && hashed) {
      const source = hashed[row.line - 1];
      return source ? `${source.preview} → ${row.display}` : row.display;
    }
    return row.display;
  };
  const unmatchable = hashed?.filter((line) => !line.matchable).length ?? 0;
  const canApply = Boolean(result && result.counts.new > 0) && !pending;

  return (
    <Modal wide open={open} onClose={onClose} title={t('Import assets')} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={() => run(false)}
          disabled={pending || (tab === 'list' ? !text.trim() : !secrets.trim())} data-testid="bulk-preview">
          {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Preview')}
        </button>
        <button type="button" className="ex-btn-primary" onClick={() => run(true)} disabled={!canApply} data-testid="bulk-apply">
          {t('Add {count} assets', { count: result?.counts.new ?? 0 })}
        </button>
      </>}>
      <Tabs active={tab} onChange={(next) => { setTab(next); reset(); }} tabs={[
        { id: 'list', label: t('List or CSV file') }, { id: 'secrets', label: t('Secret fingerprints') },
      ]} />
      <div className="space-y-4">
        {tab === 'list' ? (
          <>
            <p className="text-sm text-zinc-300">
              {t('One asset per line. The type is detected automatically for domains, emails, IPs, ASNs, repositories and SHA-256 hashes; for other types write it first, e.g. Brand,Acme. A CSV with the header type,value,priority also works (save Excel files as CSV).')}
            </p>
            <textarea className="ex-input min-h-[160px] font-mono text-xs" value={text} maxLength={64000} data-testid="bulk-text"
              placeholder={'example.com\nsecurity@example.com\n203.0.113.10\nexample-org/website\nBrand,Example Corp'}
              onChange={(e) => { setText(e.target.value); reset(); }} aria-label={t('Assets to import')} />
            <div className="flex flex-wrap items-center gap-3">
              <label className="ex-btn-secondary cursor-pointer">
                <FileUp className="h-4 w-4" aria-hidden="true" /> {t('Choose a CSV or text file')}
                <input type="file" accept=".csv,.txt,text/csv,text/plain" className="sr-only"
                  onChange={(e) => readFile(e.target.files?.[0])} data-testid="bulk-file" />
              </label>
              <button type="button" className="ex-btn-ghost" onClick={downloadTemplate}>
                <Download className="h-4 w-4" aria-hidden="true" /> {t('Download CSV template')}
              </button>
            </div>
          </>
        ) : (
          <>
            <Notice tone="info" title={t('Secrets never leave your browser')}>
              {t('Each line is hashed with SHA-256 on this device; only the hash is sent. A finding is raised when the same value appears in a monitored source after api_key=, access_token=, password= or secret=.')}
            </Notice>
            <Select label={t('Fingerprint type')} value={kind} onChange={(e) => { setKind(e.target.value as typeof kind); setHashed(null); reset(); }}
              options={[{ value: 'Secret SHA-256', label: t('Secret SHA-256') }, { value: 'Document SHA-256', label: t('Document SHA-256') }]} />
            <textarea className="ex-input min-h-[140px] font-mono text-xs" value={secrets} autoComplete="off" spellCheck={false}
              onChange={(e) => { setSecrets(e.target.value); setHashed(null); reset(); }} data-testid="bulk-secrets"
              aria-label={t('Secrets, one per line')} placeholder={t('One API key, token or password per line')} />
            {unmatchable > 0 && kind === 'Secret SHA-256' && (
              <Notice tone="warning">{t('{count} lines contain characters or a length the detector cannot match (8–256 characters: letters, digits and _ . / + = -).', { count: unmatchable })}</Notice>
            )}
          </>
        )}
        <Select className="w-56" label={t('Default priority')} value={priority} onChange={(e) => { setPriority(e.target.value); reset(); }}
          options={priorities.map((p) => ({ value: p, label: t(p) }))} />
        {error && <Notice tone="danger">{error}</Notice>}
        {result && (
          <div data-testid="bulk-result">
            <p className="mb-3 flex flex-wrap gap-2 text-xs">
              {(['new', 'created', 'exists', 'duplicate', 'invalid'] as BulkStatus[]).filter((s) => result.counts[s]).map((s) => (
                <StatusBadge key={s} label={`${t(STATUS_LABEL[s])}: ${result.counts[s]}`} tone={STATUS_TONE[s]} />
              ))}
            </p>
            <div className="max-h-72 overflow-y-auto">
              <DataTable caption={t('Import preview')} rows={result.rows} rowKey={(row) => `${row.line}-${row.value}`} columns={[
                { key: 'line', header: '#', render: (row) => <span className="text-zinc-400">{row.line}</span> },
                { key: 'kind', header: t('Type'), render: (row) => (row.kind ? t(row.kind) : '—') },
                { key: 'value', header: t('Value'), render: (row) => <span className="ex-mono block max-w-[280px] truncate" title={label(row)}>{label(row)}</span> },
                { key: 'priority', header: t('Priority'), hideBelow: 'sm', render: (row) => (row.priority ? t(row.priority) : '—') },
                { key: 'status', header: t('Status'), render: (row) => (
                  <span className="flex flex-col items-start gap-0.5">
                    <StatusBadge label={STATUS_LABEL[row.status]} tone={STATUS_TONE[row.status]} />
                    {row.message && <span className="text-xs text-crimson-300">{t(row.message)}</span>}
                  </span>) },
              ]} />
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

