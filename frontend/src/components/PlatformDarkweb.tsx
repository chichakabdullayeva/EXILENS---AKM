import { Play, Save } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api/endpoints';
import type { DarkwebAdmin } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { DataTable } from './DataTable';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, KeyValue, LoadingState, Notice, StatusBadge, TextArea, Toggle } from './ui';

/** Changes when any allowlisted page has been read again. */
function checkedKey(data: DarkwebAdmin | null | undefined) {
  return (data?.sources ?? []).map((row) => row.last_checked ?? '').join('|');
}

function Switch({ on, label }: { on: boolean; label: string }) {
  const { t } = useI18n();
  return <StatusBadge dot label={on ? t('On') : t(label)} tone={on ? 'success' : 'neutral'} />;
}

/** Ransomware.live (only with the owner's written approval) and the reviewed onion allowlist (read through Tor). */
export function PlatformDarkweb() {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const status = useApi(() => api.platformDarkweb(), []);
  const action = useAction();
  const [current, setCurrent] = useState<DarkwebAdmin | null>(null);
  const s = current ?? status.data;
  const [allowlist, setAllowlist] = useState<string | null>(null);
  const [key, setKey] = useState('');

  const save = async (body: Parameters<typeof api.savePlatformDarkweb>[0], done: string) => {
    const result = await action.run(() => api.savePlatformDarkweb(body));
    if (result.ok) {
      setCurrent(result.value);
      setAllowlist(null);
      setKey('');
      notify('success', t(done));
    } else notify('error', t(result.error.message));
  };
  // Tor runs only inside the worker, so "Read pages now" usually hands the reading to it: watch the table until the
  // worker has read the pages (or about two minutes have passed).
  const [watch, setWatch] = useState<{ before: string; polls: number } | null>(null);
  useEffect(() => {
    if (!watch) return undefined;
    if (checkedKey(status.data) !== watch.before) {
      setWatch(null);
      notify('success', t("The worker has read the pages. The table shows each page's status."));
      return undefined;
    }
    if (watch.polls <= 0) {
      setWatch(null);
      notify('error', t('The worker has not read the pages yet. Check that it is running; the table updates once it has.'));
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setWatch((value) => value && { ...value, polls: value.polls - 1 });
      status.reload();
    }, 15_000);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watch, status.data]);

  const run = async (source: 'ransomware_live' | 'onion_page') => {
    const before = checkedKey(s);
    const result = await action.run(() => api.runDarkweb(source));
    if (result.ok && result.value.queued) {
      notify('info', t('Sent to the worker, which runs Tor: it reads the pages within about a minute.'));
      setWatch({ before, polls: 8 });
    } else if (result.ok) notify('success', t('Collection finished: {count} new findings.', { count: result.value.new_findings ?? 0 }));
    else notify('error', t(result.error.message));
    setCurrent(null);
    status.reload();      // each page's latest status, after a success or a failure
  };

  if (status.error) return <ErrorState message={status.error.message} onRetry={status.reload} />;
  if (!s) return <LoadingState />;
  return (
    <div className="space-y-4" data-testid="platform-darkweb">
      {!s.enabled && (
        <Notice tone="warning" title={t('Dark-web collection is switched off on this server')}>
          {t('Set DARKWEB_ENABLED=true on the worker and web services to use the sources below. RansomLook keeps running either way.')}
        </Notice>
      )}
      <ChartCard title="Ransomware.live" testId="darkweb-ransomware-live"
        subtitle={t("A second ransomware leak-site tracker. Its terms forbid use in a commercial product without the owner's prior written approval, so it stays off until you record that approval.")}
        actions={<Switch on={s.ransomware_live.ready} label="Off" />}>
        <div className="space-y-4">
          <Toggle checked={s.ransomware_live.approved} disabled={action.pending}
            label={t("We have the owner's written approval to use Ransomware.live data in EXILENS")}
            onChange={(value) => save({ ransomware_live_approved: value }, 'Settings saved.')} />
          <div className="flex flex-wrap items-end gap-3">
            <FormInput className="min-w-[260px] flex-1" label={t('API key (optional, PRO)')} type="password" autoComplete="off"
              maxLength={200} value={key} onChange={(e) => setKey(e.target.value)}
              hint={s.ransomware_live.api_key.configured ? t('Saved. Leave empty to keep it.') : t('Stored encrypted. It is never shown again.')} />
            <button type="button" className="ex-btn-secondary" disabled={action.pending || !key.trim()}
              onClick={() => save({ ransomware_live_api_key: key.trim() }, 'Settings saved.')}>
              <Save className="h-4 w-4" aria-hidden="true" />{t('Save key')}</button>
            <button type="button" className="ex-btn-primary" disabled={action.pending || !s.ransomware_live.ready}
              onClick={() => run('ransomware_live')} data-testid="darkweb-run-feed">
              <Play className="h-4 w-4" aria-hidden="true" />{t('Collect now')}</button>
          </div>
          <dl>
            <KeyValue label={t('Collection interval')}>{t('{minutes} minutes', { minutes: s.interval_minutes })}</KeyValue>
          </dl>
        </div>
      </ChartCard>
      <ChartCard title={t('Reviewed onion pages')} testId="darkweb-onion"
        subtitle={t('Only these exact pages are read, through Tor, at most once per interval. Links are never followed and nothing is downloaded except the page text.')}
        actions={<Switch on={s.tor.ready} label="Off" />}>
        <div className="space-y-4">
          {!s.tor.enabled && (
            <Notice tone="info">{t('Tor is switched off. Set DARKWEB_TOR_ENABLED=true on the worker: it then starts Tor inside its own container (SOCKS on 127.0.0.1 only).')}</Notice>
          )}
          <TextArea label={t('Allowlist (one onion address per line)')} rows={6} spellCheck={false}
            placeholder={'# reviewed by … on …\nhttp://…56 characters….onion/'}
            value={allowlist ?? s.allowlist_text} onChange={(e) => setAllowlist(e.target.value)}
            hint={t('Find candidate pages manually (for example with the Ahmia search engine), review them in a safe environment, then add the exact address. v3 addresses only.')} />
          {s.rejected.length > 0 && (
            <Notice tone="warning">{s.rejected.map((r) => `${r.line}: ${t(r.reason)}`).join(' · ')}</Notice>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="ex-btn-primary" disabled={action.pending || allowlist === null}
              onClick={() => save({ allowlist: allowlist ?? '' }, 'Allowlist saved.')}>
              <Save className="h-4 w-4" aria-hidden="true" />{t('Save allowlist')}</button>
            <button type="button" className="ex-btn-secondary" disabled={action.pending || !s.tor.ready || watch !== null}
              onClick={() => run('onion_page')} data-testid="darkweb-run-onion">
              <Play className="h-4 w-4" aria-hidden="true" />{t('Read pages now')}</button>
            {watch && <span className="self-center text-sm text-zinc-400" role="status">{t('Waiting for the worker…')}</span>}
          </div>
          <DataTable caption={t('Reviewed onion pages')} rows={s.sources} rowKey={(row) => row.url}
            columns={[
              { key: 'url', header: t('Address'), render: (row) => <span className="ex-mono block max-w-[320px] truncate" title={row.url}>{row.url}</span> },
              { key: 'status', header: t('Status'), render: (row) => row.status
                ? <StatusBadge dot label={row.status === 'OK' ? t('Read') : t('Failed')} tone={row.status === 'OK' ? 'success' : 'danger'} />
                : <StatusBadge label={t('Not read yet')} /> },
              { key: 'detail', header: t('Details'), hideBelow: 'md', render: (row) => (
                <span className="block max-w-[260px] truncate text-zinc-400" title={row.error || row.title || ''}>{row.error ? t(row.error) : row.title || '—'}</span>) },
              { key: 'checked', header: t('Last read'), hideBelow: 'lg', render: (row) => (
                <span className="ex-mono text-zinc-400">{row.last_success ? formatDate(row.last_success) : '—'}</span>) },
            ]} />
          <dl><KeyValue label={t('Tor proxy')}><span className="ex-mono">{s.tor.proxy}</span></KeyValue></dl>
        </div>
      </ChartCard>
    </div>
  );
}
