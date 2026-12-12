import { Check, KeyRound, Loader2, Mail, Radar, Search, X } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { KeyState, PlatformSettings as Settings } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { DataTable } from './DataTable';
import { useToast } from './Toast';
import { ChartCard, EmptyState, ErrorState, FormInput, LoadingState, Notice, StatusBadge, Toggle } from './ui';

function KeyField({ name, title, help, link, state, provider, onSaved, testLabel = 'Test', testedMessage = 'The key works.' }: {
  name: 'github_token' | 'brave_api_key' | 'resend_api_key' | 'google_client_secret' | 'worker_ping_url' | 'turnstile_secret_key';
  title: string; help: string; link: string; state: KeyState;
  provider: 'github' | 'brave' | 'email' | null; onSaved: (s: Settings) => void; testLabel?: string; testedMessage?: string;
}) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [value, setValue] = useState('');
  const save = async (next: string, success: string) => {
    const result = await action.run(() => api.savePlatformSettings({ [name]: next }));
    if (result.ok) {
      setValue('');
      onSaved(result.value);
      notify('success', t(success));
    } else notify('error', t(result.error.message));
  };
  const test = async () => {
    if (!provider) return;
    const result = await action.run(() => api.testProvider(provider));
    notify(result.ok ? 'success' : 'error', result.ok ? t(testedMessage) : t(result.error.message));
  };
  return (
    <div className="space-y-3 border-t border-ink-700 pt-4 first:border-t-0 first:pt-0" data-testid={`key-${name}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white"><KeyRound className="h-4 w-4 text-zinc-400" aria-hidden="true" />{title}</h3>
        <StatusBadge dot label={state.configured ? (state.origin === 'environment' ? t('Configured on the server') : t('Saved')) : t('Not configured')}
          tone={state.configured ? 'success' : 'neutral'} />
      </div>
      <p className="text-xs leading-5 text-zinc-400">{help} <a className="text-sky-300 hover:text-sky-200" href={link} target="_blank" rel="noopener noreferrer">{t('Get a key')}</a></p>
      <div className="flex flex-wrap items-end gap-2">
        <FormInput className="min-w-[240px] flex-1" label={t('New key')} type="password" autoComplete="off" value={value} maxLength={300}
          onChange={(e) => setValue(e.target.value)} hint={t('Stored encrypted. It is never shown again.')} />
        <button type="button" className="ex-btn-primary h-[42px]" disabled={action.pending || value.trim().length < 10}
          onClick={() => save(value.trim(), 'Key saved. It is used from the next worker cycle.')}>{t('Save key')}</button>
        {state.configured && provider && (
          <button type="button" className="ex-btn-secondary h-[42px]" disabled={action.pending} onClick={test}>{t(testLabel)}</button>
        )}
        {state.origin === 'saved' && (
          <button type="button" className="ex-btn-ghost h-[42px] text-crimson-400" disabled={action.pending}
            onClick={() => save('', 'Key removed.')}>{t('Remove')}</button>
        )}
      </div>
    </div>
  );
}

/** Resend key, sender and site address for verification and password reset emails. */
function EmailSettings({ s, onSaved }: { s: Settings; onSaved: (s: Settings) => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [sender, setSender] = useState(s.email_from);
  const [site, setSite] = useState(s.public_url || s.effective_public_url);
  const save = async () => {
    const result = await action.run(() => api.savePlatformSettings({ email_from: sender.trim(), public_url: site.trim() }));
    if (result.ok) { onSaved(result.value); notify('success', t('Settings saved.')); }
    else notify('error', t(result.error.message));
  };
  return (
    <ChartCard title={t('Email')} testId="email-settings"
      subtitle={t('Sends email address confirmations at registration and password reset links. Without it, accounts are not asked to confirm their address.')}
      actions={<StatusBadge dot label={s.email_ready ? t('Ready') : t('Not configured')} tone={s.email_ready ? 'success' : 'neutral'} />}>
      <div className="space-y-5">
        <KeyField name="resend_api_key" provider="email" state={s.resend_api_key} onSaved={onSaved}
          title={t('Resend API key')} link="https://resend.com/api-keys" testLabel="Send me a test email" testedMessage="Test email sent. Check your inbox."
          help={t('Create a key with sending access for your verified domain in Resend.')} />
        <div className="grid gap-3 border-t border-ink-700 pt-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end">
          <FormInput label={t('Sender')} value={sender} maxLength={120} placeholder="EXILENS <no-reply@exilens.site>"
            onChange={(e) => setSender(e.target.value)} data-testid="email-from" />
          <FormInput label={t('Site address for links')} value={site} maxLength={200} placeholder="https://exilens.site"
            onChange={(e) => setSite(e.target.value)} data-testid="email-public-url" />
          <button type="button" className="ex-btn-primary h-[42px]" onClick={save} disabled={action.pending} data-testid="email-save">
            <Mail className="h-4 w-4" aria-hidden="true" /> {t('Save')}
          </button>
        </div>
        <p className="text-xs text-zinc-400">{t('The sender must use the domain verified in Resend. Links in emails always use the site address, never the address of the request.')}</p>
      </div>
    </ChartCard>
  );
}

/** Google OAuth client for "Continue with Google" on the sign-in and registration pages. */
function GoogleSettings({ s, onSaved }: { s: Settings; onSaved: (s: Settings) => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [clientId, setClientId] = useState(s.google_client_id);
  const save = async () => {
    const result = await action.run(() => api.savePlatformSettings({ google_client_id: clientId.trim() }));
    if (result.ok) { onSaved(result.value); notify('success', t('Settings saved.')); }
    else notify('error', t(result.error.message));
  };
  const copy = async () => {
    await navigator.clipboard?.writeText(s.google_redirect_uri).catch(() => undefined);
    notify('info', t('Copied.'));
  };
  return (
    <ChartCard title={t('Google sign-in')} testId="google-settings"
      subtitle={t('Adds "Continue with Google" to the sign-in and registration pages. A Google sign-in replaces the password only; two-factor sign-in still applies.')}
      actions={<StatusBadge dot label={s.google_ready ? t('Ready') : t('Not configured')} tone={s.google_ready ? 'success' : 'neutral'} />}>
      <div className="space-y-5">
        <div>
          <span className="ex-label">{t('Authorized redirect URI (paste it in Google Cloud)')}</span>
          <div className="flex flex-wrap items-center gap-2">
            <code className="ex-mono break-all rounded bg-black/40 px-2 py-1.5 text-xs text-zinc-100" data-testid="google-redirect-uri">
              {s.google_redirect_uri || t('Save the site address in Email first.')}
            </code>
            {s.google_redirect_uri && <button type="button" className="ex-btn-ghost px-2 py-1 text-xs" onClick={copy}>{t('Copy')}</button>}
          </div>
        </div>
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
          <FormInput label={t('Client ID')} value={clientId} maxLength={200} autoComplete="off"
            placeholder="123456789-abc….apps.googleusercontent.com" onChange={(e) => setClientId(e.target.value)} data-testid="google-client-id" />
          <button type="button" className="ex-btn-primary h-[42px]" onClick={save} disabled={action.pending} data-testid="google-save">{t('Save')}</button>
        </div>
        <KeyField name="google_client_secret" provider={null} state={s.google_client_secret} onSaved={onSaved}
          title={t('Client secret')} link="https://console.cloud.google.com/apis/credentials"
          help={t('Create an OAuth client of type "Web application" in Google Cloud and add the redirect URI above.')} />
      </div>
    </ChartCard>
  );
}

/** Cloudflare Turnstile on registration and password reset (free bot protection). */
function TurnstileSettings({ s, onSaved }: { s: Settings; onSaved: (s: Settings) => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [siteKey, setSiteKey] = useState(s.turnstile_site_key);
  const save = async () => {
    const result = await action.run(() => api.savePlatformSettings({ turnstile_site_key: siteKey.trim() }));
    if (result.ok) { onSaved(result.value); notify('success', t('Settings saved.')); }
    else notify('error', t(result.error.message));
  };
  const ready = Boolean(s.turnstile_site_key && s.turnstile_secret_key.configured);
  return (
    <ChartCard title={t('Bot protection (Cloudflare Turnstile)')} testId="turnstile-settings"
      subtitle={t('Adds a free Cloudflare Turnstile check to registration and password reset, so bots cannot create workspaces or send emails. Create a widget for your site in Cloudflare and paste both keys.')}
      actions={<StatusBadge dot label={ready ? t('Ready') : t('Not configured')} tone={ready ? 'success' : 'neutral'} />}>
      <div className="space-y-5">
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
          <FormInput label={t('Site key')} value={siteKey} maxLength={100} autoComplete="off" placeholder="0x4AAAAAAA…"
            onChange={(e) => setSiteKey(e.target.value)} data-testid="turnstile-site-key" />
          <button type="button" className="ex-btn-primary h-[42px]" onClick={save} disabled={action.pending}>{t('Save')}</button>
        </div>
        <KeyField name="turnstile_secret_key" provider={null} state={s.turnstile_secret_key} onSaved={onSaved}
          title={t('Secret key')} link="https://dash.cloudflare.com/?to=/:account/turnstile"
          help={t('The secret key verifies each check on the server.')} />
      </div>
    </ChartCard>
  );
}

/** Provider keys and Telegram channel discovery, managed by platform administrators without server restarts. */
export function PlatformSettings({ onCatalogChange, section = 'all' }: {
  onCatalogChange: () => void; section?: 'all' | 'monitoring' | 'access';
}) {
  const { t, formatShort } = useI18n();
  const { notify } = useToast();
  const settings = useApi(() => api.platformSettings(), []);
  const suggestions = useApi(() => api.suggestions(), []);
  const action = useAction();
  const [keywords, setKeywords] = useState<string | null>(null);
  const [current, setCurrent] = useState<Settings | null>(null);
  const s = current ?? settings.data;

  const save = async (body: Parameters<typeof api.savePlatformSettings>[0], success: string) => {
    const result = await action.run(() => api.savePlatformSettings(body));
    if (result.ok) {
      setCurrent(result.value);
      notify('success', t(success));
    } else notify('error', t(result.error.message));
    return result.ok;
  };
  const discover = async () => {
    // Search with what is typed: unsaved keywords are saved first.
    if (keywords !== null && s) {
      const list = keywords.split(',').map((k) => k.trim()).filter(Boolean);
      const saved = await action.run(() => api.savePlatformSettings({ telegram_keywords: list }));
      if (!saved.ok) { notify('error', t(saved.error.message)); return; }
      setCurrent(saved.value);
      setKeywords(null);
    }
    const result = await action.run(() => api.runDiscovery());
    if (result.ok) {
      const known = result.value.already_known ?? 0;
      notify('success', known
        ? t('Discovery complete. New channels: {count}. Already in the catalog or reviewed before: {known}.', { count: result.value.found, known })
        : t('Discovery complete. New channels: {count}.', { count: result.value.found }));
    } else notify('error', t(result.error.message));
    suggestions.reload();
    onCatalogChange();
  };
  const decide = async (id: number, accept: boolean) => {
    const result = await action.run(() => api.decideSuggestion(id, accept));
    if (!result.ok) notify('error', t(result.error.message));
    suggestions.reload();
    if (accept) onCatalogChange();
  };
  const pending = (suggestions.data?.items ?? []).filter((item) => item.status === 'Pending');

  return (
    <div className="space-y-4" data-testid="platform-settings">
      {section !== 'access' && (
      <ChartCard title={t('Search providers')} subtitle={t('One key serves every workspace. Saved keys take effect from the next worker cycle, without a restart.')}>
        {settings.error && <ErrorState message={settings.error.message} onRetry={settings.reload} />}
        {!s && !settings.error && <LoadingState />}
        {s && (
          <div className="space-y-5">
            {!s.encryption_ready && <Notice tone="danger">{t('Credential encryption is not configured on this server.')}</Notice>}
            <p className="flex items-start gap-2 text-sm text-zinc-300">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
              {t('Certificate Transparency and known-breach checks for email assets need no key and are always on.')}
            </p>
            <KeyField name="github_token" provider="github" state={s.github_token} onSaved={setCurrent}
              title={t('GitHub token (free)')} link="https://github.com/settings/personal-access-tokens/new"
              help={t('Searches all public code on GitHub for each verified domain every 6 hours. A fine-grained token with public repository read access is enough.')} />
            <KeyField name="brave_api_key" provider="brave" state={s.brave_api_key} onSaved={setCurrent}
              title={t('Brave Search key (optional, paid plan)')} link="https://api-dashboard.search.brave.com/"
              help={t('Finds Telegram posts and paste-site pages that mention each verified domain. Storing results requires a Brave plan with storage rights.')} />
            <Toggle checked={s.brave_storage_rights} label={t('Our Brave plan includes search result storage rights')}
              onChange={(value) => save({ brave_storage_rights: value }, 'Settings saved.')} />
          </div>
        )}
      </ChartCard>
      )}

      {section !== 'access' && s && (
        <ChartCard title={t('Operations alerts')} testId="operations-settings"
          subtitle={t('Platform administrators get an email (and a Telegram message in their own workspace chat) when the worker stops for 30 minutes or an automatic check fails three times in a row.')}>
          <KeyField name="worker_ping_url" provider={null} state={s.worker_ping_url} onSaved={setCurrent}
            title={t('External heartbeat URL (optional)')} link="https://healthchecks.io/"
            help={t('For an outage of the whole platform: the worker requests this address on every cycle, and the heartbeat service alerts you when the requests stop. Create a free check and paste its ping URL.')} />
        </ChartCard>
      )}
      {section !== 'monitoring' && s && <EmailSettings s={s} onSaved={setCurrent} />}
      {section !== 'monitoring' && s && <GoogleSettings s={s} onSaved={setCurrent} />}
      {section !== 'monitoring' && s && <TurnstileSettings s={s} onSaved={setCurrent} />}

      {section !== 'access' && (
      <ChartCard title={t('Telegram channel discovery')}
        subtitle={t('Finds public Telegram channels and groups by keyword once a day, so nobody has to type channel names.')}
        actions={s && <StatusBadge dot label={s.providers.telegram_discovery ? t('Active') : t('Inactive')} tone={s.providers.telegram_discovery ? 'success' : 'neutral'} />}>
        {s && (
          <div className="space-y-4">
            {!s.telegram_ready && <Notice tone="warning">{t('Telegram collection is not configured on this server.')}</Notice>}
            <form className="flex flex-wrap items-end gap-2" onSubmit={async (event) => {
              event.preventDefault();
              const list = (keywords ?? s.telegram_keywords.join(', ')).split(',').map((k) => k.trim()).filter(Boolean);
              if (await save({ telegram_keywords: list }, 'Settings saved.')) setKeywords(null);
            }}>
              <FormInput className="min-w-[260px] flex-1" label={t('Keywords (comma-separated)')} maxLength={600}
                hint={t('Words, or exact channel usernames such as @channel or t.me/channel.')}
                value={keywords ?? s.telegram_keywords.join(', ')} onChange={(e) => setKeywords(e.target.value)} />
              <button type="submit" className="ex-btn-secondary h-[42px]" disabled={action.pending || keywords === null}>{t('Save keywords')}</button>
              <button type="button" className="ex-btn-primary h-[42px]" disabled={action.pending || !s.telegram_ready} onClick={discover}>
                {action.pending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Search className="h-4 w-4" aria-hidden="true" />}
                {t('Search now')}
              </button>
            </form>
            <Toggle checked={s.telegram_auto_add} label={t('Add discovered channels to the catalog automatically (up to 10 per day)')}
              onChange={(value) => save({ telegram_auto_add: value }, 'Settings saved.')} />
            <DataTable testId="suggestions-table" caption={t('Discovered channels')} rows={pending} rowKey={(item) => item.id}
              empty={<EmptyState icon={Radar} title={t('No channels are waiting for a decision.')} />}
              columns={[
                { key: 'title', header: t('Channel'), render: (item) => (
                  <span className="min-w-0">
                    <span className="block max-w-[280px] truncate text-zinc-100">{item.title}</span>
                    <a className="ex-mono block text-xs text-sky-300" href={`https://t.me/${item.location}`} target="_blank" rel="noopener noreferrer">@{item.location}</a>
                  </span>) },
                { key: 'keyword', header: t('Keyword'), hideBelow: 'md', render: (item) => item.keyword },
                { key: 'members', header: t('Members'), hideBelow: 'lg', render: (item) => item.members ?? '—' },
                { key: 'found', header: t('Found'), hideBelow: 'lg', render: (item) => <span className="ex-mono text-zinc-400">{item.found_at ? formatShort(item.found_at) : '—'}</span> },
                { key: 'actions', header: t('Actions'), className: 'text-right', render: (item) => (
                  <span className="flex justify-end gap-2">
                    <button type="button" className="ex-btn-secondary px-2.5 py-1.5 text-xs" disabled={action.pending} onClick={() => decide(item.id, true)}>
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />{t('Add to catalog')}</button>
                    <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs" disabled={action.pending} onClick={() => decide(item.id, false)}>
                      <X className="h-3.5 w-3.5" aria-hidden="true" />{t('Dismiss')}</button>
                  </span>) },
              ]} />
            <p className="text-xs text-zinc-400">{t('Review discovered channels before adding them: monitor only public sources you are allowed to read.')}</p>
          </div>
        )}
      </ChartCard>
      )}
    </div>
  );
}
