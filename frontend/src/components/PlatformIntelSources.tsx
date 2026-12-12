import { Save } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { IntelSources, KeyState } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, LoadingState, Notice, StatusBadge, TextArea, Toggle } from './ui';

type Body = Parameters<typeof api.saveIntelSources>[0];

function Ready({ on }: { on: boolean }) {
  const { t } = useI18n();
  return <StatusBadge dot label={on ? t('On') : t('Off')} tone={on ? 'success' : 'neutral'} />;
}

function keyHint(state: KeyState, t: (key: string) => string) {
  if (state.origin === 'environment') return t('Set in the server environment. Saving here overrides it.');
  return state.configured ? t('Saved. Leave empty to keep it.') : t('Stored encrypted. It is never shown again.');
}

/** Phishing feeds, Common Crawl and the operator-credentialed social sources (Bluesky, GitLab, Mastodon, Matrix). */
export function PlatformIntelSources() {
  const { t } = useI18n();
  const { notify } = useToast();
  const status = useApi(() => api.intelSources(), []);
  const action = useAction();
  const [current, setCurrent] = useState<IntelSources | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const s = current ?? status.data;
  const field = (name: string, fallback = '') => draft[name] ?? fallback;
  const set = (name: string, value: string) => setDraft({ ...draft, [name]: value });

  const save = async (body: Body) => {
    const result = await action.run(() => api.saveIntelSources(body));
    if (result.ok) {
      setCurrent(result.value);
      setDraft({});
      notify('success', t('Settings saved.'));
    } else notify('error', t(result.error.message));
  };
  const saveFields = (names: string[], extra: Body = {}) => {
    const body: Record<string, unknown> = { ...extra };
    for (const name of names) if (draft[name] !== undefined) body[name] = draft[name].trim();
    void save(body as Body);
  };

  if (status.error) return <ErrorState message={status.error.message} onRetry={status.reload} />;
  if (!s) return <LoadingState />;
  return (
    <div className="space-y-4" data-testid="platform-intel-sources">
      {!s.encryption_ready && <Notice tone="warning">{t('Set EXILENS_PLATFORM_ENCRYPTION_KEY before saving keys; they are stored encrypted.')}</Notice>}

      <ChartCard title={t('Phishing feeds')} actions={<Ready on={s.ready.phishing_database || s.ready.openphish} />}
        subtitle={t('Listed phishing addresses that contain a workspace domain name or brand become findings. Addresses are recorded defanged and never opened.')}>
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3 text-sm text-zinc-300">
            <Ready on={s.ready.phishing_database} /> {t('Phishing.Database (MIT licence): new phishing links, every 6 hours.')}
          </div>
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-3 text-sm text-zinc-300">
              <Ready on={s.ready.openphish} /> {t('OpenPhish community feed, every 12 hours.')}
            </div>
            <p className="text-xs text-zinc-400">{t("OpenPhish's terms allow its free feed for personal or academic use only; commercial use needs OpenPhish's prior written consent. Leave this off unless you have it.")}</p>
            <Toggle checked={s.openphish_approved} disabled={action.pending}
              label={t("We have OpenPhish's written consent to use its feed in EXILENS")}
              onChange={(value) => save({ openphish_approved: value })} />
          </div>
        </div>
      </ChartCard>

      <ChartCard title={t('Common Crawl index')} actions={<Ready on={s.ready.common_crawl} />}
        subtitle={t('Once a week per verified domain, sensitive-looking file addresses (.env, database dumps, backups, keys) archived by the public Common Crawl. Only the index is read, one query at a time; files are never downloaded.')}>
        <Toggle checked={!s.common_crawl_off} disabled={action.pending} label={t('Check the Common Crawl index')}
          onChange={(value) => save({ common_crawl_off: !value })} />
      </ChartCard>

      <ChartCard title="Bluesky" actions={<Ready on={s.ready.bluesky} />}
        subtitle={t('Post search needs a signed-in account. Create an app password for a dedicated account (Settings → App passwords); never use the account password.')}>
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <FormInput label={t('Handle')} placeholder="exilens-monitor.bsky.social" value={field('bluesky_handle', s.bluesky_handle)}
            onChange={(e) => set('bluesky_handle', e.target.value)} maxLength={253} />
          <FormInput label={t('App password')} type="password" autoComplete="off" placeholder="xxxx-xxxx-xxxx-xxxx"
            value={field('bluesky_app_password')} onChange={(e) => set('bluesky_app_password', e.target.value)}
            maxLength={40} hint={keyHint(s.bluesky_app_password, t)} />
          <button type="button" className="ex-btn-secondary" disabled={action.pending}
            onClick={() => saveFields(['bluesky_handle', 'bluesky_app_password'])}><Save className="h-4 w-4" aria-hidden="true" />{t('Save')}</button>
        </div>
      </ChartCard>

      <ChartCard title={t('GitLab public snippets')} actions={<Ready on={s.ready.gitlab_snippets} />}
        subtitle={t('New public snippets on gitlab.com, every 15 minutes. GitLab answers the list only with a token: create a personal access token with the read_api scope.')}>
        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
          <FormInput label={t('Access token')} type="password" autoComplete="off" value={field('gitlab_token')}
            onChange={(e) => set('gitlab_token', e.target.value)} maxLength={300} hint={keyHint(s.gitlab_token, t)} />
          <button type="button" className="ex-btn-secondary" disabled={action.pending}
            onClick={() => saveFields(['gitlab_token'])}><Save className="h-4 w-4" aria-hidden="true" />{t('Save')}</button>
        </div>
      </ChartCard>

      <ChartCard title="Mastodon" actions={<Ready on={s.ready.mastodon} />}
        subtitle={t('Full-text search covers only posts whose authors opted in to search, on the instance you choose. Create an application on that instance with the read:search scope.')}>
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <FormInput label={t('Instance')} placeholder="infosec.exchange" value={field('mastodon_instance', s.mastodon_instance)}
            onChange={(e) => set('mastodon_instance', e.target.value)} maxLength={253} />
          <FormInput label={t('Access token')} type="password" autoComplete="off" value={field('mastodon_token')}
            onChange={(e) => set('mastodon_token', e.target.value)} maxLength={300} hint={keyHint(s.mastodon_token, t)} />
          <button type="button" className="ex-btn-secondary" disabled={action.pending}
            onClick={() => saveFields(['mastodon_instance', 'mastodon_token'])}><Save className="h-4 w-4" aria-hidden="true" />{t('Save')}</button>
        </div>
      </ChartCard>

      <ChartCard title="Matrix" actions={<Ready on={s.ready.matrix} />}
        subtitle={t('Only the public rooms listed here, read with your account token. EXILENS never joins a room: a room that is not world-readable is reported as refused.')}>
        <div className="grid gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <FormInput label={t('Homeserver')} placeholder="matrix.org" value={field('matrix_homeserver', s.matrix_homeserver)}
              onChange={(e) => set('matrix_homeserver', e.target.value)} maxLength={253} />
            <FormInput label={t('Access token')} type="password" autoComplete="off" value={field('matrix_token')}
              onChange={(e) => set('matrix_token', e.target.value)} maxLength={300} hint={keyHint(s.matrix_token, t)} />
          </div>
          <TextArea label={t('Reviewed public rooms (one per line)')} rows={4} spellCheck={false} placeholder="#security:matrix.org"
            value={field('matrix_rooms', s.matrix_rooms.join('\n'))} onChange={(e) => set('matrix_rooms', e.target.value)} />
          <div>
            <button type="button" className="ex-btn-secondary" disabled={action.pending}
              onClick={() => saveFields(['matrix_homeserver', 'matrix_token'], draft.matrix_rooms !== undefined
                ? { matrix_rooms: draft.matrix_rooms.split('\n').map((r) => r.trim()).filter(Boolean) } : {})}>
              <Save className="h-4 w-4" aria-hidden="true" />{t('Save')}</button>
          </div>
        </div>
      </ChartCard>
    </div>
  );
}
