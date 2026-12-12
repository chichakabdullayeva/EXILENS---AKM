import {
  AlertTriangle, BadgeCheck, ChevronDown, Copy, DatabaseZap, FileWarning, Search, CircleAlert, Code2, FileText, Github, Inbox, Loader2,
  MailCheck, MessageSquare, Network, Rss, Send, Skull, type LucideIcon,
} from 'lucide-react';
import { createContext, useContext, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react';
import type { Risk, Tone } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';

/* ---------------------------------------------------------------- badges */

const TONES: Record<Tone, string> = {
  success: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  danger: 'border-crimson-500/40 bg-crimson-500/10 text-crimson-400',
  warning: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  info: 'border-sky-500/30 bg-sky-500/10 text-sky-300',
  neutral: 'border-zinc-600/50 bg-zinc-500/10 text-zinc-300',
};

const DOTS: Record<Tone, string> = {
  success: 'bg-emerald-400', danger: 'bg-crimson-500', warning: 'bg-amber-400', info: 'bg-sky-400', neutral: 'bg-zinc-500',
};

export function StatusBadge({ label, tone = 'neutral', dot = false }: { label: string; tone?: Tone; dot?: boolean }) {
  const { t } = useI18n();
  return (
    <span className={`inline-flex max-w-full items-center gap-1.5 rounded-sm border px-1.5 py-px text-xs ${TONES[tone]}`}>
      {dot && <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOTS[tone]}`} aria-hidden="true" />}
      <span className="truncate">{t(label)}</span>
    </span>
  );
}

export function StatusDot({ tone }: { tone: Tone }) {
  return <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${DOTS[tone]}`} aria-hidden="true" />;
}

const RISK_LABEL: Record<Risk, string> = { HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' };
const RISK_COLOR: Record<Risk, string> = { HIGH: '#e8505b', MEDIUM: '#c4880f', LOW: '#3d8bd4' };   // the chart scale

/** Risk as a coloured square and a word; High is also set in bold so it reads first in a dense table. */
export function SeverityBadge({ risk }: { risk: Risk | null | undefined }) {
  const { t } = useI18n();
  if (!risk || !(risk in RISK_LABEL)) return <span className="text-zinc-400">—</span>;
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-xs ${risk === 'HIGH' ? 'font-semibold text-crimson-300' : 'text-zinc-300'}`}>
      <span className="h-2 w-2 shrink-0 rounded-[1px]" style={{ background: RISK_COLOR[risk] }} aria-hidden="true" />
      {t(RISK_LABEL[risk])}
    </span>
  );
}

// Follows the theme (light grey on dark, dark grey on light).
const NEUTRAL_SOURCE = 'rgb(var(--c-zinc-200))';
const SOURCE_COLORS: Record<string, string> = {
  pastebin: '#c084fc', rentry: '#34d399', telegram: '#38bdf8', paste: '#c084fc', forum: '#fbbf24',
  github_public: NEUTRAL_SOURCE, github: NEUTRAL_SOURCE, reddit: '#fb923c', discovery: '#a3e635', certificate: '#2dd4bf',
  github_search: NEUTRAL_SOURCE, telegram_search: '#38bdf8', paste_search: '#c084fc', breach_check: '#f87171',
  leak_dump: '#fb7185', ransomware_watch: '#f43f5e', telegram_global: '#38bdf8',
  email_security: '#a78bfa', subdomains: '#2dd4bf', typosquat: '#f59e0b',
  ransomware_live: '#e11d48', onion_page: '#a855f7', gist_watch: NEUTRAL_SOURCE,
};
const SOURCE_ICONS: Record<string, LucideIcon> = {
  pastebin: FileText, rentry: FileText, paste: FileText, telegram: Send, forum: Rss, github_public: Github,
  github: Github, reddit: MessageSquare, certificate: BadgeCheck, github_search: Github, telegram_search: Search,
  paste_search: Search, breach_check: DatabaseZap, leak_dump: FileWarning, ransomware_watch: Skull, telegram_global: Send,
  email_security: MailCheck, subdomains: Network, typosquat: Copy,
  ransomware_live: Skull, onion_page: Skull, gist_watch: Github,
};
export const SOURCE_LABELS: Record<string, string> = {
  paste: 'Raw paste', telegram: 'Public Telegram channel', forum: 'Forum RSS/Atom feed',
  github_public: 'Public GitHub repository', reddit: 'Reddit', certificate: 'Certificate Transparency',
  github_search: 'GitHub code search', telegram_search: 'Telegram search', paste_search: 'Paste search',
  breach_check: 'Known data breaches', leak_dump: 'Leak dump',
  ransomware_watch: 'Ransomware leak sites · RansomLook (CC BY 4.0) · hourly',
  telegram_global: 'Telegram global post search · daily, free searches only',
  email_security: 'Email security · public DNS · daily',
  subdomains: 'Subdomain inventory · Certificate Transparency · daily',
  typosquat: 'Look-alike domains · public DNS · daily',
  ransomware_live: 'Ransomware leak sites · Ransomware.live (approved feed) · hourly',
  onion_page: 'Reviewed onion pages · read through Tor · hourly',
  gist_watch: 'Public GitHub gists · new gists every 10 minutes',
  phishing_database: 'Phishing.Database (MIT) · every 6 hours',
  openphish: 'OpenPhish community feed (written consent) · every 12 hours',
  cisa_kev: 'CISA KEV catalog and FIRST EPSS · daily',
  common_crawl: 'Common Crawl index · weekly',
  bluesky: 'Bluesky post search · hourly',
  gitlab_snippets: 'GitLab public snippets · every 15 minutes',
  mastodon: 'Mastodon search (opted-in posts) · every 3 hours',
  matrix: 'Reviewed public Matrix rooms · hourly',
  misp: 'Your MISP instance · every 6 hours',
  discord: 'Your Discord server (your own bot) · every 15 minutes',
};

export function sourceColor(source: string): string {
  return SOURCE_COLORS[source] ?? 'rgb(var(--c-zinc-400))';
}

export function SourceIcon({ source, className = 'h-4 w-4' }: { source: string; className?: string }) {
  const Icon = SOURCE_ICONS[source] ?? Code2;
  return <Icon className={className} style={{ color: sourceColor(source) }} aria-hidden="true" />;
}

export function SourceBadge({ source }: { source: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-zinc-200">
      <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: sourceColor(source) }} aria-hidden="true" />
      <span className="truncate">{source}</span>
    </span>
  );
}

/* ---------------------------------------------------------------- layout */

export function PageHeader({ title, subtitle, actions }: {
  title: string; subtitle?: ReactNode; actions?: ReactNode; /** Retired: kept so older callers still compile. */ eyebrow?: string;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="truncate text-xl font-semibold text-white">{title}</h1>
        {subtitle && <div className="mt-1 text-[13px] text-zinc-400">{subtitle}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** A panel: a title bar with a hairline under it, then the content. `flush` drops the body padding (tables). */
export function ChartCard({ title, subtitle, actions, children, className = '', testId, flush = false }: {
  title: string; subtitle?: string; actions?: ReactNode; children: ReactNode; className?: string; testId?: string; flush?: boolean;
}) {
  return (
    <section className={`ex-card flex min-w-0 flex-col ${className}`} data-testid={testId}>
      <header className="flex min-h-[40px] flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-t border-b border-ink-700 bg-[var(--ex-th)] px-4 py-2">
        <h2 className="min-w-0 text-[13px] font-semibold text-white">
          {title}
          {subtitle && <span className="ml-2 font-normal text-zinc-400">{subtitle}</span>}
        </h2>
        {actions && <div className="max-w-full text-[13px]">{actions}</div>}
      </header>
      <div className={`min-w-0 flex-1 ${flush ? '' : 'p-4'}`}>{children}</div>
    </section>
  );
}

const InStrip = createContext(false);

/** Key figures in one bordered row, separated by hairlines (not a grid of separate cards). */
export function MetricStrip({ children, columns = 4, bare = false, className = '' }: {
  children: ReactNode; columns?: 3 | 4 | 6; /** Inside a panel: no outer border. */ bare?: boolean; className?: string;
}) {
  const grid = { 3: 'sm:grid-cols-3', 4: 'grid-cols-2 lg:grid-cols-4', 6: 'grid-cols-2 md:grid-cols-3 2xl:grid-cols-6' }[columns];
  return (
    <InStrip.Provider value>
      <div className={`grid gap-px overflow-hidden bg-ink-700 ${bare ? '' : 'rounded border border-ink-700'} ${grid} ${className}`}>{children}</div>
    </InStrip.Provider>
  );
}

/** A small line of the trend behind a figure (no axes; the panel charts carry the detail). */
export function Sparkline({ values, color, label }: { values: number[]; color: string; label: string }) {
  if (values.length < 2) return null;
  const max = Math.max(1, ...values);
  const step = 100 / (values.length - 1);
  const points = values.map((value, index) => `${(index * step).toFixed(2)},${(30 - (value / max) * 26).toFixed(2)}`).join(' ');
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className="h-8 w-24 shrink-0 overflow-visible" role="img" aria-label={label}>
      <polygon points={`0,32 ${points} 100,32`} fill={color} opacity={0.12} />
      <polyline points={points} fill="none" stroke={color} strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}

export function MetricCard({ label, value, emphasis = false, hint, detail, trend, testId }: {
  label: string; value: ReactNode; /** Retired: figures carry no icons. */ icon?: LucideIcon; emphasis?: boolean;
  /** Red line under the figure (something to act on). */ hint?: string;
  /** Neutral context under the figure. */ detail?: ReactNode;
  trend?: { values: number[]; label: string };
  testId?: string;
}) {
  const inStrip = useContext(InStrip);
  return (
    <div className={`flex min-w-0 flex-col gap-1.5 px-4 py-3 ${inStrip ? 'bg-[var(--ex-card)]' : 'ex-card'}`} data-testid={testId}>
      <p className="flex items-center gap-2 truncate text-xs text-zinc-400" title={label}>
        {emphasis && <span className="h-2 w-2 shrink-0 rounded-[1px] bg-crimson-500" aria-hidden="true" />}{label}
      </p>
      <div className="flex items-end justify-between gap-3">
        <p className="font-mono text-[26px] font-medium leading-none tabular-nums text-white">{value}</p>
        {trend && <Sparkline values={trend.values} label={trend.label} color={emphasis ? '#e8505b' : 'rgb(var(--c-zinc-400))'} />}
      </div>
      {hint ? <p className="truncate text-xs text-crimson-400" title={hint}>{hint}</p>
        : detail ? <p className="truncate text-xs text-zinc-400">{detail}</p>
        : inStrip && <p className="text-xs" aria-hidden="true">&nbsp;</p>}
    </div>
  );
}

/* ---------------------------------------------------------------- states */

export function EmptyState({ title, description, icon: Icon = Inbox, action }: {
  title: string; description?: string; icon?: LucideIcon; action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-4 py-10 text-center" role="status">
      <span className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-ink-700 bg-ink-750">
        <Icon className="h-5 w-5 text-zinc-400" aria-hidden="true" />
      </span>
      <p className="text-sm font-medium text-zinc-200">{title}</p>
      {description && <p className="mt-1 max-w-md text-xs leading-5 text-zinc-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function LoadingState({ label }: { label?: string }) {
  const { t } = useI18n();
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-zinc-400" role="status" aria-live="polite">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      {label ?? t('Loading…')}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col items-center justify-center gap-3 px-4 py-10 text-center" role="alert">
      <CircleAlert className="h-6 w-6 text-crimson-400" aria-hidden="true" />
      <p className="max-w-md text-sm text-zinc-200">{t(message)}</p>
      {onRetry && (
        <button type="button" className="ex-btn-secondary" onClick={onRetry}>
          {t('Try again')}
        </button>
      )}
    </div>
  );
}

export function Notice({ tone = 'info', title, children }: { tone?: Tone; title?: string; children: ReactNode }) {
  return (
    <div className={`flex gap-3 rounded-md border px-3.5 py-2.5 text-sm ${TONES[tone]}`} role={tone === 'danger' ? 'alert' : 'note'}>
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        {title && <p className="font-semibold">{title}</p>}
        <div className="text-zinc-200">{children}</div>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- forms */

interface FieldProps {
  label: string;
  hint?: string;
  error?: string | null;
}

export function FormInput({ label, hint, error, id, className = '', ...props }: FieldProps & InputHTMLAttributes<HTMLInputElement>) {
  const generated = useId();
  const inputId = id ?? generated;
  return (
    <div className={className}>
      <label htmlFor={inputId} className="ex-label">{label}</label>
      <input
        id={inputId}
        className="ex-input"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined}
        {...props}
      />
      {hint && !error && <p id={`${inputId}-hint`} className="mt-1.5 text-xs text-zinc-400">{hint}</p>}
      {error && <p id={`${inputId}-error`} className="mt-1.5 text-xs text-crimson-400">{error}</p>}
    </div>
  );
}

export function TextArea({ label, hint, error, id, className = '', ...props }: FieldProps & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const generated = useId();
  const inputId = id ?? generated;
  return (
    <div className={className}>
      <label htmlFor={inputId} className="ex-label">{label}</label>
      <textarea id={inputId} className="ex-input min-h-[88px] resize-y" aria-invalid={error ? true : undefined} {...props} />
      {hint && !error && <p className="mt-1.5 text-xs text-zinc-400">{hint}</p>}
      {error && <p className="mt-1.5 text-xs text-crimson-400">{error}</p>}
    </div>
  );
}

export interface Option {
  value: string;
  label: string;
}

export function Select({ label, options, hint, error, id, className = '', ...props }: FieldProps & {
  options: Option[];
} & SelectHTMLAttributes<HTMLSelectElement>) {
  const generated = useId();
  const inputId = id ?? generated;
  return (
    <div className={className}>
      <label htmlFor={inputId} className="ex-label">{label}</label>
      <div className="relative">
        <select id={inputId} className="ex-input appearance-none pr-9" {...props}>
          {options.map((option) => (
            <option key={option.value} value={option.value}>{option.label}</option>
          ))}
        </select>
        <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" aria-hidden="true" />
      </div>
      {hint && !error && <p className="mt-1.5 text-xs text-zinc-400">{hint}</p>}
      {error && <p className="mt-1.5 text-xs text-crimson-400">{error}</p>}
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled }: {
  checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean;
}) {
  return (
    <label className={`inline-flex items-center gap-3 ${disabled ? 'cursor-not-allowed' : 'cursor-pointer'}`}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${checked ? 'bg-accent-500' : 'bg-zinc-700'} ${disabled ? 'opacity-50' : ''}`}
      >
        <span className={`absolute left-0 top-0.5 h-4 w-4 rounded-full bg-snow transition-transform ${checked ? 'translate-x-4' : 'translate-x-0.5'}`} />
      </button>
      {/* Only the switch is dimmed when disabled, so the label keeps WCAG AA contrast. */}
      <span className={`text-sm ${disabled ? 'text-zinc-400' : 'text-zinc-200'}`}>{label}</span>
    </label>
  );
}

export function KeyValue({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-zinc-400">{label}</dt>
      <dd className="mt-0.5 break-words text-sm text-zinc-200">{children}</dd>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, active, onChange }: {
  tabs: { id: T; label: string }[]; active: T; onChange: (id: T) => void;
}) {
  return (
    <div role="tablist" className="mb-5 flex gap-4 overflow-x-auto border-b border-ink-700">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={tab.id === active}
          onClick={() => onChange(tab.id)}
          className={`-mb-px whitespace-nowrap border-b-2 px-0.5 py-2.5 text-sm font-medium transition-colors ${
            tab.id === active ? 'border-accent-500 text-white' : 'border-transparent text-zinc-400 hover:text-zinc-200'
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
