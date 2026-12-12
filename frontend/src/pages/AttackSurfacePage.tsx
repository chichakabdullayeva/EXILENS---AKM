import { Globe2, MailCheck, Radar, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { AttackSurfaceDomain, EmailCheck, LookalikeItem, SubdomainItem, TakedownRequest } from '../api/types';
import { DataTable } from '../components/DataTable';
import { TakedownModal } from '../components/TakedownModal';
import { useToast } from '../components/Toast';
import { ChartCard, EmptyState, ErrorState, LoadingState, Notice, PageHeader, StatusBadge } from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const STATUS: Record<string, ['success' | 'warning' | 'danger' | 'neutral', string]> = {
  pass: ['success', 'Configured'], warn: ['warning', 'Needs attention'], fail: ['danger', 'Missing or unsafe'], info: ['neutral', 'Optional'],
};
const RECENT_DAYS = 7;

function EmailSecurity({ domain }: { domain: AttackSurfaceDomain }) {
  const { t, formatDate } = useI18n();
  const e = domain.email;
  if (!e) {
    return <EmptyState icon={MailCheck} title={t('Not checked yet.')} description={t('The first check runs within a day after the domain is verified.')} />;
  }
  const rows: [string, EmailCheck, string | null][] = [
    ['SPF', e.spf, e.spf.record ?? null],
    ['DMARC', e.dmarc, e.dmarc.record ?? null],
    ['MTA-STS', e.mta_sts, e.mta_sts.mode ? `mode: ${e.mta_sts.mode}` : null],
    ['TLS-RPT', e.tls_rpt, null],
    ['DKIM', e.dkim, e.dkim.selectors?.length ? e.dkim.selectors.join(', ') : null],
  ];
  return (
    <div className="space-y-3" data-testid="email-security">
      <div className="flex flex-wrap items-center gap-3 text-sm text-zinc-300">
        <span className="ex-mono rounded-md border border-ink-700 bg-[var(--ex-th)] px-2.5 py-1 text-lg text-white" aria-label={t('Grade {grade}', { grade: e.grade })}>{e.grade}</span>
        <span>{e.receives_mail ? t('Receives email at {mx}', { mx: e.mx.slice(0, 2).join(', ') }) : t('No MX record: the domain does not receive email.')}</span>
        {domain.email_checked_at && <span className="text-xs text-zinc-400">{t('Checked {date}', { date: formatDate(domain.email_checked_at) })}</span>}
      </div>
      <ul className="divide-y divide-ink-700">
        {rows.map(([name, check, value]) => {
          const [tone, label] = STATUS[check.status] ?? STATUS.info;
          return (
            <li key={name} className="grid gap-1 py-2.5 sm:grid-cols-[110px_160px_minmax(0,1fr)] sm:items-start sm:gap-3">
              <span className="text-sm font-medium text-white">{name}</span>
              <span><StatusBadge label={label} tone={tone} dot /></span>
              <span className="min-w-0 text-xs text-zinc-400">
                {value && <span className="ex-mono block truncate text-zinc-200" title={value}>{value}</span>}
                {check.hint && <span className="block">{t(check.hint)}</span>}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function isRecent(value: string | null) {
  return !!value && Date.now() - new Date(value).getTime() < RECENT_DAYS * 86_400_000;
}

export default function AttackSurfacePage() {
  const { t, formatShort } = useI18n();
  const { notify } = useToast();
  const { version } = useWorkspace();
  const surface = useApi(() => api.attackSurface(), [version]);
  const action = useAction();
  const [takedown, setTakedown] = useState<{ request: TakedownRequest | null } | null>(null);

  const prepare = async (item: LookalikeItem) => {
    setTakedown({ request: null });
    const result = await action.run(() => api.lookalikeTakedown(item.id));
    if (result.ok) setTakedown({ request: result.value });
    else {
      setTakedown(null);
      notify('error', t(result.error.message));
    }
  };

  return (
    <div data-testid="page-attack-surface">
      <PageHeader title={t('Attack surface')}
        subtitle={t('What attackers can see of your verified domains: email spoofing protection, subdomains in certificate logs and registered look-alike domains. Checked daily from public DNS and Certificate Transparency.')} />
      {surface.error && <div className="ex-card"><ErrorState message={surface.error.message} onRetry={surface.reload} /></div>}
      {!surface.data && !surface.error && <LoadingState />}
      {surface.data && !surface.data.domains.length && (
        <div className="ex-card">
          <EmptyState icon={Globe2} title={t('No verified domain yet.')}
            description={t('Verify a domain in Assets to see its attack surface.')}
            action={<Link to="/assets" className="ex-btn-primary">{t('Open Assets')}</Link>} />
        </div>
      )}
      <div className="space-y-4">
        {surface.data?.domains.map((domain) => (
          <section key={domain.asset_id} className="space-y-4" aria-label={domain.domain}>
            <h2 className="ex-mono text-lg font-semibold text-white">{domain.domain}</h2>
            <ChartCard title={t('Email security')} testId="surface-email"
              subtitle={t('SPF, DMARC and DKIM decide whether others can send email that looks like yours; MTA-STS and TLS-RPT protect mail sent to you.')}>
              <EmailSecurity domain={domain} />
            </ChartCard>
            <div className="grid gap-4 2xl:grid-cols-2">
              <ChartCard title={t('Subdomains ({count})', { count: domain.subdomains.length })} testId="surface-subdomains"
                subtitle={t('Hostnames under your domain that appear in public certificate logs. A CNAME to a service that no longer exists can be taken over.')}>
                <DataTable caption={t('Subdomains')} rows={domain.subdomains} rowKey={(s: SubdomainItem) => s.id}
                  empty={<EmptyState icon={Radar} title={t('No subdomains found yet.')} />}
                  columns={[
                    { key: 'name', header: t('Hostname'), render: (s: SubdomainItem) => <span className="ex-mono block max-w-[260px] truncate" title={s.name}>{s.name}</span> },
                    { key: 'target', header: t('Points to'), hideBelow: 'md', render: (s: SubdomainItem) => (
                      <span className="ex-mono block max-w-[220px] truncate text-zinc-400" title={s.cname ?? s.addresses.join(', ')}>{s.cname ?? (s.addresses.join(', ') || '—')}</span>) },
                    { key: 'status', header: t('Status'), render: (s: SubdomainItem) => s.takeover
                      ? <StatusBadge label={t('Takeover risk: {service}', { service: t(s.takeover) })} tone="danger" dot />
                      : isRecent(s.first_seen) ? <StatusBadge label="New" tone="warning" /> : <StatusBadge label="Known" /> },
                    { key: 'seen', header: t('First seen'), hideBelow: 'lg', render: (s: SubdomainItem) => <span className="ex-mono text-zinc-400">{s.first_seen ? formatShort(s.first_seen) : '—'}</span> },
                  ]} />
              </ChartCard>
              <ChartCard title={t('Look-alike domains ({count})', { count: domain.lookalikes.length })} testId="surface-lookalikes"
                subtitle={t('Registered domains that imitate yours. One that can receive email is a strong sign that phishing is being prepared.')}>
                <DataTable caption={t('Look-alike domains')} rows={domain.lookalikes} rowKey={(d: LookalikeItem) => d.id}
                  empty={<EmptyState icon={ShieldAlert} title={t('No registered look-alike domains found.')} />}
                  columns={[
                    { key: 'name', header: t('Domain'), render: (d: LookalikeItem) => <span className="ex-mono block max-w-[220px] truncate" title={d.name}>{d.name}</span> },
                    { key: 'technique', header: t('Technique'), hideBelow: 'md', render: (d: LookalikeItem) => t(d.technique) },
                    { key: 'mx', header: t('Email'), render: (d: LookalikeItem) => d.mx
                      ? <StatusBadge label="Can receive email" tone="danger" dot /> : <span className="text-zinc-400">—</span> },
                    { key: 'actions', header: t('Actions'), className: 'text-right', render: (d: LookalikeItem) => (
                      <button type="button" className="ex-btn-secondary px-2.5 py-1.5 text-xs" disabled={action.pending}
                        onClick={() => prepare(d)}>{t('Takedown request')}</button>) },
                  ]} />
              </ChartCard>
            </div>
          </section>
        ))}
      </div>
      {surface.data && surface.data.domains.length > 0 && (
        <div className="mt-4"><Notice tone="info">{t('Look-alike domains are found by resolving common typos, homoglyphs, other top-level domains and added words such as "login" in public DNS. EXILENS never visits the look-alike sites.')}</Notice></div>
      )}
      {takedown && <TakedownModal request={takedown.request} loading={!takedown.request} onClose={() => setTakedown(null)} />}
    </div>
  );
}
