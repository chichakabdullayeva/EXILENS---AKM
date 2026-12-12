import { ExternalLink, Link2, RefreshCw, Send, Unplug } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { ConfirmationDialog } from './Modal';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, LoadingState, StatusBadge } from './ui';

/** Owner-only Telegram configuration. A test is reported as delivered only when the worker recorded "Sent". */
export function TelegramSettings() {
  const { t } = useI18n();
  const { notify } = useToast();
  const status = useApi(() => api.telegram(), []);
  const action = useAction();
  const [token, setToken] = useState('');
  const [group, setGroup] = useState('');
  const [link, setLink] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const s = status.data;

  const save = async () => {
    const result = await action.run(() => api.saveTelegramBot(token.trim(), group.trim()));
    setToken('');
    if (result.ok) {
      notify('success', t('Telegram group saved after verification by Telegram.'));
      setGroup('');
    } else notify('error', t(result.error.message));
    status.reload();
  };
  const test = async () => {
    const result = await action.run(() => api.telegramTest());
    if (result.ok) notify('info', t('Test queued. The scheduled worker sends it; refresh to see the recorded status.'));
    else notify('error', t(result.error.message));
    status.reload();
  };
  const pair = async () => {
    const result = await action.run(() => api.telegramPairing());
    if (result.ok) setLink(result.value.link);
    else notify('error', t(result.error.message));
  };
  const disconnect = async () => {
    const result = await action.run(() => api.disconnectTelegram());
    setConfirm(false);
    if (result.ok) notify('success', t('Telegram disconnected.'));
    else notify('error', t(result.error.message));
    status.reload();
  };

  return (
    <ChartCard title={t('Telegram notification destination')} testId="telegram-settings"
      actions={s && <StatusBadge label={s.state} tone={s.tone} dot />}>
      {status.error && <ErrorState message={status.error.message} onRetry={status.reload} />}
      {!s && !status.error && <LoadingState />}
      {s && (
        <div className="space-y-5">
          {s.bot && (
            <p className="text-sm text-zinc-300">
              <Send className="mr-2 inline h-4 w-4 text-sky-400" aria-hidden="true" />
              @{s.bot.username} · {s.bot.title || s.bot.chat}
              {!s.bot.ready && <span className="ml-2 text-crimson-400">{t('Telegram credential encryption is unavailable. Contact your EXILENS operator.')}</span>}
            </p>
          )}
          {!s.bot && s.paired && <p className="text-sm text-zinc-300">{t('Workspace chat paired.')}</p>}
          {!s.bot && !s.paired && <p className="text-sm text-zinc-400">{t('No workspace chat paired.')}</p>}

          {(s.bot || s.paired) && (
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="ex-btn-secondary" onClick={test}
                disabled={action.pending || s.test_active || Boolean(s.bot && !s.bot.ready)} data-testid="telegram-test">
                <Send className="h-4 w-4" aria-hidden="true" /> {t('Send Telegram test')}
              </button>
              <button type="button" className="ex-btn-ghost" onClick={status.reload}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" /> {t('Refresh Telegram status')}
              </button>
              <button type="button" className="ex-btn-danger" onClick={() => setConfirm(true)}>
                <Unplug className="h-4 w-4" aria-hidden="true" /> {t('Disconnect Telegram')}
              </button>
              {s.test_status && <span className="text-xs text-zinc-400">{t('Telegram test status: {status}', { status: t(s.test_status) })}</span>}
            </div>
          )}

          <div className="border-t border-ink-700 pt-4">
            <h3 className="text-sm font-semibold text-white">{t('Company-owned bot and group')}</h3>
            <p className="mb-3 mt-1 text-xs text-zinc-400">{t('Add your bot to the Telegram group and allow it to send messages.')}</p>
            <div className="grid gap-3 md:grid-cols-2">
              <FormInput label={t('Telegram bot token')} type="password" autoComplete="off" value={token} maxLength={121}
                onChange={(e) => setToken(e.target.value)} hint={t('Stored encrypted. It is never shown again.')} />
              <FormInput label={t('Telegram group ID or private message link')} value={group} maxLength={256}
                placeholder="https://t.me/c/1234567890/42" onChange={(e) => setGroup(e.target.value)} />
            </div>
            <button type="button" className="ex-btn-primary mt-3" onClick={save} disabled={action.pending || !token.trim() || !group.trim()}>
              {t('Save Telegram group')}
            </button>
          </div>

          {!s.bot && !s.paired && (
            <div className="border-t border-ink-700 pt-4">
              <h3 className="text-sm font-semibold text-white">{t('Private chat pairing')}</h3>
              {s.pairing_available ? (
                <>
                  <button type="button" className="ex-btn-secondary mt-3" onClick={pair} disabled={action.pending}>
                    <Link2 className="h-4 w-4" aria-hidden="true" /> {t('Create private Telegram link')}
                  </button>
                  {link && (
                    <div className="mt-3 space-y-2">
                      <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 text-sm text-sky-300 hover:text-sky-200">
                        <ExternalLink className="h-4 w-4" aria-hidden="true" /> {t('Open Telegram and press Start')}
                      </a>
                      <p className="text-xs text-zinc-400">{t('The link expires after 15 minutes. Refresh the status after starting the bot.')}</p>
                    </div>
                  )}
                </>
              ) : <p className="mt-1 text-xs text-zinc-400">{t('Workspace Telegram pairing is not configured.')}</p>}
            </div>
          )}
          <ConfirmationDialog open={confirm} title={t('Disconnect Telegram')} danger pending={action.pending}
            message={t('Telegram alerts for this workspace stop until a destination is configured again.')}
            confirmLabel={t('Disconnect Telegram')} onConfirm={disconnect} onCancel={() => setConfirm(false)} />
        </div>
      )}
    </ChartCard>
  );
}
