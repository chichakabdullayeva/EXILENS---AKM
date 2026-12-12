import { Link as LinkIcon, Loader2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import type { InvitationInfo } from '../api/types';
import { AuthenticationLayout } from '../components/Shell';
import { TwoFactorSettings } from '../components/TwoFactorSettings';
import { FormInput, LoadingState, Notice } from '../components/ui';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';
import { PasswordField } from './AuthPages';

/** Opened from an invitation email: the invitee chooses their own password and joins the workspace. */
export function AcceptInvitationPage() {
  const { t } = useI18n();
  const { acceptInvitation } = useAuth();
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const [info, setInfo] = useState<InvitationInfo | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [accepted, setAccepted] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    api.invitation(token).then(setInfo).catch((err) => setInvalid(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
  }, [token]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (password.length < 12 || password.length > 256) next.password = t('Use a password of 12 to 256 characters.');
    if (confirm !== password) next.confirm = t('The passwords do not match.');
    if (!accepted) next.terms = t('Accept the Terms of Service and Privacy Policy to continue.');
    setErrors(next);
    setError(null);
    if (Object.keys(next).length) return;
    setPending(true);
    try {
      await acceptInvitation(token, password);
    } catch (err) {
      setError(t(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
    } finally {
      setPending(false);
    }
  };

  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" data-testid="accept-invite">
        {!info && !invalid && <LoadingState />}
        {invalid && (
          <>
            <h1 className="text-xl font-semibold text-white">{t('The link did not work')}</h1>
            <div className="mt-4"><Notice tone="warning">{t(invalid)}</Notice></div>
            <Link to="/login" className="ex-btn-secondary mt-6 inline-flex">{t('Sign in')}</Link>
          </>
        )}
        {info && (
          <>
            <h1 className="text-xl font-semibold text-white">{t('Join {company}', { company: info.company })}</h1>
            <p className="mt-1.5 text-sm text-zinc-400">{t('You were invited as {role}. Choose a password for {email}.', { role: t(info.role), email: info.email })}</p>
            <form className="mt-5 space-y-4" onSubmit={submit} noValidate>
              <PasswordField label={t('Password')} value={password} onChange={setPassword} autoComplete="new-password"
                error={errors.password} hint={t('12 to 256 characters.')} testId="invite-password" />
              <PasswordField label={t('Confirm password')} value={confirm} onChange={setConfirm} autoComplete="new-password"
                error={errors.confirm} testId="invite-confirm" />
              <div>
                <label className="flex items-start gap-2.5 text-sm text-zinc-300">
                  <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-crimson-600" checked={accepted}
                    onChange={(e) => setAccepted(e.target.checked)} data-testid="invite-terms" />
                  <span>
                    {t('I agree to the {terms} and the {privacy}.').split(/(\{terms\}|\{privacy\})/).map((part, index) => (
                      part === '{terms}' ? <Link key={index} to="/terms" target="_blank" className="text-crimson-400 underline">{t('Terms of Service')}</Link>
                        : part === '{privacy}' ? <Link key={index} to="/privacy" target="_blank" className="text-crimson-400 underline">{t('Privacy Policy')}</Link>
                          : part))}
                  </span>
                </label>
                {errors.terms && <p className="mt-1.5 text-xs text-crimson-400">{errors.terms}</p>}
              </div>
              {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300">{error}</p>}
              <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending} data-testid="invite-accept">
                {pending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <LinkIcon className="h-4 w-4" aria-hidden="true" />}
                {t('Join the workspace')}
              </button>
            </form>
          </>
        )}
      </section>
    </AuthenticationLayout>
  );
}

/** Shown instead of the workspace while the workspace requires two-factor sign-in and this account has none. */
export function MfaRequiredPage() {
  const { t } = useI18n();
  const { refresh, logout } = useAuth();
  return (
    <div className="min-h-screen bg-[var(--ex-page)] px-4 py-10" data-testid="mfa-required">
      <div className="mx-auto max-w-4xl space-y-5">
        <Notice tone="warning" title={t('Two-factor sign-in is required')}>
          {t('Your workspace requires two-factor sign-in. Set it up below to continue.')}
        </Notice>
        <TwoFactorSettings onEnabled={() => void refresh().catch(() => undefined)} />
        <button type="button" className="ex-btn-ghost" onClick={() => void logout()}>{t('Sign out')}</button>
      </div>
    </div>
  );
}

/** After Google confirmed an address that has no account: name the workspace and accept the terms. */
export function GoogleSignupPage() {
  const { t } = useI18n();
  const { adopt } = useAuth();
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') ?? '');
  const [email, setEmail] = useState<string | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [company, setCompany] = useState('');
  const [domain, setDomain] = useState('');
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    window.history.replaceState(null, '', window.location.pathname);   // keep the token out of history
    api.googleSignup(token).then((r) => setEmail(r.email))
      .catch((err) => setInvalid(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
  }, [token]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!company.trim()) { setError(t('Enter a company name of up to 120 characters.')); return; }
    if (!accepted) { setError(t('Accept the Terms of Service and Privacy Policy to continue.')); return; }
    setError(null);
    setPending(true);
    try {
      adopt(await api.completeGoogleSignup({ token, company: company.trim(), domain: domain.trim() || null, accept_terms: true }));
    } catch (err) {
      setError(t(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
    } finally {
      setPending(false);
    }
  };

  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" data-testid="google-signup">
        {!email && !invalid && <LoadingState />}
        {invalid && (
          <>
            <h1 className="text-xl font-semibold text-white">{t('The link did not work')}</h1>
            <div className="mt-4"><Notice tone="warning">{t(invalid)}</Notice></div>
            <Link to="/register" className="ex-btn-secondary mt-6 inline-flex">{t('Create a workspace')}</Link>
          </>
        )}
        {email && (
          <>
            <h1 className="text-xl font-semibold text-white">{t('Create a workspace')}</h1>
            <p className="mt-1.5 text-sm text-zinc-400">{t('Google confirmed {email}. Name your workspace to finish.', { email })}</p>
            <form className="mt-5 space-y-4" onSubmit={submit} noValidate>
              <FormInput label={t('Company name')} autoComplete="organization" value={company} maxLength={120}
                onChange={(e) => setCompany(e.target.value)} data-testid="google-company" />
              <FormInput label={t('Primary domain')} value={domain} maxLength={253} placeholder="company.com" autoComplete="off"
                onChange={(e) => setDomain(e.target.value)} hint={t('Optional. Added as a Critical asset; you verify it with a DNS TXT record after sign-in.')} />
              <label className="flex items-start gap-2.5 text-sm text-zinc-300">
                <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-crimson-600" checked={accepted}
                  onChange={(e) => setAccepted(e.target.checked)} data-testid="google-terms" />
                <span>
                  {t('I agree to the {terms} and the {privacy}.').split(/(\{terms\}|\{privacy\})/).map((part, index) => (
                    part === '{terms}' ? <Link key={index} to="/terms" target="_blank" className="text-crimson-400 underline">{t('Terms of Service')}</Link>
                      : part === '{privacy}' ? <Link key={index} to="/privacy" target="_blank" className="text-crimson-400 underline">{t('Privacy Policy')}</Link>
                        : part))}
                </span>
              </label>
              {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300">{error}</p>}
              <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending} data-testid="google-create">
                {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Create workspace')}
              </button>
            </form>
          </>
        )}
      </section>
    </AuthenticationLayout>
  );
}
