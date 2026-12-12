import { Copy, KeyRound, ShieldCheck, ShieldOff } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { MfaSetup } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { Modal } from './Modal';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, LoadingState, Notice, StatusBadge } from './ui';

function RecoveryCodes({ codes }: { codes: string[] }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const copy = async () => {
    await navigator.clipboard?.writeText(codes.join('\n')).catch(() => undefined);
    notify('info', t('Recovery codes copied.'));
  };
  return (
    <Notice tone="warning" title={t('Save your recovery codes now')}>
      <p className="mb-3">{t('Each code works once if you lose your phone. They are not shown again.')}</p>
      <ul className="ex-mono grid grid-cols-2 gap-x-6 gap-y-1 text-sm text-zinc-100 sm:grid-cols-5" data-testid="mfa-recovery-codes">
        {codes.map((code) => <li key={code}>{code}</li>)}
      </ul>
      <button type="button" className="ex-btn-ghost mt-3 px-2 py-1 text-xs" onClick={copy}>
        <Copy className="h-3.5 w-3.5" aria-hidden="true" /> {t('Copy')}
      </button>
    </Notice>
  );
}

/** Authenticator-app two-factor sign-in for the signed-in account (every role). */
export function TwoFactorSettings({ onEnabled }: { onEnabled?: () => void } = {}) {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const state = useApi(() => api.mfa(), []);
  const action = useAction();
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [code, setCode] = useState('');
  const [codes, setCodes] = useState<string[] | null>(null);
  const [disabling, setDisabling] = useState(false);
  const [password, setPassword] = useState('');
  const [disableCode, setDisableCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState(false);
  const [regenCode, setRegenCode] = useState('');
  const s = state.data;

  const start = async () => {
    setCodes(null);
    const result = await action.run(() => api.mfaSetup());
    if (result.ok) { setSetup(result.value); setCode(''); setError(null); }
    else notify('error', t(result.error.message));
  };
  const confirm = async () => {
    const result = await action.run(() => api.mfaEnable(code.trim()));
    if (result.ok) {
      setSetup(null);
      setCodes(result.value.recovery_codes ?? null);
      notify('success', t('Two-factor sign-in is on.'));
      state.reload();
      onEnabled?.();
    } else setError(t(result.error.message));
  };
  const regenerate = async () => {
    const result = await action.run(() => api.mfaRecoveryCodes(regenCode.trim()));
    if (result.ok) {
      setRegenerating(false);
      setRegenCode('');
      setCodes(result.value.recovery_codes ?? null);
      state.reload();
    } else setError(t(result.error.message));
  };
  const disable = async () => {
    const result = await action.run(() => api.mfaDisable(password, disableCode.trim()));
    if (result.ok) {
      setDisabling(false);
      setPassword('');
      setDisableCode('');
      setCodes(null);
      notify('success', t('Two-factor sign-in is off.'));
      state.reload();
    } else setError(t(result.error.message));
  };

  return (
    <ChartCard className="xl:col-span-2" title={t('Two-factor sign-in')} testId="mfa-settings"
      subtitle={t('After your password, sign-in asks for a 6-digit code from an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password, Authy).')}
      actions={s && <StatusBadge label={s.enabled ? t('On') : t('Off')} tone={s.enabled ? 'success' : 'warning'} dot />}>
      {state.error && <ErrorState message={state.error.message} onRetry={state.reload} />}
      {!s && !state.error && <LoadingState />}
      {s && (
        <div className="space-y-5">
          {codes && <RecoveryCodes codes={codes} />}
          {s.enabled ? (
            <div className="flex flex-wrap items-center gap-3">
              <p className="mr-auto text-sm text-zinc-300">
                <ShieldCheck className="mr-2 inline h-4 w-4 text-emerald-400" aria-hidden="true" />
                {t('On since {date}. Recovery codes left: {count}.', { date: s.enabled_at ? formatDate(s.enabled_at) : '—', count: s.recovery_remaining })}
              </p>
              <button type="button" className="ex-btn-secondary" onClick={() => { setError(null); setRegenerating(true); }} disabled={action.pending}>
                <KeyRound className="h-4 w-4" aria-hidden="true" /> {t('New recovery codes')}
              </button>
              <button type="button" className="ex-btn-danger" onClick={() => { setError(null); setDisabling(true); }} disabled={action.pending}>
                <ShieldOff className="h-4 w-4" aria-hidden="true" /> {t('Turn off')}
              </button>
            </div>
          ) : setup ? (
            <div className="grid gap-6 md:grid-cols-[200px_minmax(0,1fr)]" data-testid="mfa-setup">
              <img src={`data:image/svg+xml;base64,${btoa(setup.qr_svg)}`} alt={t('QR code for your authenticator app')}
                className="h-[200px] w-[200px] rounded bg-snow p-2" />
              <div className="space-y-4">
                <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-300">
                  <li>{t('Scan the QR code with your authenticator app.')}</li>
                  <li>{t('Enter the 6-digit code it shows.')}</li>
                </ol>
                <p className="text-xs text-zinc-400">{t('Cannot scan? Enter this key manually:')}{' '}
                  <span className="ex-mono break-all text-zinc-200" data-testid="mfa-secret">{setup.secret}</span></p>
                <div className="flex flex-wrap items-end gap-3">
                  <FormInput label={t('Code from the app')} value={code} maxLength={6} inputMode="numeric" autoComplete="one-time-code"
                    onChange={(e) => setCode(e.target.value)} error={error} className="w-48" data-testid="mfa-code" />
                  <button type="button" className="ex-btn-primary h-[42px]" onClick={confirm} disabled={action.pending || code.trim().length !== 6}
                    data-testid="mfa-confirm">
                    {t('Turn on')}
                  </button>
                  <button type="button" className="ex-btn-ghost h-[42px]" onClick={() => setSetup(null)}>{t('Cancel')}</button>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <p className="mr-auto text-sm text-zinc-400">{t('Protects your account even if your password leaks.')}</p>
              <button type="button" className="ex-btn-primary" onClick={start} disabled={action.pending} data-testid="mfa-start">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" /> {t('Set up two-factor sign-in')}
              </button>
            </div>
          )}
        </div>
      )}
      <Modal open={disabling} onClose={() => setDisabling(false)} title={t('Turn off two-factor sign-in')} footer={
        <>
          <button type="button" className="ex-btn-secondary" onClick={() => setDisabling(false)}>{t('Cancel')}</button>
          <button type="button" className="ex-btn-danger" onClick={disable} disabled={action.pending || !password || disableCode.trim().length < 6}>
            {t('Turn off')}
          </button>
        </>}>
        <div className="space-y-4">
          <FormInput label={t('Current password')} type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} />
          <FormInput label={t('Authentication code')} value={disableCode} maxLength={20} autoComplete="one-time-code"
            onChange={(e) => setDisableCode(e.target.value)} hint={t('A code from the app or a recovery code.')} error={error} />
        </div>
      </Modal>
      <Modal open={regenerating} onClose={() => setRegenerating(false)} title={t('New recovery codes')} footer={
        <>
          <button type="button" className="ex-btn-secondary" onClick={() => setRegenerating(false)}>{t('Cancel')}</button>
          <button type="button" className="ex-btn-primary" onClick={regenerate} disabled={action.pending || regenCode.trim().length < 6}>
            {t('New recovery codes')}
          </button>
        </>}>
        <p className="mb-4 text-sm text-zinc-300">{t('The old recovery codes stop working.')}</p>
        <FormInput label={t('Authentication code')} value={regenCode} maxLength={20} autoComplete="one-time-code"
          onChange={(e) => setRegenCode(e.target.value)} hint={t('A code from the app or a recovery code.')} error={error} />
      </Modal>
    </ChartCard>
  );
}
