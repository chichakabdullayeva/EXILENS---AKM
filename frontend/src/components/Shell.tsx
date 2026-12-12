import { Bell, EyeOff, LockKeyhole, LogOut, Menu, ShieldCheck, X, type LucideIcon } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { Brand } from './Brand';
import { GlobalSearch } from './GlobalSearch';
import { DetectionFeed, GridBackdrop } from './MarketingVisuals';
import { LanguageSelector } from './LanguageSelector';
import { ThemeSelector } from './ThemeSelector';
import { ADMIN_ITEM, NAV_GROUPS, NAV_ITEMS } from './navigation';

/** Workspace identity in the top bar. An account belongs to exactly one workspace, so this is an indicator, not a switcher. */
export function WorkspaceIdentity() {
  const { t } = useI18n();
  const { workspace } = useWorkspace();
  const { account } = useAuth();
  const company = workspace?.company ?? account?.company ?? '';
  const role = workspace?.role ?? account?.role ?? '';
  return (
    <span className="flex min-w-0 items-center gap-2 text-[13px]" data-testid="workspace-identity">
      <span className="truncate font-medium text-zinc-100" title={company}>{company}</span>
      {role && <span className="hidden rounded-sm border border-ink-600 px-1.5 text-[11px] text-zinc-400 sm:inline">{t(role)}</span>}
    </span>
  );
}

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useI18n();
  const { workspace } = useWorkspace();
  const { logout, platformAdmin } = useAuth();
  const badges: Record<string, number | undefined> = {
    findings: workspace?.counters.findings,
    alerts: workspace?.counters.pending_alerts || undefined,
  };
  const settings = NAV_ITEMS.find((item) => item.id === 'settings')!;
  const link = (item: (typeof NAV_ITEMS)[number]) => (
    <li key={item.id}>
      <NavLink to={item.path} onClick={onNavigate} data-testid={`nav-${item.id}`}
        className={({ isActive }) => `relative flex items-center gap-2.5 rounded px-2 py-[5px] text-[13px] transition-colors ${
          isActive
            ? 'bg-ink-750 font-medium text-white before:absolute before:-left-2.5 before:inset-y-0.5 before:w-[2px] before:bg-accent-500 [&>svg]:text-accent-400'
            : 'text-zinc-300 hover:bg-ink-800 hover:text-white'
        }`}>
        <item.icon className="h-4 w-4 shrink-0 text-zinc-500" strokeWidth={1.75} aria-hidden="true" />
        <span className="flex-1 truncate">{t(item.label)}</span>
        {badges[item.id] !== undefined && (
          <span className="font-mono text-[11px] tabular-nums text-zinc-500" aria-label={t('{count} items', { count: badges[item.id]! })}>
            {badges[item.id]}
          </span>
        )}
      </NavLink>
    </li>
  );
  return (
    <nav className="flex h-full flex-col px-2.5 py-3" aria-label={t('Workspace navigation')}>
      {NAV_GROUPS.map((group) => (
        <div key={group.label} className="mb-4">
          <p className="mb-1.5 px-2 font-mono text-[10.5px] uppercase tracking-[0.14em] text-zinc-500">{t(group.label)}</p>
          <ul className="space-y-px">{group.ids.map((id) => link(NAV_ITEMS.find((item) => item.id === id)!))}</ul>
        </div>
      ))}
      <div className="mt-auto border-t border-ink-700 pt-2">
        <ul className="space-y-px">
          {platformAdmin && link(ADMIN_ITEM)}
          {link(settings)}
          <li>
            <button type="button" className="flex w-full items-center gap-2.5 rounded px-2 py-[5px] text-[13px] text-zinc-400 hover:bg-ink-800 hover:text-white"
              onClick={() => void logout()} data-testid="sign-out">
              <LogOut className="h-4 w-4 text-zinc-500" strokeWidth={1.75} aria-hidden="true" />
              {t('Sign out')}
            </button>
          </li>
        </ul>
      </div>
    </nav>
  );
}

function AccountMenu() {
  const { t } = useI18n();
  const { account, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => ref.current && !ref.current.contains(event.target as Node) && setOpen(false);
    const escape = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);
  if (!account) return null;
  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="menu"
        aria-label={t('Account menu')} data-testid="account-menu"
        className="flex h-7 w-7 items-center justify-center rounded border border-ink-600 bg-ink-750 text-xs font-medium text-zinc-200 hover:bg-ink-700">
        {account.email[0]?.toUpperCase()}
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-50 mt-2 w-64 rounded-md ex-glass p-1.5 shadow-xl">
          <div className="px-3 py-2">
            <p className="truncate text-sm text-white" title={account.email}>{account.email}</p>
            <p className="text-xs text-zinc-400">{t(account.role)} · {account.company}</p>
          </div>
          <button type="button" role="menuitem" onClick={() => void logout()}
            className="flex w-full items-center gap-2 rounded px-3 py-2 text-sm text-zinc-200 hover:bg-white/5">
            <LogOut className="h-4 w-4" aria-hidden="true" /> {t('Sign out')}
          </button>
        </div>
      )}
    </div>
  );
}

/** The time the whole product reports in (every timestamp is UTC). */
function UtcClock() {
  const { t } = useI18n();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 20_000);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <time dateTime={now.toISOString()} aria-label={t('Current time, UTC')}
      className="hidden border-r border-ink-700 pr-3 font-mono text-xs tabular-nums text-zinc-400 md:block">
      {now.toISOString().slice(11, 16)} UTC
    </time>
  );
}

export function Header({ onMenu }: { onMenu: () => void }) {
  const { t } = useI18n();
  const { workspace } = useWorkspace();
  const pending = workspace?.counters.pending_alerts ?? 0;
  return (
    <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-t-2 border-b-ink-700 border-t-accent-500 bg-[var(--ex-chrome)] px-3 sm:px-4 lg:gap-6">
      <button type="button" className="ex-btn-ghost p-2 lg:hidden" onClick={onMenu} aria-label={t('Open navigation')}>
        <Menu className="h-5 w-5" aria-hidden="true" />
      </button>
      <div className="flex min-w-0 items-center gap-3 lg:min-w-[208px]">
        <Link to="/overview" className="hidden shrink-0 sm:block"><Brand compact /></Link>
        <span className="hidden h-4 w-px bg-ink-600 sm:block" aria-hidden="true" />
        <WorkspaceIdentity />
      </div>
      <div className="mx-auto min-w-0 flex-1 lg:max-w-[580px]">
        <GlobalSearch />
      </div>
      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        <UtcClock />
        <Link to="/alerts" className="relative hidden rounded-md p-2 text-zinc-300 hover:bg-white/5 hover:text-white sm:block"
          aria-label={pending ? t('Alerts: {count} pending deliveries', { count: pending }) : t('Alerts')}>
          <Bell className="h-[18px] w-[18px]" strokeWidth={1.75} aria-hidden="true" />
          {pending > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-crimson-500" aria-hidden="true" />}
        </Link>
        <ThemeSelector />
        <LanguageSelector />
        <AccountMenu />
      </div>
    </header>
  );
}

/** One shared shell for every workspace page: header, sidebar (drawer below lg) and background. */
export function AppShell({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const [menu, setMenu] = useState(false);
  const location = useLocation();
  useEffect(() => setMenu(false), [location.pathname]);
  return (
    <div className="relative min-h-screen bg-[var(--ex-page)]">
      <a href="#main" className="sr-only z-50 rounded bg-accent-500 px-3 py-2 text-snow focus:not-sr-only focus:fixed focus:left-3 focus:top-3">
        {t('Skip to content')}
      </a>
      <Header onMenu={() => setMenu(true)} />
      <div className="relative z-10 flex">
        <aside className="sticky top-12 hidden h-[calc(100vh-3rem)] w-[220px] shrink-0 overflow-y-auto border-r border-ink-700 bg-[var(--ex-chrome)] lg:block">
          <Sidebar />
        </aside>
        {menu && (
          <div className="fixed inset-0 z-50 bg-black/60 lg:hidden" onMouseDown={(e) => e.target === e.currentTarget && setMenu(false)}>
            <aside className="h-full w-[290px] max-w-[86vw] overflow-y-auto ex-glass" role="dialog" aria-modal="true"
              aria-label={t('Workspace navigation')}>
              <div className="flex items-center justify-between px-4 pt-4">
                <Brand />
                <button type="button" className="ex-btn-ghost p-2" onClick={() => setMenu(false)} aria-label={t('Close navigation')}>
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>
              <Sidebar onNavigate={() => setMenu(false)} />
            </aside>
          </div>
        )}
        <main id="main" className="min-w-0 flex-1 px-4 pb-12 pt-4 sm:px-6 lg:pt-5">
          <div className="mx-auto max-w-[1600px]">{children}</div>
        </main>
      </div>
    </div>
  );
}

const AUTH_POINTS: { icon: LucideIcon; label: string }[] = [
  { icon: ShieldCheck, label: 'Approved public sources only' },
  { icon: EyeOff, label: 'Evidence is masked by default' },
  { icon: LockKeyhole, label: 'Every workspace is isolated' },
];

/** Sign-in pages: on wide screens the product panel on the left (claim, example detections, guarantees) and the
 *  form on the right; on phones only the form, under the product's top bar. */
export function AuthenticationLayout({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="min-h-screen bg-[var(--ex-page)] lg:grid lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      <aside className="relative hidden overflow-hidden border-r border-t-2 border-r-ink-700 border-t-accent-500 bg-[var(--ex-chrome)] lg:flex lg:flex-col"
        data-testid="auth-product-panel">
        <GridBackdrop />
        <div className="relative flex flex-1 flex-col px-10 py-8 xl:px-14">
          <p className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-400">
            <span className="h-1.5 w-1.5 bg-accent-500" aria-hidden="true" />{t('Threat intelligence platform')}
          </p>
          <div className="my-auto max-w-[520px] py-10">
            <p className="text-[32px] font-semibold leading-[1.15] tracking-tight text-white xl:text-[36px]">
              {t('See leaked company data before attackers use it')}
            </p>
            <div className="mt-8"><DetectionFeed compact /></div>
            <ul className="mt-8 grid gap-2.5 text-[13px] text-zinc-300">
              {AUTH_POINTS.map((point) => (
                <li key={point.label} className="flex items-center gap-2.5">
                  <point.icon className="h-4 w-4 shrink-0 text-accent-400" strokeWidth={1.75} aria-hidden="true" />{t(point.label)}
                </li>
              ))}
            </ul>
          </div>
          <p className="font-mono text-[11px] text-zinc-500">© 2026 EXILENS</p>
        </div>
      </aside>
      <div className="flex min-h-screen flex-col border-t-2 border-accent-500 lg:border-t-0">
        {/* Above the sign-in card (z-20), so the open language list is never covered on narrow screens. */}
        <header className="relative z-20 flex h-12 items-center justify-end gap-2 px-3 pt-2 sm:px-4">
          <ThemeSelector />
          <LanguageSelector />
        </header>
        <main className="relative z-10 flex flex-1 items-start justify-center px-4 pb-12 pt-6 sm:items-center sm:pt-0">
          <div className="w-full max-w-[400px]">
            {/* The logo heads the form itself, on every screen size. */}
            <Link to="/" className="mb-8 flex w-fit" data-testid="auth-brand"><Brand large /></Link>
            {/* Wide screens: the form sits on the page itself (the product panel frames it), not in a second box. */}
            <div className="lg:[&>section]:border-0 lg:[&>section]:bg-transparent lg:[&>section]:p-0 lg:[&>section]:shadow-none lg:[&>section_h1]:text-2xl">{children}</div>
          </div>
        </main>
        <footer className="flex flex-wrap items-center justify-center gap-x-5 gap-y-1 px-4 py-4 text-xs text-zinc-400">
          <span className="font-mono lg:hidden">© 2026 EXILENS</span>
          <Link to="/terms" className="hover:text-white">{t('Terms of Service')}</Link>
          <Link to="/privacy" className="hover:text-white">{t('Privacy Policy')}</Link>
        </footer>
      </div>
    </div>
  );
}
