import { Link2Off, Save } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { api } from '../api/endpoints';
import type { ConnectorState, DiscordState, MispState } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, KeyValue, LoadingState, Notice, StatusBadge, TextArea } from './ui';

function State({ state }: { state: ConnectorState }) {
  const { t, formatDate } = useI18n();
  if (!state.configured) return null;
  return (
    <dl className="grid grid-cols-2 gap-3">
      <KeyValue label={t('Last read')}>{state.last_checked ? formatDate(state.last_checked) : t('Waiting for the first check')}</KeyValue>
      <KeyValue label={t('Status')}>
        {state.last_status
          ? <StatusBadge dot label={state.last_status === 'OK' ? t('Succeeded') : t(state.last_status)} tone={state.last_status === 'OK' ? 'success' : 'danger'} />
          : '—'}
      </KeyValue>
    </dl>
  );
}

/** The workspace's own MISP instance: indicators shared there that name your verified domains become findings. */
function MispCard({ canManage }: { canManage: boolean }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const status = useApi(() => api.misp(), []);
  const action = useAction();
  const [url, setUrl] = useState('');
  const [key, setKey] = useState('');
  const [current, setCurrent] = useState<MispState | null>(null);
  const s = current ?? status.data;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await action.run(() => api.saveMisp(url.trim(), key.trim()));
    if (result.ok) {
      setCurrent(result.value);
      setKey('');
      notify('success', t('MISP connected. The worker reads it every 6 hours.'));
    } else notify('error', t(result.error.message));
  };
  const disconnect = async () => {
    const result = await action.run(() => api.removeMisp());
    if (result.ok) setCurrent(result.value);
    else notify('error', t(result.error.message));
  };
  return (
    <ChartCard testId="connector-misp" title={t('Your MISP instance')}
      subtitle={t('Indicators shared on your own MISP server that name your verified domains become findings. Only addresses, host names, URLs and IP addresses are read; the API key is stored encrypted.')}
      actions={s && <StatusBadge dot label={s.configured ? t('Configured') : t('Not configured')} tone={s.configured ? 'success' : 'neutral'} />}>
      {status.error && <ErrorState message={status.error.message} onRetry={status.reload} />}
      {!s && !status.error && <LoadingState />}
      {s && (
        <div className="space-y-4">
          {s.url && <p className="ex-mono text-sm text-zinc-300">{s.url}</p>}
          <State state={s} />
          {canManage && (
            <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
              <FormInput label={t('MISP address')} type="url" placeholder="https://misp.example.com" value={url} maxLength={300}
                onChange={(e) => setUrl(e.target.value)} />
              <FormInput label={t('API key (read access)')} type="password" autoComplete="off" value={key} maxLength={200}
                onChange={(e) => setKey(e.target.value)} hint={t('Stored encrypted. It is never shown again.')} />
              <button type="submit" className="ex-btn-primary" disabled={action.pending || !url.trim() || !key.trim()}>
                <Save className="h-4 w-4" aria-hidden="true" /> {t('Connect')}
              </button>
            </form>
          )}
          {canManage && s.configured && (
            <button type="button" className="ex-btn-secondary" onClick={disconnect} disabled={action.pending}>
              <Link2Off className="h-4 w-4" aria-hidden="true" /> {t('Disconnect')}
            </button>
          )}
        </div>
      )}
    </ChartCard>
  );
}

/** The workspace's own Discord server, read through a bot its Owner created and invited. */
function DiscordCard({ canManage }: { canManage: boolean }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const status = useApi(() => api.discord(), []);
  const action = useAction();
  const [token, setToken] = useState('');
  const [channels, setChannels] = useState('');
  const [current, setCurrent] = useState<DiscordState | null>(null);
  const s = current ?? status.data;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await action.run(() => api.saveDiscord(token.trim(), channels));
    if (result.ok) {
      setCurrent(result.value);
      setToken('');
      notify('success', t('Discord connected. The worker reads the channels every 15 minutes.'));
    } else notify('error', t(result.error.message));
  };
  const disconnect = async () => {
    const result = await action.run(() => api.removeDiscord());
    if (result.ok) setCurrent(result.value);
    else notify('error', t(result.error.message));
  };
  const listed = s?.channels ?? [];
  return (
    <ChartCard testId="connector-discord" title={t('Your Discord server')}
      subtitle={t('Only your own server, through a bot you create and invite. EXILENS never reads servers it was not invited to.')}
      actions={s && <StatusBadge dot label={s.configured ? t('Configured') : t('Not configured')} tone={s.configured ? 'success' : 'neutral'} />}>
      {status.error && <ErrorState message={status.error.message} onRetry={status.reload} />}
      {!s && !status.error && <LoadingState />}
      {s && (
        <div className="space-y-4">
          <Notice tone="info">
            {t('Create an application in the Discord Developer Portal, add a bot, turn on its Message Content intent and invite it with only the View Channels and Read Message History permissions. Then enter its token and the IDs of the channels to watch.')}
          </Notice>
          {listed.length > 0 && <p className="ex-mono text-xs text-zinc-400">{t('Channels')}: {listed.join(', ')}</p>}
          <State state={s} />
          {canManage && (
            <form onSubmit={submit} className="grid gap-3">
              <FormInput label={t('Bot token')} type="password" autoComplete="off" value={token} maxLength={300}
                onChange={(e) => setToken(e.target.value)} hint={t('Stored encrypted. It is never shown again.')} />
              <TextArea label={t('Channel IDs (up to 20, one per line)')} rows={3} spellCheck={false} value={channels}
                onChange={(e) => setChannels(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                <button type="submit" className="ex-btn-primary" disabled={action.pending || !token.trim() || !channels.trim()}>
                  <Save className="h-4 w-4" aria-hidden="true" /> {t('Connect')}
                </button>
                {s.configured && (
                  <button type="button" className="ex-btn-secondary" onClick={disconnect} disabled={action.pending}>
                    <Link2Off className="h-4 w-4" aria-hidden="true" /> {t('Disconnect')}
                  </button>
                )}
              </div>
            </form>
          )}
        </div>
      )}
    </ChartCard>
  );
}

export function WorkspaceConnectors({ canManage }: { canManage: boolean }) {
  return (
    <div className="grid gap-4 xl:grid-cols-2" data-testid="workspace-connectors">
      <MispCard canManage={canManage} />
      <DiscordCard canManage={canManage} />
    </div>
  );
}
