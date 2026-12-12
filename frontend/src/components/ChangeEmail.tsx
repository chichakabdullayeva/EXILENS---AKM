import { Mail } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { api } from '../api/endpoints';
import { useAction } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';
import { useToast } from './Toast';
import { ChartCard, FormInput, Notice } from './ui';

/** Change the signed-in account's email: current password, then a confirmation link to the new address. */
export function ChangeEmail() {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const { account } = useAuth();
  const action = useAction();
  const [available, setAvailable] = useState<boolean | null>(null);
  const [pending, setPending] = useState<{ new_email: string; expires: string } | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.authOptions().then((o) => setAvailable(o.email)).catch(() => setAvailable(false));
    api.emailChange().then((r) => setPending(r.pending)).catch(() => undefined);
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const result = await action.run(() => api.requestEmailChange(password, email.trim()));
    setPassword('');
    if (result.ok) {
      setPending(result.value.pending);
      setEmail('');
      notify('success', t('We sent a confirmation link to the new address.'));
    } else setError(t(result.error.message));
  };

  return (
    <ChartCard title={t('Email address')} testId="change-email"
      subtitle={t('Your address changes only after you open the confirmation link sent to the new address. You then sign in again.')}>
      <p className="text-sm text-zinc-300">{t('Current address')}: <span className="ex-mono text-white">{account?.email}</span></p>
      {pending && (
        <div className="mt-4"><Notice>{t('Waiting for confirmation of {email} (until {date}).', { email: pending.new_email, date: formatDate(pending.expires) })}</Notice></div>
      )}
      {available === false ? (
        <div className="mt-4"><Notice tone="warning">{t('Email is not configured on this server.')}</Notice></div>
      ) : (
        <form className="mt-4 space-y-3" onSubmit={submit} noValidate>
          <FormInput label={t('New email address')} type="email" value={email} maxLength={254} autoComplete="email"
            onChange={(e) => setEmail(e.target.value)} data-testid="change-email-new" />
          <FormInput label={t('Current password')} type="password" value={password} maxLength={256} autoComplete="current-password"
            onChange={(e) => setPassword(e.target.value)} error={error} data-testid="change-email-password" />
          <button type="submit" className="ex-btn-primary" disabled={action.pending || !email.trim() || !password}
            data-testid="change-email-submit">
            <Mail className="h-4 w-4" aria-hidden="true" /> {t('Send confirmation link')}
          </button>
        </form>
      )}
    </ChartCard>
  );
}
