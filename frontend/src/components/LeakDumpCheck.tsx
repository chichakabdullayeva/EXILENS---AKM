import { FileUp, Loader2, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { LeakDumpResult } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';
import { batches, MAX_MATCHED_LINES, scanDumpFile, scanText, uploadId } from '../lib/leakDump';
import { asChunks, type Extracted, extractText, fileKind, OcrError } from '../lib/ocr';
import { useWorkspace } from '../state/WorkspaceProvider';
import { ChartCard, FormInput, Notice, Select } from './ui';
import { useToast } from './Toast';

export const KIND_LABELS: Record<string, string> = {
  credential_pair: 'Email and password pairs',
  registered_secret: 'Registered secrets',
  email: 'Email addresses',
  username: 'Usernames',
  credential_marker: 'Credential keywords',
  document_marker: 'Document markers',
  document_fragment: 'Registered document fragments',
  domain: 'Domain mentions',
  lookalike: 'Look-alike domains',
  ip: 'Registered IP addresses',
  project: 'Project references',
  brand: 'Brand mentions',
  brand_variant: 'Brand variants (other script, spacing or look-alike letters)',
  document_similar: 'Similar copies of registered documents',
  document_partial: 'Passages of registered documents',
  cloud_tenant: 'Cloud tenants',
};

type Stage = { step: 'idle' } | { step: 'reading'; percent: number } | { step: 'recognising'; percent: number }
  | { step: 'sending'; done: number; total: number };

export function LeakDumpCheck({ domains }: { domains: { id: number; value: string }[] }) {
  const { t, formatNumber } = useI18n();
  const { notify } = useToast();
  const { bump } = useWorkspace();
  const [file, setFile] = useState<File | null>(null);
  const [label, setLabel] = useState('');
  const [visibility, setVisibility] = useState<'public' | 'unknown'>('public');
  const [stage, setStage] = useState<Stage>({ step: 'idle' });
  const [result, setResult] = useState<(LeakDumpResult & { total: number; truncated: boolean }) | null>(null);
  const [nothing, setNothing] = useState<number | null>(null);
  const [ocr, setOcr] = useState<Extracted | null>(null);
  const busy = stage.step !== 'idle';

  const choose = (chosen: File | undefined) => {
    setFile(chosen ?? null);
    setResult(null);
    setNothing(null);
    setOcr(null);
    if (chosen) setLabel(chosen.name.replace(/\.gz$/i, '').replace(/\.[^.]+$/, '').slice(0, 120));
  };

  const run = async () => {
    if (!file) return;
    setResult(null);
    setNothing(null);
    setOcr(null);
    try {
      const kind = await fileKind(file);
      const names = domains.map((d) => d.value);
      let scan;
      if (kind === 'text') {
        setStage({ step: 'reading', percent: 0 });
        scan = await scanDumpFile(file, names,
          (fraction) => setStage({ step: 'reading', percent: Math.min(100, Math.round(fraction * 100)) }));
      } else {
        // Screenshots and scanned PDFs: the text is recognised here, then filtered like any dump.
        setStage({ step: 'recognising', percent: 0 });
        const extracted = await extractText(file, kind,
          { onProgress: (fraction) => setStage({ step: 'recognising', percent: Math.min(100, Math.round(fraction * 100)) }) });
        setOcr(extracted);
        scan = await scanText(asChunks(extracted.text), names);
      }
      if (!scan.lines.length) {
        setNothing(scan.totalLines);
        return;
      }
      const id = await uploadId(scan.lines);
      const parts = batches(scan.lines);
      let total: LeakDumpResult | null = null;
      for (const [index, lines] of parts.entries()) {
        setStage({ step: 'sending', done: index, total: parts.length });
        const name = (label.trim() || file.name).slice(0, kind === 'text' ? 120 : 114);
        const value = await api.checkLeakDump(id, kind === 'text' ? name : `${name} (OCR)`, visibility, lines);
        total = total ? {
          received: total.received + value.received,
          matched: total.matched + value.matched,
          ignored: total.ignored + value.ignored,
          new_findings: total.new_findings + value.new_findings,
          domains: value.domains.map((d) => {
            const before = total!.domains.find((x) => x.domain === d.domain);
            return { domain: d.domain, lines: d.lines + (before?.lines ?? 0), new_findings: d.new_findings + (before?.new_findings ?? 0) };
          }),
          kinds: value.kinds, // the server reports totals for this dump, so the last answer is complete
        } : value;
      }
      setResult({ ...total!, total: scan.totalLines, truncated: scan.truncated });
      notify('success', t('Check complete. New findings: {count}.', { count: total!.new_findings }));
      bump();
    } catch (error) {
      notify('error', t(error instanceof OcrError ? error.message : (error as Error).message));
    } finally {
      setStage({ step: 'idle' });
    }
  };

  const progress = stage.step === 'reading'
    ? t('Reading the file on this device… {percent}%', { percent: stage.percent })
    : stage.step === 'recognising' ? t('Recognising text on this device… {percent}%', { percent: stage.percent })
    : stage.step === 'sending' ? t('Checking matching lines… {done}/{total}', { done: stage.done + 1, total: stage.total }) : null;

  return (
    <ChartCard testId="leak-dump" title={t('Check a leak dump')}
      subtitle={t('Choose a dump file found on a forum, Telegram or a paste site. It is read on this device: only lines that mention your verified domains are sent, and only masked findings are kept.')}>
      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_260px] lg:items-end">
        <div>
          <span className="mb-1.5 block text-xs font-medium text-zinc-300">{t('Dump file')}</span>
          <label className={`ex-btn-secondary h-[42px] w-full cursor-pointer justify-start ${busy ? 'pointer-events-none opacity-60' : ''}`}>
            <FileUp className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span className="truncate">{file ? file.name : t('Choose a file (text, .gz, PDF or image)')}</span>
            <input type="file" className="sr-only" data-testid="leak-dump-file" disabled={busy}
              accept=".txt,.csv,.tsv,.sql,.json,.log,.gz,.pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,text/plain,text/csv,application/json,application/gzip,application/pdf,image/*"
              onChange={(e) => choose(e.target.files?.[0])} />
          </label>
        </div>
        <FormInput label={t('Name of this dump')} value={label} maxLength={120} disabled={busy}
          onChange={(e) => setLabel(e.target.value)} placeholder={t('For example: forum post, 12 March')} />
        <Select label={t('Where was it found?')} value={visibility} disabled={busy}
          onChange={(e) => setVisibility(e.target.value as 'public' | 'unknown')}
          options={[
            { value: 'public', label: t('Publicly available') },
            { value: 'unknown', label: t('Received privately or unknown') },
          ]} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" className="ex-btn-primary" onClick={run} disabled={busy || !file} data-testid="leak-dump-run">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <ShieldAlert className="h-4 w-4" aria-hidden="true" />}
          {t('Check dump')}
        </button>
        {progress && <span className="text-sm text-zinc-400" role="status">{progress}</span>}
      </div>

      {ocr && (
        <div className="mt-4" data-testid="leak-dump-ocr">
          <Notice tone={ocr.skippedPages || (ocr.confidence !== null && ocr.confidence < 60) ? 'warning' : undefined}>
            {t('Text read from {pages} page(s); {ocr} recognised from images.', { pages: ocr.pages, ocr: ocr.ocrPages })}
            {ocr.confidence !== null && <> {t('Recognition confidence: {percent}%.', { percent: Math.round(ocr.confidence) })}</>}
            {ocr.skippedPages > 0 && <> {t('{count} page(s) were over the limits and were not read.', { count: ocr.skippedPages })}</>}
            {ocr.confidence !== null && ocr.confidence < 60 && <> {t('Low confidence: review the findings, some characters may be misread.')}</>}
          </Notice>
        </div>
      )}
      {nothing !== null && (
        <div className="mt-4"><Notice>{t('None of the {total} lines mention your verified domains. Nothing was sent.', { total: formatNumber(nothing) })}</Notice></div>
      )}
      {result && (
        <div className="mt-5 space-y-4" data-testid="leak-dump-result">
          {result.truncated && (
            <Notice tone="warning">{t('Only the first {count} matching lines were checked. Split the file to check the rest.', { count: formatNumber(MAX_MATCHED_LINES) })}</Notice>
          )}
          <dl className="grid gap-3 sm:grid-cols-3">
            {[
              [t('Lines in the file'), result.total],
              [t('Lines that mention your domains'), result.matched],
              [t('New findings'), result.new_findings],
            ].map(([name, value]) => (
              <div key={String(name)} className="rounded border border-ink-700 bg-[var(--ex-th)] px-4 py-3">
                <dt className="text-xs text-zinc-400">{name}</dt>
                <dd className="ex-mono mt-1 text-xl text-white">{formatNumber(Number(value))}</dd>
              </div>
            ))}
          </dl>
          {Object.keys(result.kinds).length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-medium text-zinc-200">{t('Found in this dump')}</h3>
              <ul className="flex flex-wrap gap-2">
                {Object.entries(result.kinds).sort((a, b) => b[1] - a[1]).map(([kind, count]) => (
                  <li key={kind} className={`rounded-md border px-2.5 py-1 text-xs ${kind === 'credential_pair' || kind === 'registered_secret'
                    ? 'border-crimson-500/40 bg-crimson-500/10 text-crimson-400' : 'border-ink-700 bg-[var(--ex-th)] text-zinc-300'}`}>
                    {t(KIND_LABELS[kind] ?? kind)}: <span className="ex-mono">{formatNumber(count)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="text-xs text-zinc-400">
            {result.domains.filter((d) => d.lines).map((d) => `${d.domain}: ${formatNumber(d.lines)}`).join(' · ')}
            {' '}{t('Passwords are never stored. Findings appear in Findings with masked values.')}
          </p>
        </div>
      )}
    </ChartCard>
  );
}
