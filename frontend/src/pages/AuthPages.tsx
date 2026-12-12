import { Turnstile } from '../components/Turnstile';
import { Eye, EyeOff, Loader2, LockKeyhole, ShieldCheck, Eye as EyeIcon } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import { GoogleButton, OrDivider } from '../components/GoogleButton';
import { AuthenticationLayout } from '../components/Shell';
import { FormInput, Notice, Select } from '../components/ui';
import { ChangePasswordForm } from '../components/PasswordTools';
import { countryOptions } from '../lib/countries';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';

export function PasswordField({ label, value, onChange, autoComplete, error, hint, testId }: {
  label: string; value: string; onChange: (value: string) => void; autoComplete: string; error?: string | null;
  hint?: string; testId: string;
}) {
  const { t } = useI18n();
  const [visible, setVisible] = useState(false);
  return (
    <div>
      <label htmlFor={testId} className="ex-label">{label}</label>
      <div className="relative">
        <input id={testId} data-testid={testId} type={visible ? 'text' : 'password'} className="ex-input pr-11" value={value}
          onChange={(event) => onChange(event.target.value)} autoComplete={autoComplete} required maxLength={256}
          aria-invalid={error ? true : undefined} aria-describedby={error ? `${testId}-error` : hint ? `${testId}-hint` : undefined} />
        <button type="button" onClick={() => setVisible(!visible)}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-md p-2 text-zinc-400 hover:text-white"
          aria-label={visible ? t('Hide password') : t('Show password')} aria-pressed={visible}>
          {visible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
        </button>
      </div>
      {hint && !error && <p id={`${testId}-hint`} className="mt-1.5 text-xs text-zinc-400">{hint}</p>}
      {error && <p id={`${testId}-error`} className="mt-1.5 text-xs text-crimson-400">{error}</p>}
    </div>
  );
}

export function TrustPoints() {
  const { t } = useI18n();
  const points = [
    { icon: ShieldCheck, label: 'Approved public sources only' },
    { icon: EyeIcon, label: 'Evidence is masked by default' },
    { icon: LockKeyhole, label: 'Every workspace is isolated' },
  ];
  return (
    <ul className="mt-4 space-y-1.5 px-1 text-xs text-zinc-400 lg:hidden">
      {points.map((point) => (
        <li key={point.label} className="flex items-center gap-2">
          <point.icon className="h-3.5 w-3.5 shrink-0 text-zinc-500" aria-hidden="true" />
          {t(point.label)}
        </li>
      ))}
    </ul>
  );
}

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function LoginPage({ variant = 'workspace' }: { variant?: 'workspace' | 'admin' } = {}) {
  const { t } = useI18n();
  const isAdmin = variant === 'admin';
  const { login, completeMfa, expired } = useAuth();
  const [challenge, setChallenge] = useState<string | null>(null);
  const [resetAvailable, setResetAvailable] = useState(false);
  const [googleAvailable, setGoogleAvailable] = useState(false);
  useEffect(() => {
    api.authOptions().then((o) => { setResetAvailable(o.email); setGoogleAvailable(Boolean(o.google)); }).catch(() => undefined);
    // Google sign-in for an account with two-factor sign-in returns here with the code step in the fragment.
    const fragment = new URLSearchParams(window.location.hash.slice(1));
    if (fragment.get('mfa')) {
      setChallenge(fragment.get('mfa'));
      window.history.replaceState(null, '', window.location.pathname);
    }
    const failure = new URLSearchParams(window.location.search).get('error');
    if (failure) setError(failure === 'google_unavailable' ? t('Google sign-in is not configured on this server.') : t('Google sign-in did not complete. Try again.'));
  }, [t]);
  const [code, setCode] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [emailError, setEmailError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!EMAIL.test(email.trim())) {
      setEmailError(t('Enter a valid email address.'));
      return;
    }
    setEmailError(null);
    setPending(true);
    try {
      const pendingChallenge = await login(email.trim(), password);
      if (pendingChallenge) {
        setPassword('');
        setCode('');
        setChallenge(pendingChallenge);
      }
    } catch (err) {
      setPassword('');
      setError(err instanceof ApiError && err.status === 401
        ? t('Sign-in failed. Check the email and password, or wait 15 minutes after repeated failures.')
        : t(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
    } finally {
      setPending(false);
    }
  };

  const verify = async (event: FormEvent) => {
    event.preventDefault();
    if (!challenge) return;
    setError(null);
    setPending(true);
    try {
      await completeMfa(challenge, code.trim());
    } catch (err) {
      setCode('');
      const message = err instanceof ApiError ? err.message : 'Something went wrong. Try again.';
      if (message === 'The sign-in step expired. Sign in again.') setChallenge(null);
      setError(t(message));
    } finally {
      setPending(false);
    }
  };

  if (challenge) {
    return (
      <AuthenticationLayout>
        <section className="ex-card p-6 sm:p-7" aria-labelledby="mfa-title" data-testid="login-mfa">
          <h1 id="mfa-title" className="text-xl font-semibold text-white">{t('Two-factor sign-in')}</h1>
          <p className="mt-1.5 text-sm text-zinc-400">{t('Enter the 6-digit code from your authenticator app, or one of your recovery codes.')}</p>
          <form className="mt-5 space-y-4" onSubmit={verify} noValidate>
            <FormInput label={t('Authentication code')} value={code} maxLength={20} autoComplete="one-time-code"
              inputMode="text" autoFocus onChange={(event) => setCode(event.target.value)} data-testid="login-code" />
            {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300" data-testid="login-error">{error}</p>}
            <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending || code.trim().length < 6} data-testid="login-verify">
              {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
              {t('Verify')}
            </button>
            <button type="button" className="ex-btn-ghost w-full" onClick={() => { setChallenge(null); setError(null); }}>
              {t('Back to sign in')}
            </button>
          </form>
        </section>
        <TrustPoints />
      </AuthenticationLayout>
    );
  }

  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" aria-labelledby="login-title">
        {isAdmin && (
          <span className="mb-3 inline-block rounded-sm border border-accent-500/50 px-1.5 font-mono text-[10.5px] uppercase tracking-[0.12em] text-accent-300"
            data-testid="admin-login-badge">{t('Admin console')}</span>
        )}
        <h1 id="login-title" className="text-xl font-semibold text-white">{isAdmin ? t('Platform administration') : t('Sign in')}</h1>
        <p className="mt-1.5 text-sm text-zinc-400">{isAdmin ? t('For EXILENS platform administrators only. Customers sign in to their workspace.') : t('Sign in to your EXILENS workspace.')}</p>
        {expired && <div className="mt-4"><Notice tone="warning">{t('Your session has expired. Sign in again.')}</Notice></div>}
        <form className="mt-5 space-y-4" onSubmit={submit} noValidate>
          <FormInput label={t('Email')} type="email" autoComplete="username" value={email} required maxLength={254}
            onChange={(event) => setEmail(event.target.value)} placeholder="name@company.example" error={emailError}
            data-testid="login-email" />
          <PasswordField label={t('Password')} value={password} onChange={setPassword} autoComplete="current-password"
            testId="login-password" />
          {resetAvailable && (
            <p className="-mt-2 text-right text-xs">
              <Link to="/forgot-password" className="text-zinc-400 hover:text-white" data-testid="login-forgot">{t('Forgot password?')}</Link>
            </p>
          )}
          {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300" data-testid="login-error">{error}</p>}
          <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending || !password} data-testid="login-submit">
            {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
            {t('Sign in')}
          </button>
        </form>
        {googleAvailable && !isAdmin && <><OrDivider /><GoogleButton label="Continue with Google" /></>}
        {isAdmin ? (
          <p className="mt-5 text-center text-[13px] text-zinc-400">
            <Link to="/login" className="font-medium text-accent-400 hover:text-accent-300">{t('Workspace sign-in')}</Link>
          </p>
        ) : (
          <p className="mt-5 text-center text-[13px] text-zinc-400">
            {t('New to EXILENS?')}{' '}
            <Link to="/register" className="font-medium text-accent-400 hover:text-accent-300">{t('Create a workspace')}</Link>
          </p>
        )}
      </section>
      {!isAdmin && <TrustPoints />}
    </AuthenticationLayout>
  );
}

const INDUSTRIES = ['Finance', 'Government', 'Healthcare', 'Education', 'Retail', 'Technology', 'Telecommunications',
  'Energy', 'Manufacturing', 'Other'];
const SIZES = ['1-10', '11-50', '51-250', '251-1000', '1000+'];
const DOMAIN = /^(?=.{3,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/i;

export function RegisterPage() {
  const { t, locale } = useI18n();
  const { register } = useAuth();
  const [domain, setDomain] = useState('');
  const [industry, setIndustry] = useState('');
  const [country, setCountry] = useState('AZ');
  const [size, setSize] = useState('');
  const [company, setCompany] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [accepted, setAccepted] = useState(false);
  const [googleAvailable, setGoogleAvailable] = useState(false);
  const [turnstileKey, setTurnstileKey] = useState<string | null>(null);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  useEffect(() => {
    api.authOptions().then((o) => { setGoogleAvailable(Boolean(o.google)); setTurnstileKey(o.turnstile_site_key ?? null); })
      .catch(() => undefined);
  }, []);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (!company.trim() || company.trim().length > 120) next.company = t('Enter a company name of up to 120 characters.');
    if (!EMAIL.test(email.trim())) next.email = t('Enter a valid email address.');
    if (password.length < 12 || password.length > 256) next.password = t('Use a password of 12 to 256 characters.');
    if (confirm !== password) next.confirm = t('The passwords do not match.');
    if (domain.trim() && !DOMAIN.test(domain.trim().replace(/\.$/, ''))) next.domain = t('Enter a domain such as company.com.');
    if (!accepted) next.terms = t('Accept the Terms of Service and Privacy Policy to continue.');
    if (turnstileKey && !turnstileToken) next.turnstile = t('Complete the check that you are human, then try again.');
    setErrors(next);
    setError(null);
    if (Object.keys(next).length) return;
    setPending(true);
    try {
      await register({
        company: company.trim(), email: email.trim(), password, domain: domain.trim() || null,
        industry: industry || null, country: country || null, size: size || null, accept_terms: accepted,
        turnstile_token: turnstileToken,
      });
    } catch (err) {
      setError(t(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
    } finally {
      setPending(false);
    }
  };

  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" aria-labelledby="register-title">
        <h1 id="register-title" className="text-xl font-semibold text-white">{t('Create a workspace')}</h1>
        <p className="mt-1.5 text-sm text-zinc-400">
          {t('You become the workspace Owner. After sign-in, register your domain in Assets and verify it with a DNS TXT record.')}
        </p>
        <form className="mt-5 space-y-4" onSubmit={submit} noValidate>
          <FormInput label={t('Company name')} autoComplete="organization" value={company} maxLength={120}
            onChange={(event) => setCompany(event.target.value)} error={errors.company} data-testid="register-company" />
          <FormInput label={t('Primary domain')} value={domain} maxLength={253} placeholder="company.com" autoComplete="off"
            onChange={(event) => setDomain(event.target.value)} error={errors.domain} data-testid="register-domain"
            hint={t('Optional. Added as a Critical asset; you verify it with a DNS TXT record after sign-in.')} />
          <div className="grid gap-3 sm:grid-cols-3">
            <Select label={t('Industry')} value={industry} onChange={(e) => setIndustry(e.target.value)} data-testid="register-industry"
              options={[{ value: '', label: '—' }, ...INDUSTRIES.map((v) => ({ value: v, label: t(v) }))]} />
            <Select label={t('Country')} value={country} onChange={(e) => setCountry(e.target.value)}
              options={[{ value: '', label: '—' }, ...countryOptions(locale)]} />
            <Select label={t('Employees')} value={size} onChange={(e) => setSize(e.target.value)}
              options={[{ value: '', label: '—' }, ...SIZES.map((v) => ({ value: v, label: v }))]} />
          </div>
          <FormInput label={t('Owner email')} type="email" autoComplete="email" value={email} maxLength={254}
            onChange={(event) => setEmail(event.target.value)} placeholder="name@company.example" error={errors.email}
            data-testid="register-email" />
          <PasswordField label={t('Password')} value={password} onChange={setPassword} autoComplete="new-password"
            error={errors.password} hint={t('12 to 256 characters.')} testId="register-password" />
          <PasswordField label={t('Confirm password')} value={confirm} onChange={setConfirm} autoComplete="new-password"
            error={errors.confirm} testId="register-confirm" />
          <div>
            <label className="flex items-start gap-2.5 text-sm text-zinc-300">
              <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-crimson-600" checked={accepted}
                onChange={(event) => setAccepted(event.target.checked)} data-testid="register-terms"
                aria-invalid={errors.terms ? true : undefined} aria-describedby={errors.terms ? 'register-terms-error' : undefined} />
              <span>
                {/* One translatable sentence; the placeholders become links, so word order follows each language. */}
                {t('I agree to the {terms} and the {privacy}.').split(/(\{terms\}|\{privacy\})/).map((part, index) => (
                  part === '{terms}' ? <Link key={index} to="/terms" target="_blank" className="text-accent-400 underline hover:text-accent-300">{t('Terms of Service')}</Link>
                    : part === '{privacy}' ? <Link key={index} to="/privacy" target="_blank" className="text-accent-400 underline hover:text-accent-300">{t('Privacy Policy')}</Link>
                      : part
                ))}
              </span>
            </label>
            {errors.terms && <p id="register-terms-error" className="mt-1.5 text-xs text-crimson-400">{errors.terms}</p>}
          </div>
          {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300" data-testid="register-error">{error}</p>}
          {turnstileKey && <Turnstile siteKey={turnstileKey} onToken={setTurnstileToken} />}
          {errors.turnstile && <p className="text-sm text-crimson-400" role="alert">{errors.turnstile}</p>}
          <button type="submit" className="ex-btn-primary w-full py-2.5" disabled={pending} data-testid="register-submit">
            {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
            {t('Create workspace')}
          </button>
        </form>
        {googleAvailable && <><OrDivider /><GoogleButton label="Sign up with Google" /></>}
        <p className="mt-5 text-center text-[13px] text-zinc-400">
          {t('Already have an account?')}{' '}
          <Link to="/login" className="font-medium text-accent-400 hover:text-accent-300">{t('Sign in')}</Link>
        </p>
      </section>
      <TrustPoints />
    </AuthenticationLayout>
  );
}

/** Shown instead of the workspace while the server requires a password change. */
export function ForcedPasswordChangePage() {
  const { t } = useI18n();
  const { logout, account } = useAuth();
  return (
    <AuthenticationLayout>
      <section className="ex-card p-6 sm:p-7" aria-labelledby="forced-title" data-testid="forced-password-change">
        <h1 id="forced-title" className="text-xl font-semibold text-white">{t('Change your password to continue')}</h1>
        <div className="mt-4">
          <Notice tone="warning">
            {t('Your password must be changed: it was found in a known data breach, your address was confirmed in an exposure, or your workspace Owner requested it. Other sessions will be signed out.')}
          </Notice>
        </div>
        <p className="mt-4 text-sm text-zinc-400">{account?.email}</p>
        <div className="mt-4"><ChangePasswordForm /></div>
        <button type="button" className="ex-btn-ghost mt-4 w-full" onClick={() => void logout()}>{t('Sign out')}</button>
      </section>
    </AuthenticationLayout>
  );
}
