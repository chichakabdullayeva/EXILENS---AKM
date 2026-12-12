import { CalendarClock, Copy, Send, Trash2, Webhook } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { WeeklyReportState } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { ConfirmationDialog } from './Modal';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, KeyValue, LoadingState, Notice, StatusBadge, Toggle } from './ui';

const STATUS_TONES = { Sent: 'success', Partial: 'warning', Failed: 'danger' } as const;

/** Owner-only webhook. "Sent" is shown only after the endpoint answered 2xx; the URL is never shown again. */
export function WebhookSettings() {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const { bump } = useWorkspace();
  const status = useApi(() => api.webhook(), []);
  const action = useAction();
  const [url, setUrl] = useState('');
  const [secret, setSecret] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const s = status.data;

  const after = () => { status.reload(); bump(); };
  const save = async () => {
    const result = await action.run(() => api.saveWebhook(url.trim()));
    if (result.ok) {
      setUrl('');
      setSecret(result.value.signing_secret ?? null);
      notify('success', t('Webhook saved. Send a test to check it.'));
    } else notify('error', t(result.error.message));
    after();
  };
  const test = async () => {
    const result = await action.run(() => api.testWebhook());
    if (result.ok) notify('success', t('The webhook accepted the test message.'));
    else notify('error', t(result.error.message));
    after();
  };
  const toggle = async (enabled: boolean) => {
    const result = await action.run(() => api.toggleWebhook(enabled));
    if (!result.ok) notify('error', t(result.error.message));
    after();
  };
  const remove = async () => {
    const result = await action.run(() => api.removeWebhook());
    setConfirm(false);
    setSecret(null);
    if (result.ok) notify('success', t('Webhook removed.'));
    else notify('error', t(result.error.message));
    after();
  };
  const copy = async () => {
    if (!secret) return;
    await navigator.clipboard?.writeText(secret).catch(() => undefined);
    notify('info', t('Signing secret copied.'));
  };

  const badge = !s?.configured ? ['Not configured', 'neutral'] as const
    : !s.enabled ? ['Paused', 'warning'] as const
      : s.last_status ? [s.last_status, STATUS_TONES[s.last_status]] as const : ['Configured', 'info'] as const;

  return (
    <ChartCard title={t('Webhook')} testId="webhook-settings"
      subtitle={t('Send masked alerts and the weekly report to Slack, Discord, a SIEM or any HTTPS endpoint that accepts JSON.')}
      actions={s && <StatusBadge label={t(badge[0])} tone={badge[1]} dot />}>
      {status.error && <ErrorState message={status.error.message} onRetry={status.reload} />}
      {!s && !status.error && <LoadingState />}
      {s && (
        <div className="space-y-5">
          {s.configured && (
            <>
              <dl className="grid gap-4 sm:grid-cols-3">
                <KeyValue label={t('Destination')}><span className="ex-mono">{s.host}</span></KeyValue>
                <KeyValue label={t('Last delivery')}>{s.last_sent ? formatDate(s.last_sent) : '—'}</KeyValue>
                <KeyValue label={t('Status')}>{s.last_error ? <span className="text-crimson-400">{t(s.last_error)}</span> : t(badge[0])}</KeyValue>
              </dl>
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" className="ex-btn-secondary" onClick={test} disabled={action.pending || !s.enabled}
                  data-testid="webhook-test">
                  <Send className="h-4 w-4" aria-hidden="true" /> {t('Send test message')}
                </button>
                <Toggle checked={Boolean(s.enabled)} onChange={toggle} disabled={action.pending} label={t('Deliver alerts')} />
                <button type="button" className="ex-btn-danger" onClick={() => setConfirm(true)} disabled={action.pending}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> {t('Remove webhook')}
                </button>
              </div>
            </>
          )}
          {secret && (
            <Notice tone="warning" title={t('Signing secret (shown once)')}>
              <p className="mb-2">{t('Receivers can verify X-EXILENS-Signature: HMAC-SHA256 of "timestamp.body" with this secret.')}</p>
              <span className="flex flex-wrap items-center gap-2">
                <code className="ex-mono break-all rounded bg-black/40 px-2 py-1 text-xs text-zinc-100" data-testid="webhook-secret">{secret}</code>
                <button type="button" className="ex-btn-ghost px-2 py-1 text-xs" onClick={copy}>
                  <Copy className="h-3.5 w-3.5" aria-hidden="true" /> {t('Copy')}
                </button>
              </span>
            </Notice>
          )}
          <div className={s.configured ? 'border-t border-ink-700 pt-4' : ''}>
            <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
              <FormInput label={s.configured ? t('Replace webhook URL') : t('Webhook URL')} type="url" autoComplete="off"
                value={url} maxLength={1000} placeholder="https://hooks.slack.com/services/…"
                onChange={(e) => setUrl(e.target.value)} />
              <button type="button" className="ex-btn-primary h-[42px]" onClick={save} disabled={action.pending || url.trim().length < 12}
                data-testid="webhook-save">
                <Webhook className="h-4 w-4" aria-hidden="true" /> {t('Save webhook')}
              </button>
            </div>
            <p className="mt-2 text-xs text-zinc-400">{t('Public HTTPS only. Stored encrypted and never shown again.')}</p>
            <p className="mt-1 text-xs text-zinc-400">{t('Only findings detected after the webhook is saved are sent. Messages contain masked indicators only.')}</p>
          </div>
          <ConfirmationDialog open={confirm} title={t('Remove webhook')} danger pending={action.pending}
            message={t('Alerts and weekly reports stop reaching this webhook.')}
            confirmLabel={t('Remove webhook')} onConfirm={remove} onCancel={() => setConfirm(false)} />
        </div>
      )}
    </ChartCard>
  );
}

function Preview({ data }: { data: WeeklyReportState['preview'] }) {
  const { t, formatNumber } = useI18n();
  const figures: [string, number][] = [
    [t('New findings'), data.new_findings],
    ['HIGH', data.risk.HIGH],
    [t('Leaked credentials'), data.credentials],
    [t('Open investigations'), data.open_investigations],
  ];
  return (
    <div className="rounded border border-ink-700 bg-[var(--ex-th)] p-4" data-testid="weekly-preview">
      <p className="text-xs text-zinc-400">{t('Last seven days: {start} – {end} (UTC)', { start: data.period_start, end: data.period_end })}</p>
      <dl className="mt-3 grid gap-3 sm:grid-cols-4">
        {figures.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-zinc-400">{label}</dt>
            <dd className="ex-mono mt-0.5 text-lg text-white">{formatNumber(value)}</dd>
          </div>
        ))}
      </dl>
      {data.top.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs text-zinc-300">
          {data.top.map((item) => (
            <li key={item.id} className="ex-mono">#{item.id} {item.type} {item.indicator} · {item.source} · {item.score}/100</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Weekly exposure report: preview for everyone, schedule and channels for Owners. */
export function WeeklyReportSettings({ canManage }: { canManage: boolean }) {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const state = useApi(() => api.weeklyReport(), []);
  const action = useAction();
  const s = state.data;

  const save = async (enabled: boolean, webhook: boolean, telegram: boolean) => {
    const result = await action.run(() => api.saveWeeklyReport(enabled, webhook, telegram));
    if (!result.ok) notify('error', t(result.error.message));
    state.reload();
  };
  const sendNow = async () => {
    const result = await action.run(() => api.sendWeeklyReport());
    if (result.ok) notify(result.value.last_status === 'Partial' ? 'info' : 'success',
      result.value.last_status === 'Partial' ? t('The report reached only some channels.') : t('Weekly report sent.'));
    else notify('error', t(result.error.message));
    state.reload();
  };
  const none = s && !s.available.webhook && !s.available.telegram;

  return (
    <ChartCard title={t('Weekly exposure report')} testId="weekly-report"
      subtitle={t('Every Monday at 06:00 UTC: new findings, leaked credentials and the highest-risk items of the last seven days.')}
      actions={s?.last_status && <StatusBadge label={t(s.last_status)} tone={STATUS_TONES[s.last_status]} dot />}>
      {state.error && <ErrorState message={state.error.message} onRetry={state.reload} />}
      {!s && !state.error && <LoadingState />}
      {s && (
        <div className="space-y-5">
          {canManage && (
            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              <Toggle checked={s.enabled} onChange={(value) => save(value, s.webhook, s.telegram)} disabled={action.pending}
                label={t('Send the weekly report')} />
              <Toggle checked={s.webhook} onChange={(value) => save(s.enabled, value, s.telegram)}
                disabled={action.pending || !s.available.webhook} label={t('To the webhook')} />
              <Toggle checked={s.telegram} onChange={(value) => save(s.enabled, s.webhook, value)}
                disabled={action.pending || !s.available.telegram} label={t('To Telegram')} />
              <button type="button" className="ex-btn-secondary" onClick={sendNow} disabled={action.pending || Boolean(none)}
                data-testid="weekly-send">
                <Send className="h-4 w-4" aria-hidden="true" /> {t('Send now')}
              </button>
            </div>
          )}
          {canManage && none && <Notice tone="warning">{t('Connect a webhook or Telegram to receive the weekly report.')}</Notice>}
          <dl className="grid gap-4 sm:grid-cols-3">
            <KeyValue label={t('Next report')}>
              <span className="inline-flex items-center gap-1.5"><CalendarClock className="h-4 w-4 text-zinc-400" aria-hidden="true" />
                {s.next_due ? formatDate(s.next_due) : t('Off')}</span>
            </KeyValue>
            <KeyValue label={t('Last report')}>{s.last_sent ? formatDate(s.last_sent) : '—'}</KeyValue>
            <KeyValue label={t('Status')}>{s.last_error ? <span className="text-crimson-400">{s.last_error}</span> : (s.last_status ? t(s.last_status) : '—')}</KeyValue>
          </dl>
          <Preview data={s.preview} />
        </div>
      )}
    </ChartCard>
  );
}
