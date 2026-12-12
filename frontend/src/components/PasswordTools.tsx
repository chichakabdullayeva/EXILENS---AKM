import { Eye, EyeOff, KeyRound, Loader2, ShieldAlert, ShieldCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import { useI18n } from '../i18n/I18nProvider';
import { countInRange, sha1Upper } from '../lib/crypto';
import { useAuth } from '../state/AuthProvider';
import { Notice } from './ui';

function SecretInput({ label, value, onChange, autoComplete, testId }: {
  label: string; value: string; onChange: (v: string) => void; autoComplete: string; testId: string;
}) {
  const { t } = useI18n();
  const [visible, setVisible] = useState(false);
  return (
    <div>
      <label htmlFor={testId} className="ex-label">{label}</label>
      <div className="relative">
        <input id={testId} data-testid={testId} type={visible ? 'text' : 'password'} className="ex-input pr-11" value={value}
          onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} maxLength={256} />
        <button type="button" onClick={() => setVisible(!visible)} aria-pressed={visible}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-md p-2 text-zinc-400 hover:text-white"
          aria-label={visible ? t('Hide password') : t('Show password')}>
          {visible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
        </button>
      </div>
    </div>
  );
}

/** Change the signed-in account's password. Used on the forced-change screen and in Settings. */
export function ChangePasswordForm({ onDone }: { onDone?: () => void }) {
  const { t } = useI18n();
  const { changePassword } = useAuth();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (next.length < 12) return setError(t('Use a password of 12 to 256 characters.'));
    if (next !== confirm) return setError(t('The passwords do not match.'));
    setPending(true);
    try {
      await changePassword(current, next);
      setCurrent('');
      setNext('');
      setConfirm('');
      onDone?.();
    } catch (err) {
      setError(t(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
    } finally {
      setPending(false);
    }
  };

  return (
    <form className="space-y-4" onSubmit={submit} noValidate data-testid="change-password-form">
      <SecretInput label={t('Current password')} value={current} onChange={setCurrent} autoComplete="current-password" testId="pw-current" />
      <SecretInput label={t('New password')} value={next} onChange={setNext} autoComplete="new-password" testId="pw-new" />
      <SecretInput label={t('Confirm password')} value={confirm} onChange={setConfirm} autoComplete="new-password" testId="pw-confirm" />
      <p className="text-xs text-zinc-400">{t('12 to 256 characters. Passwords found in known breaches are refused.')}</p>
      {error && <p role="alert" className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 text-sm text-crimson-300">{error}</p>}
      <button type="submit" className="ex-btn-primary" disabled={pending || !current || !next} data-testid="pw-submit">
        {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Change password')}
      </button>
    </form>
  );
}

/**
 * Pwned Passwords check with k-anonymity: SHA-1 is computed in the browser, only its first five characters
 * are sent, and the comparison with the returned suffixes happens here.
 */
export function PasswordBreachCheck() {
  const { t, formatNumber } = useI18n();
  const [password, setPassword] = useState('');
  const [result, setResult] = useState<{ count: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const check = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setResult(null);
    setPending(true);
    try {
      const hash = await sha1Upper(password);
      const body = await api.passwordRange(hash.slice(0, 5));
      setResult({ count: countInRange(body, hash) });
    } catch (err) {
      setError(t(err instanceof ApiError ? err.message : 'Something went wrong. Try again.'));
    } finally {
      setPending(false);
      setPassword('');
    }
  };

  return (
    <form className="space-y-4" onSubmit={check} data-testid="password-check">
      <p className="text-sm text-zinc-300">
        {t('Check whether a password appears in known data breaches. The password never leaves your browser: only the first 5 characters of its SHA-1 hash are sent.')}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-[240px] flex-1">
          <SecretInput label={t('Password to check')} value={password} onChange={setPassword} autoComplete="off" testId="pw-check-input" />
        </div>
        <button type="submit" className="ex-btn-secondary h-[42px]" disabled={pending || !password}>
          {pending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <KeyRound className="h-4 w-4" aria-hidden="true" />}
          {t('Check password')}
        </button>
      </div>
      {result && (result.count > 0 ? (
        <Notice tone="danger" title={t('Found in data breaches')}>
          <span className="inline-flex items-center gap-2"><ShieldAlert className="h-4 w-4" aria-hidden="true" />
            {t('This password appeared {count} times in known breaches. Change it everywhere it is used.', { count: formatNumber(result.count) })}</span>
        </Notice>
      ) : (
        <Notice tone="success" title={t('Not found in known breaches')}>
          <span className="inline-flex items-center gap-2"><ShieldCheck className="h-4 w-4" aria-hidden="true" />
            {t('This does not prove the password is strong; use a long, unique password.')}</span>
        </Notice>
      ))}
      {error && <Notice tone="warning">{error}</Notice>}
    </form>
  );
}
