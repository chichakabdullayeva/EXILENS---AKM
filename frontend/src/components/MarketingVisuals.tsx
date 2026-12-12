import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import type { Risk } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';
import { SeverityBadge } from './ui';

/** True when the visitor asked the system for less motion (then every animation here shows its end state). */
export function useReducedMotion() {
  const media = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null);
  const [reduced, setReduced] = useState(() => media()?.matches ?? false);
  useEffect(() => {
    const query = media();
    if (!query) return undefined;
    const update = () => setReduced(query.matches);
    query.addEventListener?.('change', update);
    return () => query.removeEventListener?.('change', update);
  }, []);
  return reduced;
}

/** Becomes true once the element has scrolled into view (and stays true). Without IntersectionObserver: at once. */
export function useInView<T extends Element>(threshold = 0.2) {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node || seen) return undefined;
    if (typeof IntersectionObserver === 'undefined') { setSeen(true); return undefined; }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) { setSeen(true); observer.disconnect(); }
    }, { threshold, rootMargin: '0px 0px -8% 0px' });
    observer.observe(node);
    return () => observer.disconnect();
  }, [seen, threshold]);
  return [ref, seen] as const;
}

/** Fades and lifts its content in when it scrolls into view; `delay` staggers siblings. */
export function Reveal({ children, delay = 0, className = '', as: Tag = 'div' }:
  { children: ReactNode; delay?: number; className?: string; as?: 'div' | 'li' | 'article' }) {
  const [ref, seen] = useInView<HTMLDivElement>();
  return (
    <Tag ref={ref as never} className={`ex-reveal ${seen ? 'is-in' : ''} ${className}`} style={{ '--d': `${delay}ms` } as CSSProperties}>
      {children}
    </Tag>
  );
}

/** A faint measuring grid that fades out downwards: the backdrop of the public pages (decoration only). */
export function GridBackdrop({ className = '', scan = false }: { className?: string; scan?: boolean }) {
  return (
    <div aria-hidden="true" className={`ex-grid-bg ${className}`}>
      {scan && <span className="ex-scan" />}
    </div>
  );
}

type FeedItem = { risk: Risk; indicator: string; category: string; source: string };

// Synthetic examples on reserved example domains: nothing here is a real detection.
const POOL: FeedItem[] = [
  { risk: 'HIGH', indicator: 'j.d***@example.com', category: 'Credential', source: 'Paste sites' },
  { risk: 'HIGH', indicator: 'payroll-2026.xlsx', category: 'Source or document', source: 'Public Telegram channels' },
  { risk: 'MEDIUM', indicator: 'examp1e-login.com', category: 'Public mention', source: 'Certificate Transparency' },
  { risk: 'MEDIUM', indicator: 'example.com', category: 'Public mention', source: 'Forums' },
  { risk: 'LOW', indicator: 'ex***e', category: 'Username', source: 'GitHub' },
  { risk: 'MEDIUM', indicator: 'a.k***@example.org', category: 'Credential', source: 'Known data breaches' },
  { risk: 'HIGH', indicator: 'db-backup-example.sql', category: 'Source or document', source: 'Forums' },
  { risk: 'LOW', indicator: 'vpn.example.net', category: 'Public mention', source: 'Reddit' },
];

type FeedRow = FeedItem & { id: number; minutes: number };

const START = 9 * 60 + 41;   // 09:41, the newest example row
const clock = (minutes: number) => {
  const m = ((minutes % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
};

function initialRows(count: number): FeedRow[] {
  const gaps = [0, 3, 29, 44, 71];
  return POOL.slice(0, count).map((item, index) => ({ ...item, id: index, minutes: START - gaps[index] }));
}

/** What EXILENS reports, as a short list of example detections that keeps updating (clearly labelled as synthetic).
 *  A new example arrives every few seconds at the top; with reduced motion, or in a hidden tab, the list stays still. */
export function DetectionFeed({ compact = false }: { compact?: boolean }) {
  const { t } = useI18n();
  const count = compact ? 4 : 5;
  const reduced = useReducedMotion();
  const [rows, setRows] = useState(() => initialRows(count));
  const next = useRef(count);

  useEffect(() => {
    if (reduced) return undefined;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setRows((current) => {
        const id = next.current++;
        const item = POOL[id % POOL.length];
        const minutes = current[0].minutes + 1 + (id % 4);
        return [{ ...item, id, minutes }, ...current].slice(0, count);
      });
    }, 3200);
    return () => window.clearInterval(timer);
  }, [reduced, count]);

  return (
    <div className="overflow-hidden rounded border border-ink-600 bg-[var(--ex-card)] text-left" data-testid="detection-feed">
      <div className="flex items-center justify-between gap-3 border-b border-ink-700 bg-[var(--ex-th)] px-4 py-2">
        <p className="flex items-center gap-2 text-xs font-medium text-zinc-200">
          <span className="ex-live-dot h-1.5 w-1.5 rounded-full bg-accent-500" aria-hidden="true" />{t('Example detections')}
        </p>
        <span className="rounded-sm border border-ink-600 px-1.5 font-mono text-[10.5px] text-zinc-400">{t('Synthetic demo data')}</span>
      </div>
      <ul className="divide-y divide-ink-700">
        {rows.map((row, index) => (
          <li key={row.id} className={`grid grid-cols-[44px_72px_minmax(0,1fr)] items-center gap-3 px-4 py-2.5 ${index === 0 && row.id >= count ? 'ex-feed-in' : ''}`}>
            <span className="font-mono text-[11px] text-zinc-500">{clock(row.minutes)}</span>
            <SeverityBadge risk={row.risk} />
            <span className="min-w-0">
              <span className="block truncate font-mono text-[12.5px] text-zinc-100">{row.indicator}</span>
              <span className="block truncate text-[11px] text-zinc-400">{t(row.category)} · {t(row.source)}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Cycles a highlight through a list of labels, as if each were being checked in turn (index, or -1 when still). */
export function useCycle(length: number, interval = 1600) {
  const reduced = useReducedMotion();
  const [index, setIndex] = useState(reduced ? -1 : 0);
  useEffect(() => {
    if (reduced) { setIndex(-1); return undefined; }
    const timer = window.setInterval(() => { if (!document.hidden) setIndex((i) => (i + 1) % length); }, interval);
    return () => window.clearInterval(timer);
  }, [reduced, length, interval]);
  return index;
}

const RAW = 'john.doe@example.com';
const MASKED = 'j.d***@example.com';
const HASH = 'sha256 9f2c41d07be3…8a1e41a';
const HEX = '0123456789abcdef';

/** How a finding is stored: masked indicator and a hashed fingerprint, never the raw secret (synthetic values).
 *  When it scrolls into view it plays the masking once: the example address is masked and the fingerprint resolves. */
export function MaskedEvidenceCard() {
  const { t } = useI18n();
  const reduced = useReducedMotion();
  const [ref, seen] = useInView<HTMLDivElement>(0.5);
  const [stage, setStage] = useState(0);              // 0 raw, 1 masked, 2 stored
  const [hash, setHash] = useState(HASH);

  useEffect(() => {
    if (reduced) { setStage(2); setHash(HASH); return undefined; }
    if (!seen) return undefined;
    const timers = [window.setTimeout(() => setStage(1), 900), window.setTimeout(() => setStage(2), 1700)];
    let frame = 0;
    const scramble = window.setInterval(() => {
      frame += 1;
      const settled = Math.min(HASH.length, frame * 2);
      setHash(HASH.split('').map((ch, i) => (i < settled || ch === ' ' || ch === '…' || i < 7 ? ch : HEX[(i * 7 + frame) % 16])).join(''));
      if (settled >= HASH.length) window.clearInterval(scramble);
    }, 45);
    return () => { timers.forEach(window.clearTimeout); window.clearInterval(scramble); };
  }, [seen, reduced]);

  const done = reduced || stage === 2;
  return (
    <div ref={ref} className="overflow-hidden rounded border border-ink-600 bg-[var(--ex-card)] text-left" data-testid="evidence-card">
      <div className="flex items-center justify-between border-b border-ink-700 bg-[var(--ex-th)] px-4 py-2">
        <span className="font-mono text-[11px] text-zinc-400">#1042</span>
        <SeverityBadge risk="HIGH" />
      </div>
      <dl className="space-y-3 px-4 py-3 text-[12.5px]">
        <div>
          <dt className="text-[11px] text-zinc-400">{t('Masked indicator')}</dt>
          <dd className="mt-0.5 font-mono text-zinc-100">
            <span className={`transition-colors duration-300 ${stage === 0 && !reduced ? 'text-zinc-400 line-through decoration-accent-400' : ''}`}>
              {stage === 0 && !reduced ? RAW : MASKED}
            </span>
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-zinc-400">{t('Password')}</dt>
          <dd className="mt-0.5 font-mono tracking-widest text-zinc-500">••••••••••••</dd>
        </div>
        <div>
          <dt className="text-[11px] text-zinc-400">{t('Secret fingerprints')}</dt>
          <dd className="mt-0.5 truncate font-mono text-zinc-300">{hash}</dd>
        </div>
      </dl>
      <div className="flex items-center gap-2 border-t border-ink-700 px-4 py-2 font-mono text-[11px]">
        <span className={`h-1.5 w-1.5 rounded-full ${done ? 'bg-emerald-500' : 'ex-live-dot bg-accent-500'}`} aria-hidden="true" />
        <span className="text-zinc-400">{done ? t('Stored masked') : t('Masking…')}</span>
      </div>
    </div>
  );
}
