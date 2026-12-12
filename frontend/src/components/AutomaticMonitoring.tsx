import { ShieldCheck } from 'lucide-react';
import type { AutomaticCoverage, Tone } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';
import { ChartCard, Notice, SOURCE_LABELS, SourceIcon, StatusBadge } from './ui';

export const CHECK_STATES: Record<string, [string, Tone]> = {
  OK: ['Succeeded', 'success'], Failed: ['Failed', 'danger'], Interrupted: ['Interrupted', 'warning'], Running: ['Running', 'info'],
  NotEnabled: ['Not enabled yet', 'neutral'],
};

const CHECK_LABELS: Record<string, string> = {
  github_search: 'Public code that mentions your domain',
  telegram_search: 'Telegram posts that mention your domain (web search)',
  paste_search: 'Paste sites that mention your domain',
  breach_check: 'Your email assets in known data breaches',
  ransomware_watch: 'Your company on ransomware leak sites (dark web)',
  telegram_global: 'Your domain in posts across all public Telegram channels',
  email_security: 'Email spoofing protection (SPF, DMARC, DKIM, MTA-STS)',
  subdomains: 'Subdomains in certificate logs and dangling DNS records',
  typosquat: 'Registered look-alike domains (typos, homoglyphs, other TLDs)',
  ransomware_live: 'Your company on ransomware leak sites (second tracker)',
  onion_page: 'Your domain on reviewed dark-web pages',
  gist_watch: 'Your domain in new public GitHub gists',
  phishing_database: 'Phishing addresses that use your name (Phishing.Database)',
  openphish: 'Phishing addresses that use your name (OpenPhish)',
  cisa_kev: 'Known exploited vulnerabilities in your software inventory',
  common_crawl: 'Sensitive file addresses archived by the public web crawl',
  bluesky: 'Bluesky posts that mention your domain',
  gitlab_snippets: 'Your domain in new public GitLab snippets',
  mastodon: 'Mastodon posts that mention your domain',
  matrix: 'Your domain in reviewed public Matrix rooms',
  misp: 'Indicators on your own MISP instance',
  discord: 'Your own Discord server',
};

export function CheckState({ status }: { status: string | null }) {
  const { t } = useI18n();
  const [label, tone] = status ? CHECK_STATES[status] ?? [status, 'neutral' as Tone] : ['Waiting for the first check', 'neutral' as Tone];
  return <StatusBadge label={t(label)} tone={tone} />;
}

/** What EXILENS checks for this workspace without any configuration (platform catalog + Certificate Transparency). */
export function AutomaticMonitoring({ coverage }: { coverage: AutomaticCoverage }) {
  const { t, formatShort } = useI18n();
  const rows = [
    ...coverage.sources.map((s) => ({ key: `${s.source}-${s.label}`, source: s.source, label: s.label,
      kind: t(SOURCE_LABELS[s.source] ?? s.source), last: s.last_checked, status: s.status, note: null as string | null })),
    { key: 'certificate', source: 'certificate', label: t('Look-alike domains in new TLS certificates'),
      kind: t('Certificate Transparency') + ' · ' + t('daily'), last: coverage.certificate?.last_checked ?? null,
      status: coverage.certificate?.status ?? null, note: null as string | null },
    ...(coverage.checks ?? []).map((c) => ({ key: c.source, source: c.source, label: t(CHECK_LABELS[c.source] ?? c.source),
      kind: t(SOURCE_LABELS[c.source] ?? c.source), last: c.last_checked, status: c.configured ? c.status : 'NotEnabled',
      note: c.note ?? null })),
  ];
  return (
    <ChartCard testId="automatic-monitoring" title={t('Automatic monitoring')}
      subtitle={t('EXILENS checks these sources for your verified domains automatically. No setup is needed.')}
      actions={coverage.enabled && coverage.verified_domains > 0
        ? <StatusBadge label={t('Active')} tone="success" dot /> : <StatusBadge label={t('Inactive')} tone="neutral" dot />}>
      {!coverage.enabled && <div className="mb-4"><Notice tone="warning">{t('Automatic monitoring is switched off by the EXILENS operator.')}</Notice></div>}
      {coverage.enabled && coverage.verified_domains === 0 && (
        <div className="mb-4"><Notice tone="warning">{t('Verify a domain in Assets to start automatic monitoring.')}</Notice></div>
      )}
      <ul className="divide-y divide-ink-700">
        {rows.map((row) => (
          <li key={row.key} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
            <span className="flex min-w-0 items-center gap-3">
              <SourceIcon source={row.source} />
              <span className="min-w-0">
                <span className="block truncate text-zinc-100">{row.label}</span>
                <span className="block text-xs text-zinc-400">{row.kind}</span>
                {row.note && <span className="mt-0.5 block text-xs text-amber-300" data-testid={`check-note-${row.source}`}>{t(row.note)}</span>}
              </span>
            </span>
            <span className="flex items-center gap-3">
              <span className="ex-mono text-xs text-zinc-400">{row.last ? formatShort(row.last) : '—'}</span>
              <CheckState status={row.status} />
            </span>
          </li>
        ))}
      </ul>
      {coverage.sources.length === 0 && (
        <p className="mt-3 flex items-start gap-2 text-xs text-zinc-400">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {t('Shared Telegram and forum sources appear here as the EXILENS team adds them to the catalog.')}
        </p>
      )}
      <p className="mt-3 text-xs text-zinc-400">{t('Matches appear in Findings and in the execution history. You can still add your own sources below.')}</p>
    </ChartCard>
  );
}
