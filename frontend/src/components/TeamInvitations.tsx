import { MailPlus, RotateCw, X } from 'lucide-react';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/endpoints';
import type { InvitationItem } from '../api/types';
import { useAction } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useToast } from './Toast';
import { FormInput, Select } from './ui';

/** Owner invitations by email. Without an email provider the old "create the account" form (fallback) is shown. */
export function TeamInvitations({ fallback, onChanged }: { fallback: ReactNode; onChanged: () => void }) {
  const { t, formatShort } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [available, setAvailable] = useState<boolean | null>(null);
  const [items, setItems] = useState<InvitationItem[]>([]);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<'Analyst' | 'Owner'>('Analyst');

  useEffect(() => {
    api.authOptions().then((o) => {
      setAvailable(o.email);
      if (o.email) api.invitations().then((r) => setItems(r.items)).catch(() => undefined);
    }).catch(() => setAvailable(false));
  }, []);

  const run = async (call: () => Promise<{ items: InvitationItem[] }>, success: string) => {
    const result = await action.run(call);
    if (result.ok) { setItems(result.value.items); notify('success', t(success)); onChanged(); }
    else notify('error', t(result.error.message));
    return result.ok;
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (await run(() => api.invite(email.trim(), role), 'Invitation sent.')) setEmail('');
  };

  if (available === null) return null;
  if (!available) return <>{fallback}</>;
  return (
    <div className="mt-5 space-y-4 border-t border-ink-700 pt-4" data-testid="team-invitations">
      <form className="space-y-3" onSubmit={submit}>
        <h3 className="text-sm font-semibold text-white">{t('Invite a member')}</h3>
        <p className="text-xs text-zinc-400">{t('They receive an email link valid for 7 days and choose their own password.')}</p>
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_150px_auto] md:items-end">
          <FormInput label={t('Email')} type="email" value={email} maxLength={254} autoComplete="off"
            onChange={(e) => setEmail(e.target.value)} data-testid="invite-email" />
          <Select label={t('Role')} value={role} onChange={(e) => setRole(e.target.value as 'Analyst' | 'Owner')}
            options={[{ value: 'Analyst', label: t('Analyst') }, { value: 'Owner', label: t('Owner') }]} />
          <button type="submit" className="ex-btn-primary h-[42px]" disabled={action.pending || !email.trim()} data-testid="invite-submit">
            <MailPlus className="h-4 w-4" aria-hidden="true" /> {t('Send invitation')}
          </button>
        </div>
      </form>
      {items.length > 0 && (
        <ul className="divide-y divide-ink-700 rounded border border-ink-700" data-testid="invitations-list">
          {items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-3 px-3 py-2.5 text-sm">
              <span className="min-w-0 flex-1 truncate text-zinc-100">{item.email}</span>
              <span className="text-xs text-zinc-400">{t(item.role)} · {t('Expires {date}', { date: formatShort(item.expires) })}</span>
              <button type="button" className="ex-btn-ghost px-2 py-1 text-xs" disabled={action.pending}
                onClick={() => run(() => api.resendInvitation(item.id), 'Invitation sent again.')}>
                <RotateCw className="h-3.5 w-3.5" aria-hidden="true" /> {t('Resend')}
              </button>
              <button type="button" className="ex-btn-ghost px-2 py-1 text-xs text-crimson-400" disabled={action.pending}
                onClick={() => run(() => api.revokeInvitation(item.id), 'Invitation revoked.')}>
                <X className="h-3.5 w-3.5" aria-hidden="true" /> {t('Revoke')}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
