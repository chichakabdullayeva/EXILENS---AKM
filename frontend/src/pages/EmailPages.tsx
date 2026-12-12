import { Turnstile } from '../components/Turnstile';
import { CheckCircle2, Loader2, MailCheck, XCircle } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import { ApiError } from '../api/client';
import { AuthenticationLayout } from '../components/Shell';
import { useToast } from '../components/Toast';
import { FormInput, Notice } from '../components/ui';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';
import { PasswordField } from './AuthPages';

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function message(err: unknown) {
  return err instanceof ApiError ? err.message : 'Something went wrong. Try again.';
}

/** Opened from the verification email; works signed in or out. */
export function VerifyEmailPage() {
  const { t } = useI18n();
  const { status, refresh } = useAuth();
  const [params] = useSearchParams();
  const [state, setState] = useState<'pending' | 'done' | 'failed'>('pending');
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;   // the link is single use: never confirm twice (React strict mode)
    started.current = true;
    api.verifyEmail(params.get('token') ?? '')
      .then(async () => {
        setState('done');
        if (status === 'authenticated') await refresh().catch(() => undefined);
      })
      .catch((err) => { setState('failed'); setError(message(err)); });
  }, [params, refresh, status]);
  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 text-center sm:p-7" data-testid="verify-email">
        {state === 'pending' && <Loader2 className="mx-auto h-8 w-8 animate-spin text-zinc-400" aria-hidden="true" />}
        {state === 'done' && (
          <>
            <CheckCircle2 className="mx-auto h-8 w-8 text-emerald-400" aria-hidden="true" />
            <h1 className="mt-4 text-xl font-semibold text-white">{t('Email address confirmed')}</h1>
            <Link to={status === 'authenticated' ? '/overview' : '/login'} className="ex-btn-primary mt-6 inline-flex">
              {status === 'authenticated' ? t('Open EXILENS') : t('Sign in')}
            </Link>
          </>
        )}
        {state === 'failed' && (
          <>
            <XCircle className="mx-auto h-8 w-8 text-crimson-400" aria-hidden="true" />
            <h1 className="mt-4 text-xl font-semibold text-white">{t('The link did not work')}</h1>
            <p className="mt-2 text-sm text-zinc-400">{t(error ?? '')}</p>
            <Link to="/login" className="ex-btn-secondary mt-6 inline-flex">{t('Sign in')}</Link>
          </>
        )}
      </section>
    </AuthenticationLayout>
  );
}

/** Shown instead of the workspace until the address is confirmed. */
export function VerifyEmailPendingPage() {
  const { t } = useI18n();
  const { notify } = useToast();
  const { account, logout, refresh } = useAuth();
  const [pending, setPending] = useState(false);
  const resend = async () => {
    setPending(true);
    try {
      await api.resendVerification();
      notify('success', t('We sent the email again.'));
    } catch (err) {
      notify('error', t(message(err)));
    } finally {
      setPending(false);
    }
  };
  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" data-testid="verify-email-pending">
        <MailCheck className="h-9 w-9 text-crimson-400" aria-hidden="true" />
        <h1 className="mt-4 text-xl font-semibold text-white">{t('Confirm your email address')}</h1>
        <p className="mt-2 text-sm leading-6 text-zinc-300">
          {t('We sent a confirmation link to {email}. Open it to start using EXILENS. Check the spam folder if it does not arrive.', { email: account?.email ?? '' })}
        </p>
        <div className="mt-6 flex flex-col gap-2">
          <button type="button" className="ex-btn-primary" onClick={() => void refresh().catch(() => undefined)}>{t('I have confirmed it')}</button>
          <button type="button" className="ex-btn-secondary" onClick={resend} disabled={pending} data-testid="verify-resend">
            {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Send the email again')}
          </button>
          <button type="button" className="ex-btn-ghost" onClick={() => void logout()}>{t('Sign out')}</button>
        </div>
      </section>
    </AuthenticationLayout>
  );
}

export function ForgotPasswordPage() {
  const { t } = useI18n();
  const [email, setEmail] = useState('');
  const [turnstileKey, setTurnstileKey] = useState<string | null>(null);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  useEffect(() => { api.authOptions().then((o) => setTurnstileKey(o.turnstile_site_key ?? null)).catch(() => undefined); }, []);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!EMAIL.test(email.trim())) { setError(t('Enter a valid email address.')); return; }
    if (turnstileKey && !turnstileToken) { setError(t('Complete the check that you are human, then try again.')); return; }
    setError(null);
    setPending(true);
    try {
      await api.forgotPassword(email.trim(), turnstileToken);
      setSent(true);
    } catch (err) {
      setError(t(message(err)));
    } finally {
      setPending(false);
    }
  };
  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" data-testid="forgot-password">
        <h1 className="text-xl font-semibold text-white">{t('Reset your password')}</h1>
        {sent ? (
          <div className="mt-4"><Notice tone="success">{t('If an account uses this address, we sent a link to reset the password. It is valid for one hour.')}</Notice></div>
        ) : (
          <form className="mt-5 space-y-4" onSubmit={submit} noValidate>
            <FormInput label={t('Email')} type="email" autoComplete="username" value={email} maxLength={254}
              onChange={(e) => setEmail(e.target.value)} error={error} data-testid="forgot-email" />
            {turnstileKey && <Turnstile siteKey={turnstileKey} onToken={setTurnstileToken} />}
            <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending} data-testid="forgot-submit">
              {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Email me a reset link')}
            </button>
          </form>
        )}
        <p className="mt-5 text-center text-[13px]"><Link to="/login" className="text-accent-400 hover:text-accent-300">{t('Back to sign in')}</Link></p>
      </section>
    </AuthenticationLayout>
  );
}

export function ResetPasswordPage() {
  const { t } = useI18n();
  const [params] = useSearchParams();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [pending, setPending] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (password.length < 12 || password.length > 256) next.password = t('Use a password of 12 to 256 characters.');
    if (confirm !== password) next.confirm = t('The passwords do not match.');
    setErrors(next);
    setError(null);
    if (Object.keys(next).length) return;
    setPending(true);
    try {
      await api.resetPassword(params.get('token') ?? '', password);
      setDone(true);
    } catch (err) {
      setError(t(message(err)));
    } finally {
      setPending(false);
    }
  };
  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" data-testid="reset-password">
        <h1 className="text-xl font-semibold text-white">{t('Choose a new password')}</h1>
        {done ? (
          <>
            <div className="mt-4"><Notice tone="success">{t('Password changed. Every session was signed out.')}</Notice></div>
            <Link to="/login" className="ex-btn-primary mt-6 inline-flex w-full justify-center">{t('Sign in')}</Link>
          </>
        ) : (
          <form className="mt-5 space-y-4" onSubmit={submit} noValidate>
            <PasswordField label={t('New password')} value={password} onChange={setPassword} autoComplete="new-password"
              error={errors.password} hint={t('12 to 256 characters.')} testId="reset-password-new" />
            <PasswordField label={t('Confirm password')} value={confirm} onChange={setConfirm} autoComplete="new-password"
              error={errors.confirm} testId="reset-password-confirm" />
            {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300">{error}</p>}
            <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending} data-testid="reset-submit">
              {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Save the new password')}
            </button>
          </form>
        )}
      </section>
    </AuthenticationLayout>
  );
}

/** Opened from the link sent to the new address; every session ends, so the user signs in with the new address. */
export function ConfirmEmailChangePage() {
  const { t } = useI18n();
  const { status, logout } = useAuth();
  const [params] = useSearchParams();
  const [state, setState] = useState<'pending' | 'done' | 'failed'>('pending');
  const [email, setEmail] = useState('');
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    api.confirmEmailChange(params.get('token') ?? '')
      .then(async (r) => {
        setEmail(r.email);
        setState('done');
        if (status === 'authenticated') await logout().catch(() => undefined);   // the server already ended it
      })
      .catch((err) => { setState('failed'); setError(message(err)); });
  }, [params, status, logout]);
  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 text-center sm:p-7" data-testid="confirm-email-change">
        {state === 'pending' && <Loader2 className="mx-auto h-8 w-8 animate-spin text-zinc-400" aria-hidden="true" />}
        {state === 'done' && (
          <>
            <CheckCircle2 className="mx-auto h-8 w-8 text-emerald-400" aria-hidden="true" />
            <h1 className="mt-4 text-xl font-semibold text-white">{t('Email address changed')}</h1>
            <p className="mt-2 text-sm text-zinc-400">{t('Sign in with {email}.', { email })}</p>
            <Link to="/login" className="ex-btn-primary mt-6 inline-flex">{t('Sign in')}</Link>
          </>
        )}
        {state === 'failed' && (
          <>
            <XCircle className="mx-auto h-8 w-8 text-crimson-400" aria-hidden="true" />
            <h1 className="mt-4 text-xl font-semibold text-white">{t('The link did not work')}</h1>
            <p className="mt-2 text-sm text-zinc-400">{t(error ?? '')}</p>
            <Link to="/login" className="ex-btn-secondary mt-6 inline-flex">{t('Sign in')}</Link>
          </>
        )}
      </section>
    </AuthenticationLayout>
  );
}
