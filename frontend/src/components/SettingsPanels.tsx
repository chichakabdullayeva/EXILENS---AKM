import { KeyRound, Save, UserMinus } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api/endpoints';
import type { MemberItem } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { countryOptions } from '../lib/countries';
import { useWorkspace } from '../state/WorkspaceProvider';
import { DataTable } from './DataTable';
import { ConfirmationDialog } from './Modal';
import { ChangePasswordForm, PasswordBreachCheck } from './PasswordTools';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, LoadingState, Select, StatusBadge, Toggle } from './ui';
import { TwoFactorSettings } from './TwoFactorSettings';
import { ChangeEmail } from './ChangeEmail';

const REASONS: Record<string, string> = {
  breached_password: 'Password found in a breach', exposed_email: 'Email confirmed in an exposure', owner_request: 'Requested by Owner',
};

export function WorkspaceProfileForm() {
  const { t, locale } = useI18n();
  const { notify } = useToast();
  const { bump } = useWorkspace();
  const profile = useApi(() => api.profile(), []);
  const action = useAction();
  const [form, setForm] = useState({ company: '', industry: '', country: '', size: '', website: '' });
  useEffect(() => {
    const p = profile.data;
    if (p) setForm({ company: p.company, industry: p.industry ?? '', country: p.country ?? '', size: p.size ?? '', website: p.website ?? '' });
  }, [profile.data]);
  const p = profile.data;
  if (profile.error) return <ErrorState message={profile.error.message} onRetry={profile.reload} />;
  if (!p) return <LoadingState />;
  const save = async () => {
    const result = await action.run(() => api.saveProfile({
      company: form.company.trim(), industry: form.industry || null, country: form.country || null,
      size: form.size || null, website: form.website.trim() || null,
    }));
    if (result.ok) {
      notify('success', t('Workspace profile saved.'));
      bump();
    } else notify('error', t(result.error.fields.length ? 'Check the highlighted fields.' : result.error.message));
  };
  const disabled = !p.can_manage;
  return (
    <ChartCard title={t('Workspace profile')} subtitle={t('Used for reports and to tailor monitoring recommendations.')} testId="profile-form">
      <div className="grid gap-4 md:grid-cols-2">
        <FormInput label={t('Company name')} value={form.company} maxLength={120} disabled={disabled}
          onChange={(e) => setForm({ ...form, company: e.target.value })} />
        <FormInput label={t('Website')} value={form.website} maxLength={200} disabled={disabled} placeholder="https://company.com"
          onChange={(e) => setForm({ ...form, website: e.target.value })} hint={t('Must start with https://')} />
        <Select label={t('Industry')} value={form.industry} disabled={disabled} onChange={(e) => setForm({ ...form, industry: e.target.value })}
          options={[{ value: '', label: '—' }, ...p.industries.map((v) => ({ value: v, label: t(v) }))]} />
        <Select label={t('Country')} value={form.country} disabled={disabled} onChange={(e) => setForm({ ...form, country: e.target.value })}
          options={[{ value: '', label: '—' }, ...countryOptions(locale)]} />
        <Select label={t('Employees')} value={form.size} disabled={disabled} onChange={(e) => setForm({ ...form, size: e.target.value })}
          options={[{ value: '', label: '—' }, ...p.sizes.map((v) => ({ value: v, label: v }))]} />
      </div>
      {p.can_manage && (
        <button type="button" className="ex-btn-primary mt-5" onClick={save} disabled={action.pending || !form.company.trim()} data-testid="save-profile">
          <Save className="h-4 w-4" aria-hidden="true" /> {t('Save profile')}
        </button>
      )}
    </ChartCard>
  );
}

export function SecuritySettings() {
  const { t } = useI18n();
  const { notify } = useToast();
  const members = useApi(() => api.members(), []);
  const action = useAction();
  const [target, setTarget] = useState<MemberItem | null>(null);
  const [removing, setRemoving] = useState<MemberItem | null>(null);
  const require = async () => {
    if (!target) return;
    const result = await action.run(() => api.requirePasswordChange(target.id));
    setTarget(null);
    if (result.ok) {
      notify('success', t('{email} must change their password at the next request.', { email: target.email }));
      members.reload();
    } else notify('error', t(result.error.message));
  };
  const remove = async () => {
    if (!removing) return;
    const result = await action.run(() => api.removeMember(removing.id));
    setRemoving(null);
    if (result.ok) {
      notify('success', t('{email} was removed from the workspace.', { email: removing.email }));
      members.reload();
    } else notify('error', t(result.error.message));
  };
  const requireMfa = async (value: boolean) => {
    const result = await action.run(() => api.setMfaPolicy(value));
    if (result.ok) notify('success', value ? t('Every member must now use two-factor sign-in.') : t('Two-factor sign-in is optional again.'));
    else notify('error', t(result.error.message));
    members.reload();
  };
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
      <TwoFactorSettings onEnabled={members.reload} />
      <ChartCard title={t('Change your password')} subtitle={t('Other sessions are signed out after the change.')}>
        <ChangePasswordForm onDone={() => notify('success', t('Password changed.'))} />
      </ChartCard>
      <ChangeEmail />
      <ChartCard title={t('Password breach check')}>
        <PasswordBreachCheck />
      </ChartCard>
      <ChartCard className="xl:col-span-2" title={t('Member password status')}
        subtitle={t('A member must change their password when it is found in a breach at sign-in, when their address is confirmed in an exposure, or when an Owner requests it.')}>
        {members.error && <ErrorState message={members.error.message} onRetry={members.reload} />}
        {!members.data && !members.error && <LoadingState />}
        {members.data?.can_manage && (
          <div className="mb-4 flex flex-wrap items-center gap-3 rounded border border-ink-700 bg-[var(--ex-th)] px-4 py-3" data-testid="mfa-policy">
            <Toggle checked={Boolean(members.data.require_mfa)} onChange={requireMfa} disabled={action.pending}
              label={t('Require two-factor sign-in for every member')} />
            <span className="text-xs text-zinc-400">{t('Members without it are asked to set it up before they can continue.')}</span>
          </div>
        )}
        {members.data && (
          <DataTable caption={t('Member password status')} rows={members.data.items} rowKey={(m) => m.id} testId="members-security" columns={[
            { key: 'email', header: t('Email'), render: (m) => <span className="block max-w-[260px] truncate">{m.email}{m.you ? ` (${t('you')})` : ''}</span> },
            { key: 'role', header: t('Role'), render: (m) => t(m.role) },
            { key: 'mfa', header: t('Two-factor sign-in'), hideBelow: 'md', render: (m) => (
              <StatusBadge label={m.mfa_enabled ? t('On') : t('Off')} tone={m.mfa_enabled ? 'success' : 'neutral'} dot />) },
            { key: 'state', header: t('Status'), render: (m) => m.must_change_password
              ? <StatusBadge label={REASONS[m.reason ?? ''] ?? 'Password change required'} tone="warning" dot />
              : <StatusBadge label="No action needed" tone="success" dot /> },
            ...(members.data.can_manage ? [{ key: 'action', header: '', className: 'text-right', render: (m: MemberItem) => (
              m.you ? null : (
                <span className="flex flex-wrap justify-end gap-2">
                  {!m.must_change_password && (
                    <button type="button" className="ex-btn-secondary px-2.5 py-1.5 text-xs" onClick={() => setTarget(m)}>
                      <KeyRound className="h-3.5 w-3.5" aria-hidden="true" /> {t('Require password change')}
                    </button>
                  )}
                  <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs text-crimson-400" onClick={() => setRemoving(m)}
                    data-testid={`remove-member-${m.id}`}>
                    <UserMinus className="h-3.5 w-3.5" aria-hidden="true" /> {t('Remove')}
                  </button>
                </span>)) }] : []),
          ]} />
        )}
      </ChartCard>
      <ConfirmationDialog open={Boolean(target)} title={t('Require password change')} pending={action.pending}
        message={t('{email} will be asked to change their password before doing anything else, and their other sessions will end after the change.', { email: target?.email ?? '' })}
        confirmLabel={t('Require password change')} onConfirm={require} onCancel={() => setTarget(null)} />
      <ConfirmationDialog open={Boolean(removing)} title={t('Remove member')} danger pending={action.pending}
        message={t('{email} loses access immediately: every session ends and they can no longer sign in. Their reviews and investigation history stay; open investigations assigned to them move to you.', { email: removing?.email ?? '' })}
        confirmLabel={t('Remove member')} onConfirm={remove} onCancel={() => setRemoving(null)} />
    </div>
  );
}
