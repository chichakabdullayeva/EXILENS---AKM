import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { setCsrfToken, setPasswordChangeHandler, setUnauthorizedHandler } from '../api/client';
import { api, type RegisterBody } from '../api/endpoints';
import type { Account, SessionInfo } from '../api/types';

type Status = 'loading' | 'anonymous' | 'authenticated';

interface AuthValue {
  status: Status;
  account: Account | null;
  expired: boolean;
  /** The server requires a password change before any other request is allowed. */
  mustChangePassword: boolean;
  /** False until the address is confirmed (only when the server sends verification email). */
  emailVerified: boolean;
  /** The workspace requires two-factor sign-in and this account has not set it up. */
  mfaSetupRequired: boolean;
  acceptInvitation: (token: string, password: string) => Promise<void>;
  /** Signs in with a session returned by another flow (Google sign-up). */
  adopt: (session: SessionInfo) => void;
  refresh: () => Promise<void>;
  /** The account may manage the automatic monitoring catalog (EXILENS_PLATFORM_ADMINS). */
  platformAdmin: boolean;
  /** Resolves to a challenge token when the account uses two-factor sign-in, otherwise null (signed in). */
  login: (email: string, password: string) => Promise<string | null>;
  completeMfa: (challenge: string, code: string) => Promise<void>;
  register: (body: RegisterBody) => Promise<void>;
  changePassword: (current: string, next: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>('loading');
  const [account, setAccount] = useState<Account | null>(null);
  const [expired, setExpired] = useState(false);
  const [mustChangePassword, setMustChange] = useState(false);
  const [platformAdmin, setPlatformAdmin] = useState(false);
  const [emailVerified, setEmailVerified] = useState(true);
  const [mfaSetupRequired, setMfaSetupRequired] = useState(false);

  const accept = useCallback((session: SessionInfo) => {
    setCsrfToken(session.csrf);
    setAccount(session.account);
    setMustChange(Boolean(session.must_change_password));
    setPlatformAdmin(Boolean(session.platform_admin));
    setEmailVerified(session.email_verified !== false);
    setMfaSetupRequired(Boolean(session.mfa_setup_required));
    setExpired(false);
    setStatus('authenticated');
  }, []);

  const reset = useCallback((wasExpired: boolean) => {
    setCsrfToken(null);
    setAccount(null);
    setMustChange(false);
    setPlatformAdmin(false);
    setExpired(wasExpired);
    setStatus('anonymous');
  }, []);

  useEffect(() => {
    let active = true;
    api.session().then((session) => active && accept(session)).catch(() => active && reset(false));
    setUnauthorizedHandler(() => reset(true));
    setPasswordChangeHandler(() => setMustChange(true));
    return () => {
      active = false;
      setUnauthorizedHandler(null);
      setPasswordChangeHandler(null);
    };
  }, [accept, reset]);

  const value = useMemo<AuthValue>(() => ({
    status,
    account,
    expired,
    mustChangePassword,
    emailVerified,
    mfaSetupRequired,
    acceptInvitation: async (token, password) => accept(await api.acceptInvitation(token, password)),
    adopt: accept,
    refresh: async () => accept(await api.session()),
    platformAdmin,
    login: async (email, password) => {
      const result = await api.login(email, password);
      if ('mfa_required' in result) return result.challenge;
      accept(result);
      return null;
    },
    completeMfa: async (challenge, code) => accept(await api.loginMfa(challenge, code)),
    register: async (body) => accept(await api.register(body)),
    changePassword: async (current, next) => accept(await api.changePassword(current, next)),
    logout: async () => {
      try {
        await api.logout();
      } finally {
        reset(false);
      }
    },
  }), [status, account, expired, mustChangePassword, emailVerified, mfaSetupRequired, platformAdmin, accept, reset]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside AuthProvider');
  return value;
}
