import { AuditLog } from '../components/AuditLog';
import { FlaskConical, Ticket, UserPlus } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import { DataTable } from '../components/DataTable';
import { TelegramSettings } from '../components/TelegramSettings';
import { WebhookSettings } from '../components/NotificationSettings';
import { TeamInvitations } from '../components/TeamInvitations';
import { SecuritySettings, WorkspaceProfileForm } from '../components/SettingsPanels';
import { useToast } from '../components/Toast';
import { ConfirmationDialog } from '../components/Modal';
import {
  ChartCard, ErrorState, FormInput, LoadingState, Notice, PageHeader, Select, StatusBadge, Tabs, Toggle,
} from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

type Tab = 'profile' | 'team' | 'security' | 'integrations' | 'policies' | 'demo' | 'audit';

function JiraSettings() {
  const { t } = useI18n();
  const { notify } = useToast();
  const status = useApi(() => api.jira(), []);
  const action = useAction();
  const [form, setForm] = useState({ site: '', project: '', email: '', token: '', scoped: true });
  const [key, setKey] = useState('');
  const [confirm, setConfirm] = useState(false);
  const s = status.data;
  const run = async (task: () => Promise<unknown>, success: string) => {
    const result = await action.run(task);
    if (result.ok) notify('success', t(success));
    else notify('error', t(result.error.message));
    status.reload();
    return result.ok;
  };
  return (
    <ChartCard title={t('Jira Cloud integration')} testId="jira-settings" actions={s && <StatusBadge label={s.state} tone={s.tone} dot />}>
      {status.error && <ErrorState message={status.error.message} onRetry={status.reload} />}
      {!s && !status.error && <LoadingState />}
      {s && (
        <div className="space-y-5">
          {s.site && <p className="text-sm text-zinc-300"><Ticket className="mr-2 inline h-4 w-4 text-sky-300" aria-hidden="true" />{s.project} · {s.site}</p>}
          {s.site && !s.managed && <p className="text-xs text-zinc-400">{t('Jira is configured by the EXILENS operator. Save your own connection to replace it.')}</p>}
          {s.managed && s.ready === false && <Notice tone="danger">{t('Jira credential encryption is unavailable. Contact your EXILENS operator.')}</Notice>}
          {s.managed && s.ready && !s.test_key && !s.test_label && (
            <button type="button" className="ex-btn-secondary" disabled={action.pending}
              onClick={() => run(() => api.jiraTest(), 'Jira test ticket created and linked.')}>{t('Create Jira test ticket')}</button>
          )}
          {s.test_key && s.test_url && (
            <a className="inline-flex text-sm text-sky-300 hover:text-sky-200" href={s.test_url} target="_blank" rel="noopener noreferrer">
              {t('Open Jira test ticket')} · {s.test_key}</a>
          )}
          {s.test_label && (
            <div className="space-y-2">
              <p className="text-xs text-zinc-400">{t('Search Jira for this label to verify the ticket.')}</p>
              <code className="ex-mono block rounded bg-ink-750 px-2 py-1">{s.test_label}</code>
              <div className="flex gap-2">
                <input className="ex-input" value={key} onChange={(e) => setKey(e.target.value)} placeholder="SEC-1" maxLength={64} aria-label={t('Jira ticket key')} />
                <button type="button" className="ex-btn-secondary" disabled={action.pending || key.trim().length < 3}
                  onClick={() => run(() => api.verifyJiraTest(key.trim()), 'Jira ticket linked')}>{t('Link Jira ticket')}</button>
              </div>
            </div>
          )}
          <form className="grid gap-3 border-t border-ink-700 pt-4 md:grid-cols-2" onSubmit={async (event) => {
            event.preventDefault();
            const ok = await run(() => api.saveJira({ ...form, site: form.site.trim(), project: form.project.trim(), email: form.email.trim() }),
              'Jira connection saved after verification.');
            setForm((f) => ({ ...f, token: '' }));
            if (ok) setForm({ site: '', project: '', email: '', token: '', scoped: true });
          }}>
            <FormInput label={t('Jira Cloud site URL')} value={form.site} placeholder="https://company.atlassian.net" maxLength={100}
              onChange={(e) => setForm({ ...form, site: e.target.value })} />
            <FormInput label={t('Jira project key')} value={form.project} maxLength={32} onChange={(e) => setForm({ ...form, project: e.target.value })} />
            <FormInput label={t('Atlassian email')} type="email" value={form.email} maxLength={254} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            <FormInput label={t('Jira API token')} type="password" autoComplete="off" value={form.token} maxLength={2048}
              onChange={(e) => setForm({ ...form, token: e.target.value })} hint={t('Stored encrypted. It is never shown again.')} />
            <div className="md:col-span-2"><Toggle checked={form.scoped} onChange={(scoped) => setForm({ ...form, scoped })} label={t('API token has scopes')} /></div>
            <div className="flex flex-wrap gap-2 md:col-span-2">
              <button type="submit" className="ex-btn-primary" disabled={action.pending || !form.site || !form.project || !form.email || !form.token}>
                {t('Save Jira connection')}</button>
              {(s.site || s.managed) && <button type="button" className="ex-btn-danger" onClick={() => setConfirm(true)}>{t('Disconnect Jira')}</button>}
            </div>
          </form>
          <ConfirmationDialog open={confirm} danger title={t('Disconnect Jira')} pending={action.pending}
            message={t('New Jira tickets cannot be created for this workspace until a connection is saved again.')}
            confirmLabel={t('Disconnect Jira')} onCancel={() => setConfirm(false)}
            onConfirm={async () => { setConfirm(false); await run(() => api.disconnectJira(), 'Jira disconnected.'); }} />
        </div>
      )}
    </ChartCard>
  );
}

export default function SettingsPage() {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const { filters, setFilters } = useFilters();
  const { isOwner, version, bump } = useWorkspace();
  const [tab, setTab] = useState<Tab>('profile');
  const settings = useApi(() => api.settings(), [version]);
  const integrations = useApi(() => api.integrations(), [version]);
  const action = useAction();
  const [analyst, setAnalyst] = useState({ email: '', password: '' });
  const [policy, setPolicy] = useState({ category: '', priority: 'High' });
  const [relation, setRelation] = useState({ parent: 0, child: 0, relation: 'operates', reference: '', days: 90 });
  const [budget, setBudget] = useState<number | null>(null);
  const s = settings.data;

  const run = async (task: () => Promise<unknown>, success: string) => {
    const result = await action.run(task);
    if (result.ok) {
      notify('success', t(success));
      bump();
    } else notify('error', t(result.error.message));
    return result.ok;
  };

  return (
    <div data-testid="page-settings">
      <PageHeader title={t('Settings')} subtitle={t('Workspace members, integrations, exposure policies and demo data.')} />
      {settings.error && <div className="ex-card"><ErrorState message={settings.error.message} onRetry={settings.reload} /></div>}
      {!s && !settings.error && <LoadingState />}
      {s && (
        <>
          <Tabs active={tab} onChange={setTab} tabs={[
            { id: 'profile', label: t('Profile') }, { id: 'team', label: t('Team') }, { id: 'security', label: t('Security') },
            { id: 'integrations', label: t('Integrations') },
            { id: 'policies', label: t('Policies') }, { id: 'demo', label: t('Demo data') },
            ...(s.can_manage ? [{ id: 'audit' as const, label: t('Audit log') }] : []),
          ]} />
          {tab === 'audit' && s.can_manage && <AuditLog scope="workspace" />}
          {tab === 'profile' && <WorkspaceProfileForm />}
          {tab === 'security' && <SecuritySettings />}
          {tab === 'team' && (
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <ChartCard title={t('Workspace')}>
                <dl className="space-y-3 text-sm">
                  <div className="flex justify-between gap-3"><dt className="text-zinc-400">{t('Workspace')}</dt><dd className="text-white">{s.company}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-zinc-400">{t('Account')}</dt><dd className="truncate text-white">{s.email}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-zinc-400">{t('Role')}</dt><dd><StatusBadge label={s.role} tone={s.role === 'Owner' ? 'info' : 'neutral'} /></dd></div>
                </dl>
                <p className="mt-4 text-xs leading-5 text-zinc-400">{t('Owners manage assets, sources, integrations, analysts and policies. Analysts triage findings, record attribution decisions and investigation notes, open incidents and export reports.')}</p>
              </ChartCard>
              <ChartCard title={t('Team members')} subtitle={t('{count} members', { count: s.members.length })}>
                <DataTable caption={t('Team members')} rows={s.members} rowKey={(m) => m.email} columns={[
                  { key: 'email', header: t('Email'), render: (m) => <span className="block max-w-[280px] truncate">{m.email}</span> },
                  { key: 'role', header: t('Role'), render: (m) => <StatusBadge label={m.role} tone={m.role === 'Owner' ? 'info' : 'neutral'} /> },
                ]} />
                {s.can_manage && (
                  <TeamInvitations onChanged={bump} fallback={(
                  <form className="mt-5 space-y-3 border-t border-ink-700 pt-4" onSubmit={async (event) => {
                    event.preventDefault();
                    if (await run(() => api.addAnalyst(analyst.email.trim(), analyst.password), 'Analyst added.')) setAnalyst({ email: '', password: '' });
                    else setAnalyst((a) => ({ ...a, password: '' }));
                  }}>
                    <h3 className="text-sm font-semibold text-white">{t('Add an analyst')}</h3>
                    <p className="text-xs text-zinc-400">{t('Email is not configured on this server, so create the account here and share the password through a secure channel.')}</p>
                    <div className="grid gap-3 md:grid-cols-2">
                      <FormInput label={t('Analyst email')} type="email" value={analyst.email} maxLength={254} autoComplete="off"
                        onChange={(e) => setAnalyst({ ...analyst, email: e.target.value })} />
                      <FormInput label={t('Analyst password (12+ characters)')} type="password" value={analyst.password} maxLength={256}
                        autoComplete="new-password" onChange={(e) => setAnalyst({ ...analyst, password: e.target.value })} />
                    </div>
                    <button type="submit" className="ex-btn-primary" disabled={action.pending || !analyst.email || analyst.password.length < 12}>
                      <UserPlus className="h-4 w-4" aria-hidden="true" /> {t('Create analyst')}</button>
                  </form>
                  )} />
                )}
              </ChartCard>
            </div>
          )}
          {tab === 'integrations' && (
            <div className="space-y-4">
              <ChartCard title={t('Integration status')}>
                <ul className="divide-y divide-ink-700">
                  {(integrations.data?.items ?? []).map((row) => (
                    <li key={row.name} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                      <span className="text-zinc-100">{row.name}{row.meta && <span className="ml-2 text-xs text-zinc-400">{row.meta}</span>}</span>
                      <StatusBadge label={row.state} tone={row.tone} dot />
                    </li>
                  ))}
                </ul>
                <p className="mt-3 text-xs text-zinc-400">{t('States reflect stored configuration and recorded deliveries only. Live delivery is never assumed.')}</p>
              </ChartCard>
              {isOwner ? <><WebhookSettings /><TelegramSettings /><JiraSettings /></> : <Notice>{t('Workspace Owners configure integrations.')}</Notice>}
            </div>
          )}
          {tab === 'policies' && (
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <ChartCard title={t('Exposure policies')} subtitle={t('Category priorities override asset priorities when scoring business impact. Each change is versioned.')}>
                <DataTable caption={t('Exposure policies')} rows={s.policies} rowKey={(p) => p.category}
                  empty={<p className="text-sm text-zinc-400">{t('No category policies yet. Asset priorities apply.')}</p>}
                  columns={[
                    { key: 'category', header: t('Category'), render: (p) => t(p.category) },
                    { key: 'priority', header: t('Priority'), render: (p) => t(p.priority) },
                    { key: 'revision', header: t('Revision'), render: (p) => p.revision },
                  ]} />
                {s.can_manage && (
                  <div className="mt-5 grid gap-3 border-t border-ink-700 pt-4 md:grid-cols-[1fr_1fr_auto] md:items-end">
                    <Select label={t('Information category')} value={policy.category || s.categories[0]} onChange={(e) => setPolicy({ ...policy, category: e.target.value })}
                      options={s.categories.map((c) => ({ value: c, label: t(c) }))} />
                    <Select label={t('Category priority')} value={policy.priority} onChange={(e) => setPolicy({ ...policy, priority: e.target.value })}
                      options={s.priorities.map((p) => ({ value: p, label: t(p) }))} />
                    <button type="button" className="ex-btn-primary h-[42px]" disabled={action.pending}
                      onClick={() => run(() => api.savePolicy(policy.category || s.categories[0], policy.priority), 'Category policy saved.')}>
                      {t('Save category policy')}</button>
                  </div>
                )}
              </ChartCard>
              <ChartCard title={t('Asset relationships')} subtitle={t('Expiring, owner-recorded relationships between registered assets.')}>
                <DataTable caption={t('Asset relationships')} rows={s.relations} rowKey={(r) => `${r.from}-${r.relation}-${r.to}`}
                  empty={<p className="text-sm text-zinc-400">{t('No relationships recorded.')}</p>}
                  columns={[
                    { key: 'from', header: t('From asset'), render: (r) => r.from },
                    { key: 'relation', header: t('Relationship'), render: (r) => t(r.relation) },
                    { key: 'to', header: t('To asset'), render: (r) => r.to },
                    { key: 'expires', header: t('Expires UTC'), hideBelow: 'md', render: (r) => formatDate(r.expires, false) },
                  ]} />
                {s.can_manage && s.assets.length >= 2 && (
                  <div className="mt-5 grid gap-3 border-t border-ink-700 pt-4 md:grid-cols-2">
                    <Select label={t('From asset')} value={String(relation.parent || s.assets[0].id)} onChange={(e) => setRelation({ ...relation, parent: Number(e.target.value) })}
                      options={s.assets.map((a) => ({ value: String(a.id), label: a.value }))} />
                    <Select label={t('To asset')} value={String(relation.child || s.assets[1].id)} onChange={(e) => setRelation({ ...relation, child: Number(e.target.value) })}
                      options={s.assets.map((a) => ({ value: String(a.id), label: a.value }))} />
                    <Select label={t('Relationship')} value={relation.relation} onChange={(e) => setRelation({ ...relation, relation: e.target.value })}
                      options={s.relation_types.map((r) => ({ value: r, label: t(r) }))} />
                    <FormInput label={t('Valid for days')} type="number" min={1} max={365} value={relation.days}
                      onChange={(e) => setRelation({ ...relation, days: Number(e.target.value) })} />
                    <FormInput className="md:col-span-2" label={t('Evidence reference (no secrets)')} value={relation.reference} maxLength={200}
                      onChange={(e) => setRelation({ ...relation, reference: e.target.value })} />
                    <div className="md:col-span-2">
                      <button type="button" className="ex-btn-primary" disabled={action.pending || !relation.reference.trim()}
                        onClick={() => run(() => api.saveRelation({ ...relation, parent: relation.parent || s.assets[0].id,
                          child: relation.child || s.assets[1].id, reference: relation.reference.trim() }), 'Relationship saved.')}>
                        {t('Save relationship')}</button>
                    </div>
                  </div>
                )}
              </ChartCard>
              <ChartCard title={t('Monitoring policies')} subtitle={t('Opt-in advisory analysis sends enumerated metadata only to an operator-approved endpoint.')}>
                <p className="text-sm text-zinc-300">{t('AI requests per UTC day (0 disables external analysis)')}: <span className="font-semibold text-white">{s.ai_daily_limit}</span></p>
                {s.can_manage && (
                  <div className="mt-3 flex items-end gap-3">
                    <FormInput className="w-32" label={t('Daily limit')} type="number" min={0} max={100} value={budget ?? s.ai_daily_limit}
                      onChange={(e) => setBudget(Number(e.target.value))} />
                    <button type="button" className="ex-btn-secondary h-[42px]" disabled={action.pending || budget === null}
                      onClick={() => run(() => api.saveBudget(budget ?? 0), 'AI allowance saved.')}>{t('Save AI allowance')}</button>
                  </div>
                )}
              </ChartCard>
            </div>
          )}
          {tab === 'demo' && (
            <ChartCard title={t('Synthetic demo data')}>
              <p className="mb-4 text-sm text-zinc-300">{t('Fictional findings on training.example for training and presentations. They never trigger alerts and are excluded unless shown here.')}</p>
              {s.has_demo ? (
                <Toggle checked={filters.include_demo} onChange={(value) => setFilters({ include_demo: value })} label={t('Show synthetic demo findings')} />
              ) : s.can_manage ? (
                <button type="button" className="ex-btn-secondary" disabled={action.pending} data-testid="settings-load-demo"
                  onClick={() => run(() => api.loadDemo(), 'Synthetic demo data loaded.')}>
                  <FlaskConical className="h-4 w-4" aria-hidden="true" /> {t('Load synthetic demo data')}</button>
              ) : <p className="text-sm text-zinc-400">{t('No synthetic demo data has been loaded.')}</p>}
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
