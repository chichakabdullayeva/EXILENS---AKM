import {
  Activity, AlertTriangle, ArrowLeft, BellRing, Building2, CheckCircle2, DatabaseBackup, History, LayoutDashboard, LogOut, Mail,
  Menu,
  Radar, Satellite, ShieldAlert, ShieldCheck, Skull, Trash2, UserPlus, Users, X, XCircle, type LucideIcon,
} from 'lucide-react';
import { useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, NavLink, Route, Routes } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { PlatformAdminItem, PlatformWorkspace } from '../api/types';
import { Brand } from '../components/Brand';
import { AuditLog } from '../components/AuditLog';
import { ChecksChart, FindingsTimeline } from '../components/Charts';
import { DataTable } from '../components/DataTable';
import { LanguageSelector } from '../components/LanguageSelector';
import { ThemeSelector } from '../components/ThemeSelector';
import { ConfirmationDialog } from '../components/Modal';
import { PlatformBackups } from '../components/PlatformBackups';
import { PlatformDarkweb } from '../components/PlatformDarkweb';
import { PlatformIntelSources } from '../components/PlatformIntelSources';
import { PlatformCatalog } from '../components/PlatformCatalog';
import { PlatformSettings } from '../components/PlatformSettings';
import { PlatformSourceHealth } from '../components/PlatformSourceHealth';
import { useToast } from '../components/Toast';
import { ChartCard, EmptyState, ErrorState, FormInput, LoadingState, MetricCard, MetricStrip, Notice, PageHeader, StatusBadge } from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';

const NAV: { to: string; label: string; icon: LucideIcon; id: string }[] = [
  { to: '/admin', label: 'Dashboard', icon: LayoutDashboard, id: 'dashboard' },
  { to: '/admin/workspaces', label: 'Workspaces', icon: Building2, id: 'workspaces' },
  { to: '/admin/monitoring', label: 'Monitoring', icon: Radar, id: 'monitoring' },
  { to: '/admin/health', label: 'Source health', icon: Activity, id: 'health' },
  { to: '/admin/access', label: 'Email and sign-in', icon: Mail, id: 'access' },
  { to: '/admin/admins', label: 'Administrators', icon: ShieldCheck, id: 'admins' },
  { to: '/admin/darkweb', label: 'Dark web sources', icon: Skull, id: 'darkweb' },
  { to: '/admin/intel', label: 'Intelligence sources', icon: Satellite, id: 'intel' },
  { to: '/admin/backups', label: 'Backups', icon: DatabaseBackup, id: 'backups' },
  { to: '/admin/audit', label: 'Audit log', icon: History, id: 'audit' },
];

const SETUP_LABELS: Record<string, string> = {
  encryption: 'Credential encryption', email: 'Email (Resend)', google: 'Google sign-in', telegram: 'Telegram collection',
  breach_check: 'Known data breaches', github_search: 'GitHub code search', brave_search: 'Brave web search',
  telegram_discovery: 'Telegram channel discovery',
};

function Dashboard() {
  const { t, formatDate, formatNumber } = useI18n();
  const board = useApi(() => api.platformDashboard(), []);
  if (board.error) return <ChartCard title={t('Dashboard')}><ErrorState message={board.error.message} onRetry={board.reload} /></ChartCard>;
  if (!board.data) return <LoadingState />;
  const d = board.data;
  const minutes = d.worker_last_seen ? (Date.now() - new Date(d.worker_last_seen).getTime()) / 60000 : null;
  const workerTone = minutes === null ? 'danger' : minutes <= 15 ? 'success' : 'warning';
  return (
    <div className="space-y-4" data-testid="admin-dashboard">
      <MetricStrip columns={6}>
        <MetricCard label={t('Workspaces')} value={formatNumber(d.totals.workspaces)} />
        <MetricCard label={t('Accounts')} value={formatNumber(d.totals.accounts)} />
        <MetricCard label={t('Verified domains')} value={formatNumber(d.totals.verified_domains)} />
        <MetricCard label={t('Findings in the last 7 days')} value={formatNumber(d.totals.findings_week)} />
        <MetricCard label={t('High risk in the last 7 days')} value={formatNumber(d.totals.high_week)} emphasis />
        <MetricCard label={t('Catalog sources')} value={formatNumber(d.totals.catalog_sources)} />
      </MetricStrip>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <ChartCard title={t('Findings across all workspaces')} subtitle={t('Last 14 days, by risk (demo data excluded).')}>
          <FindingsTimeline points={d.findings_by_day} height={240} />
        </ChartCard>
        <ChartCard title={t('Source checks')} subtitle={t('Last 14 days: succeeded and failed checks run by the worker.')}>
          <ChecksChart points={d.checks_by_day} height={268} />
        </ChartCard>
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <ChartCard title={t('System health')}>
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-3 rounded border border-ink-700 bg-[var(--ex-th)] px-4 py-3">
              <span className="text-sm text-zinc-300">{t('Worker last active')}</span>
              <StatusBadge dot tone={workerTone} label={d.worker_last_seen ? formatDate(d.worker_last_seen) : t('Never')} />
            </div>
            <div className="rounded border border-ink-700 bg-[var(--ex-th)] px-4 py-3 text-sm" data-testid="admin-operations">
              <span className="flex items-center gap-2 text-zinc-300"><BellRing className="h-4 w-4 text-zinc-400" aria-hidden="true" />{t('Operations alerts')}</span>
              <span className="mt-1 block text-xs text-zinc-400">
                {d.operations.watch
                  ? t('{emails} email recipients, {chats} Telegram chats; external heartbeat: {heartbeat}.', {
                    emails: d.operations.email_recipients, chats: d.operations.telegram_chats,
                    heartbeat: d.operations.heartbeat_url ? t('on') : t('off') })
                  : t('Off on this server.')}
              </span>
              {(d.operations.worker_stopped || d.operations.failing_checks > 0) && (
                <span className="mt-2 block text-xs text-crimson-400">
                  {d.operations.worker_stopped ? t('Reported: the worker stopped.') : t('Reported: {count} automatic checks failing.', { count: d.operations.failing_checks })}
                </span>
              )}
            </div>
            <ul className="divide-y divide-ink-700" data-testid="admin-setup">
              {Object.entries(d.setup).map(([name, ready]) => (
                <li key={name} className="flex items-center justify-between py-2 text-sm">
                  <span className="text-zinc-300">{t(SETUP_LABELS[name] ?? name)}</span>
                  {ready ? <CheckCircle2 className="h-4 w-4 text-emerald-400" aria-label={t('Ready')} />
                    : <XCircle className="h-4 w-4 text-zinc-500" aria-label={t('Not configured')} />}
                </li>
              ))}
            </ul>
          </div>
        </ChartCard>
        <ChartCard title={t('Failing checks')}>
          {d.operations.failing_jobs.length > 0 && (
            <ul className="mb-3 space-y-3" data-testid="failing-jobs">
              {d.operations.failing_jobs.map((job) => (
                <li key={job.key} className="rounded border border-crimson-500/30 bg-crimson-500/5 px-3 py-2 text-sm">
                  <span className="flex items-center gap-2 text-zinc-100">
                    <AlertTriangle className="h-4 w-4 text-crimson-400" aria-hidden="true" />
                    <span className="ex-mono truncate">{job.key}</span>
                  </span>
                  <span className="mt-1 block text-xs text-zinc-400">
                    {t('{count} failures in a row', { count: job.failures })}{job.error ? ` · ${job.error}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {d.failing_sources.length ? (
            <ul className="space-y-3">
              {d.failing_sources.map((source) => (
                <li key={source.location} className="rounded border border-crimson-500/30 bg-crimson-500/5 px-3 py-2 text-sm">
                  <span className="flex items-center gap-2 text-zinc-100"><AlertTriangle className="h-4 w-4 text-crimson-400" aria-hidden="true" />{source.label}</span>
                  <span className="mt-1 block truncate text-xs text-zinc-400">{source.error ?? source.location}</span>
                </li>
              ))}
            </ul>
          ) : !d.operations.failing_jobs.length && <EmptyState icon={CheckCircle2} title={t('Every catalog source is working.')} />}
        </ChartCard>
        <ChartCard title={t('Recent sign-ups')}>
          {d.recent_signups.length ? (
            <ul className="divide-y divide-ink-700">
              {d.recent_signups.map((item) => (
                <li key={`${item.workspace}-${item.owner}`} className="py-2.5 text-sm">
                  <span className="block truncate text-zinc-100">{item.workspace}</span>
                  <span className="flex justify-between gap-2 text-xs text-zinc-400">
                    <span className="truncate">{item.owner}</span><span className="ex-mono shrink-0">{item.joined ? formatDate(item.joined, false) : '—'}</span>
                  </span>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon={Users} title={t('No sign-ups yet.')} />}
        </ChartCard>
      </div>
    </div>
  );
}

function Workspaces() {
  const { t, formatDate, formatNumber } = useI18n();
  const { notify } = useToast();
  const list = useApi(() => api.platformWorkspaces(), []);
  const action = useAction();
  const [query, setQuery] = useState('');
  const [deleting, setDeleting] = useState<PlatformWorkspace | null>(null);
  const remove = async () => {
    if (!deleting) return;
    const result = await action.run(() => api.deletePlatformWorkspace(deleting.id, deleting.name));
    setDeleting(null);
    if (result.ok) { notify('success', t('Workspace deleted.')); list.reload(); }
    else notify('error', t(result.error.message));
  };
  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (list.data?.items ?? []).filter((row) => !needle || row.name.toLowerCase().includes(needle)
      || (row.owner ?? '').toLowerCase().includes(needle));
  }, [list.data, query]);
  return (
    <ChartCard title={t('Workspaces')} subtitle={t('Every customer workspace, its size and its activity. Findings themselves stay inside each workspace.')}
      testId="admin-workspaces">
      {list.error && <ErrorState message={list.error.message} onRetry={list.reload} />}
      {!list.data && !list.error && <LoadingState />}
      {list.data && (
        <div className="space-y-4">
          <FormInput label={t('Search workspaces')} value={query} maxLength={120} onChange={(e) => setQuery(e.target.value)}
            placeholder={t('Company or owner email')} className="max-w-md" />
          <DataTable caption={t('Workspaces')} rows={rows} rowKey={(row) => row.id}
            empty={<EmptyState icon={Building2} title={t('No workspaces match.')} />}
            columns={[
              { key: 'name', header: t('Workspace'), render: (row) => <span className="block max-w-[240px] truncate text-zinc-100">{row.name}</span> },
              { key: 'owner', header: t('Owner'), hideBelow: 'md', render: (row) => <span className="block max-w-[240px] truncate">{row.owner ?? '—'}</span> },
              { key: 'members', header: t('Members'), hideBelow: 'lg', render: (row) => formatNumber(row.members) },
              { key: 'domains', header: t('Verified domains'), render: (row) => formatNumber(row.verified_domains) },
              { key: 'findings', header: t('Findings'), hideBelow: 'sm', render: (row) => formatNumber(row.findings) },
              { key: 'week', header: t('Last 7 days'), hideBelow: 'lg', render: (row) => formatNumber(row.findings_week) },
              { key: 'joined', header: t('Joined'), hideBelow: 'lg', render: (row) => <span className="ex-mono text-zinc-400">{row.joined ? formatDate(row.joined, false) : '—'}</span> },
              { key: 'action', header: '', className: 'text-right', render: (row) => (
                <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs text-crimson-400" onClick={() => setDeleting(row)}
                  disabled={action.pending} aria-label={t('Delete workspace {name}', { name: row.name })} data-testid="delete-workspace">
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> {t('Delete')}
                </button>) },
            ]} />
        </div>
      )}
      <ConfirmationDialog open={Boolean(deleting)} title={t('Delete workspace')} danger pending={action.pending}
        requireText={deleting?.name}
        message={t('{name} will be permanently deleted: {members} accounts, {domains} verified domains and {findings} findings, with investigations, integrations and its audit log. Its members are signed out at once. This cannot be undone.',
          { name: deleting?.name ?? '', members: deleting?.members ?? 0, domains: deleting?.verified_domains ?? 0, findings: deleting?.findings ?? 0 })}
        confirmLabel={t('Delete workspace')} onConfirm={remove} onCancel={() => setDeleting(null)} />
    </ChartCard>
  );
}

function Admins() {
  const { t } = useI18n();
  const { notify } = useToast();
  const list = useApi(() => api.platformAdmins(), []);
  const action = useAction();
  const [items, setItems] = useState<PlatformAdminItem[] | null>(null);
  const [email, setEmail] = useState('');
  const [removing, setRemoving] = useState<PlatformAdminItem | null>(null);
  const rows = items ?? list.data?.items ?? [];

  const add = async (event: FormEvent) => {
    event.preventDefault();
    const result = await action.run(() => api.addPlatformAdmin(email.trim()));
    if (result.ok) { setItems(result.value.items); setEmail(''); notify('success', t('Administrator added.')); }
    else notify('error', t(result.error.message));
  };
  const remove = async () => {
    if (!removing) return;
    const result = await action.run(() => api.removePlatformAdmin(removing.account_id));
    setRemoving(null);
    if (result.ok) { setItems(result.value.items); notify('success', t('Administrator removed.')); }
    else notify('error', t(result.error.message));
  };

  return (
    <ChartCard title={t('Platform administrators')} testId="admin-admins"
      subtitle={t('Administrators manage provider keys, email, Google sign-in and the monitoring catalog for every workspace. Access is tied to the account, so it survives an email change.')}>
      {list.error && <ErrorState message={list.error.message} onRetry={list.reload} />}
      {!list.data && !list.error && <LoadingState />}
      {list.data && (
        <div className="space-y-5">
          <DataTable caption={t('Platform administrators')} rows={rows} rowKey={(item) => item.account_id} columns={[
            { key: 'email', header: t('Email'), render: (item) => <span className="block max-w-[320px] truncate">{item.email}{item.you ? ` (${t('you')})` : ''}</span> },
            { key: 'source', header: t('Added by'), render: (item) => (
              <StatusBadge label={item.environment ? t('Server setting') : t('Admin panel')} tone={item.environment ? 'info' : 'neutral'} />) },
            { key: 'action', header: '', className: 'text-right', render: (item) => (item.environment ? null : (
              <button type="button" className="ex-btn-ghost px-2.5 py-1.5 text-xs text-crimson-400" onClick={() => setRemoving(item)}
                disabled={action.pending}>
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> {t('Remove')}
              </button>)) },
          ]} />
          <form className="grid gap-3 border-t border-ink-700 pt-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-end" onSubmit={add}>
            <FormInput label={t('Email of an existing account')} type="email" value={email} maxLength={254}
              onChange={(e) => setEmail(e.target.value)} data-testid="admin-email" />
            <button type="submit" className="ex-btn-primary h-[42px]" disabled={action.pending || !email.trim()} data-testid="admin-add">
              <UserPlus className="h-4 w-4" aria-hidden="true" /> {t('Add administrator')}
            </button>
          </form>
          <Notice>{t('Turn on two-factor sign-in for every administrator account: these accounts can change keys used by all workspaces.')}</Notice>
        </div>
      )}
      <ConfirmationDialog open={Boolean(removing)} title={t('Remove administrator')} danger pending={action.pending}
        message={t('{email} will no longer manage the platform. Their workspace account is not affected.', { email: removing?.email ?? '' })}
        confirmLabel={t('Remove administrator')} onConfirm={remove} onCancel={() => setRemoving(null)} />
    </ChartCard>
  );
}

function Monitoring() {
  const [catalogVersion, setCatalogVersion] = useState(0);
  return (
    <div className="space-y-4">
      <PlatformSettings section="monitoring" onCatalogChange={() => setCatalogVersion((v) => v + 1)} />
      <PlatformCatalog key={catalogVersion} />
    </div>
  );
}

function Page({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  const { t } = useI18n();
  return <><PageHeader title={t(title)} subtitle={t(subtitle)} />{children}</>;
}

function AdminNav({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useI18n();
  const { account, logout } = useAuth();
  const item = 'flex w-full items-center gap-2.5 rounded px-2 py-[5px] text-[13px] transition-colors';
  return (
    <nav className="flex h-full flex-col px-2.5 py-3" aria-label={t('Admin console navigation')}>
      <p className="mb-1.5 px-2 font-mono text-[10.5px] uppercase tracking-[0.14em] text-zinc-500">{t('Platform')}</p>
      <ul className="space-y-px">
        {NAV.map((entry) => (
          <li key={entry.id}>
            <NavLink to={entry.to} end onClick={onNavigate} data-testid={`admin-nav-${entry.id}`}
              className={({ isActive }) => `relative ${item} ${isActive
                ? 'bg-ink-750 font-medium text-white before:absolute before:-left-2.5 before:inset-y-0.5 before:w-[2px] before:bg-accent-500 [&>svg]:text-accent-400'
                : 'text-zinc-300 hover:bg-ink-800 hover:text-white'}`}>
              <entry.icon className="h-4 w-4 shrink-0 text-zinc-500" strokeWidth={1.75} aria-hidden="true" />{t(entry.label)}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="mt-auto border-t border-ink-700 pt-2">
        <p className="truncate px-2 pb-1.5 font-mono text-[11px] text-zinc-500" title={account?.email}>{account?.email}</p>
        <Link to="/overview" onClick={onNavigate} className={`${item} text-zinc-300 hover:bg-ink-800 hover:text-white`} data-testid="admin-to-workspace">
          <ArrowLeft className="h-4 w-4 text-zinc-500" strokeWidth={1.75} aria-hidden="true" />{t('Open my workspace')}
        </Link>
        <button type="button" onClick={() => void logout()} data-testid="admin-sign-out" className={`${item} text-zinc-400 hover:bg-ink-800 hover:text-white`}>
          <LogOut className="h-4 w-4 text-zinc-500" strokeWidth={1.75} aria-hidden="true" />{t('Sign out')}
        </button>
      </div>
    </nav>
  );
}

/** The platform Admin Console: its own layout and navigation, separate from every customer workspace. */
export default function AdminConsole() {
  const { t } = useI18n();
  const { platformAdmin, logout } = useAuth();
  const [menu, setMenu] = useState(false);
  if (!platformAdmin) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ex-page)] px-4" data-testid="admin-denied">
        <div className="ex-card max-w-md p-8 text-center">
          <ShieldAlert className="mx-auto h-10 w-10 text-crimson-400" aria-hidden="true" />
          <h1 className="mt-4 text-xl font-semibold text-white">{t('This account cannot open the admin console')}</h1>
          <p className="mt-2 text-sm text-zinc-400">{t('Sign in with a platform administrator account.')}</p>
          <div className="mt-6 flex justify-center gap-2">
            <Link to="/overview" className="ex-btn-secondary">{t('Open my workspace')}</Link>
            <button type="button" className="ex-btn-ghost" onClick={() => void logout()}>{t('Sign out')}</button>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="min-h-screen bg-[var(--ex-page)]" data-testid="page-admin">
      <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-t-2 border-b-ink-700 border-t-accent-500 bg-[var(--ex-chrome)] px-3 sm:px-4">
        <button type="button" className="ex-btn-ghost p-1.5 lg:hidden" onClick={() => setMenu(true)} aria-label={t('Open navigation')}>
          <Menu className="h-5 w-5" />
        </button>
        <Link to="/admin" className="flex items-center gap-3">
          <Brand compact />
          <span className="h-4 w-px bg-ink-600" aria-hidden="true" />
          <span className="rounded-sm border border-accent-500/50 px-1.5 font-mono text-[10.5px] uppercase tracking-[0.12em] text-accent-300">
            {t('Admin console')}
          </span>
        </Link>
        <span className="ml-auto flex items-center gap-2">
          <ThemeSelector />
          <LanguageSelector />
        </span>
      </header>
      {menu && (
        <div className="fixed inset-0 z-40 bg-black/70 lg:hidden" role="dialog" aria-modal="true" aria-label={t('Admin console navigation')}>
          <div className="h-full w-64 border-r border-ink-700 bg-[var(--ex-chrome)]">
            <div className="flex justify-end p-2">
              <button type="button" className="ex-btn-ghost p-1.5" onClick={() => setMenu(false)} aria-label={t('Close navigation')}><X className="h-5 w-5" /></button>
            </div>
            <AdminNav onNavigate={() => setMenu(false)} />
          </div>
        </div>
      )}
      <div className="flex">
        <aside className="sticky top-12 hidden h-[calc(100vh-3rem)] w-[220px] shrink-0 overflow-y-auto border-r border-ink-700 bg-[var(--ex-chrome)] lg:block">
          <AdminNav />
        </aside>
        <div className="min-w-0 flex-1">
        <main className="px-4 pb-12 pt-4 sm:px-6 lg:pt-5">
          <Routes>
            <Route index element={<Page title="Dashboard" subtitle="Health and activity of the whole platform."><Dashboard /></Page>} />
            <Route path="workspaces" element={<Page title="Workspaces" subtitle="Customers using EXILENS."><Workspaces /></Page>} />
            <Route path="monitoring" element={<Page title="Monitoring" subtitle="Search providers, Telegram discovery and the shared catalog."><Monitoring /></Page>} />
            <Route path="health" element={<Page title="Source health" subtitle="Whether every scheduled source completes on time, with failures, rate limits and the alert backlog."><PlatformSourceHealth /></Page>} />
            <Route path="access" element={<Page title="Email and sign-in" subtitle="Transactional email and Google sign-in for every workspace."><PlatformSettings section="access" onCatalogChange={() => undefined} /></Page>} />
            <Route path="admins" element={<Page title="Administrators" subtitle="Who can manage the platform."><Admins /></Page>} />
            <Route path="darkweb" element={<Page title="Dark web sources" subtitle="Ransomware.live (only with the owner's written approval) and reviewed onion pages read through Tor."><PlatformDarkweb /></Page>} />
            <Route path="intel" element={<Page title="Intelligence sources" subtitle="Phishing feeds, the Common Crawl index and social sources that need an operator account."><PlatformIntelSources /></Page>} />
            <Route path="backups" element={<Page title="Backups" subtitle="Encrypted backups of the whole database, downloaded or copied off-site every day."><PlatformBackups /></Page>} />
            <Route path="audit" element={<Page title="Audit log" subtitle="Changes to the platform catalog, providers and administrators."><AuditLog scope="platform" /></Page>} />
            <Route path="*" element={<Navigate to="/admin" replace />} />
          </Routes>
        </main>
        </div>
      </div>
    </div>
  );
}
