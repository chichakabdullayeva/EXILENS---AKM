import { Calendar, ChevronDown, FlaskConical, RotateCcw, SlidersHorizontal } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import { ALL_ATTRIBUTION, ALL_RISKS, useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const PRESETS = [
  { id: 'all', days: 0, label: 'All time' },
  { id: '7', days: 7, label: 'Last 7 days' },
  { id: '14', days: 14, label: 'Last 14 days' },
  { id: '30', days: 30, label: 'Last 30 days' },
  { id: '90', days: 90, label: 'Last 90 days' },
];

function isoDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}

export function presetRange(days: number): { date_from: string | null; date_to: string | null } {
  if (!days) return { date_from: null, date_to: null };
  const end = new Date();
  const start = new Date(end.getTime() - (days - 1) * 86_400_000);
  return { date_from: isoDay(start), date_to: isoDay(end) };
}

function activePreset(from: string | null, to: string | null): string | null {
  if (!from && !to) return 'all';
  for (const preset of PRESETS.slice(1)) {
    const range = presetRange(preset.days);
    if (range.date_from === from && range.date_to === to) return preset.id;
  }
  return null;
}

function usePopover() {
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
  return { open, setOpen, ref };
}

/** Date range selector (UTC detection dates): presets plus a custom range. */
export function DateRangeFilter() {
  const { t } = useI18n();
  const { filters, setFilters } = useFilters();
  const { open, setOpen, ref } = usePopover();
  const preset = activePreset(filters.date_from, filters.date_to);
  const label = preset ? t(PRESETS.find((p) => p.id === preset)!.label)
    : `${filters.date_from ?? '…'} – ${filters.date_to ?? '…'}`;
  return (
    <div className="relative" ref={ref}>
      <button type="button" className="ex-btn-secondary h-8" onClick={() => setOpen(!open)} aria-expanded={open}
        aria-haspopup="dialog" data-testid="date-range">
        <Calendar className="h-4 w-4 text-zinc-400" aria-hidden="true" />
        <span>{label}</span>
        <ChevronDown className="h-4 w-4 text-zinc-400" aria-hidden="true" />
      </button>
      {open && (
        <div role="dialog" aria-label={t('Detection dates (UTC)')}
          className="absolute right-0 z-40 mt-2 w-72 rounded ex-glass p-3 shadow-lg">
          <div className="grid grid-cols-2 gap-1.5">
            {PRESETS.map((item) => (
              <button key={item.id} type="button"
                className={`rounded-md px-2.5 py-2 text-left text-sm ${preset === item.id ? 'bg-ink-700 text-white' : 'text-zinc-300 hover:bg-ink-750'}`}
                onClick={() => {
                  setFilters(presetRange(item.days));
                  setOpen(false);
                }}>
                {t(item.label)}
              </button>
            ))}
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2 border-t border-ink-700 pt-3">
            <label className="text-xs text-zinc-400">
              {t('From')}
              <input type="date" className="ex-input mt-1 px-2 py-1.5 text-xs" value={filters.date_from ?? ''}
                max={filters.date_to ?? undefined} onChange={(e) => setFilters({ date_from: e.target.value || null })} />
            </label>
            <label className="text-xs text-zinc-400">
              {t('To')}
              <input type="date" className="ex-input mt-1 px-2 py-1.5 text-xs" value={filters.date_to ?? ''}
                min={filters.date_from ?? undefined} onChange={(e) => setFilters({ date_to: e.target.value || null })} />
            </label>
          </div>
        </div>
      )}
    </div>
  );
}

function Chips({ label, options, selected, onChange, format }: {
  label: string; options: string[]; selected: string[]; onChange: (value: string[]) => void; format: (v: string) => string;
}) {
  const allSelected = !selected.length || selected.length === options.length;
  return (
    <fieldset className="min-w-0">
      <legend className="mb-2 text-xs font-medium text-zinc-400">{label}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((option) => {
          const on = allSelected || selected.includes(option);
          return (
            <button key={option} type="button" aria-pressed={on}
              className={`rounded-md border px-2.5 py-1 text-xs ${on ? 'border-accent-500/60 bg-accent-500/10 text-white' : 'border-ink-600 text-zinc-400 hover:text-zinc-200'}`}
              onClick={() => {
                const current = allSelected ? options : selected;
                const next = current.includes(option) ? current.filter((v) => v !== option) : [...current, option];
                onChange(next.length ? next : options);
              }}>
              {format(option)}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

/** The shared report filter bar: risk, sources, attribution, dates and the synthetic-demo indicator. */
export function ReportFiltersBar({ sources }: { sources: string[] }) {
  const { t } = useI18n();
  const { filters, setFilters, resetFilters, narrowed } = useFilters();
  const { workspace } = useWorkspace();
  const { open, setOpen, ref } = usePopover();
  const riskLabels: Record<string, string> = { HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' };
  return (
    <div className="flex flex-wrap items-center gap-2">
      {workspace?.has_demo && filters.include_demo && (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-xs font-medium text-amber-300"
          title={t('Synthetic demo findings are shown alongside real monitoring results. Hide them in Settings.')}>
          <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" /> {t('Synthetic demo data')}
        </span>
      )}
      <div className="relative" ref={ref}>
        <button type="button" className={`ex-btn-secondary h-8 ${narrowed ? 'border-crimson-500/50' : ''}`}
          onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="dialog" data-testid="report-filters">
          <SlidersHorizontal className="h-4 w-4 text-zinc-400" aria-hidden="true" />
          {t('Report filters')}
          {narrowed && <span className="h-1.5 w-1.5 rounded-full bg-crimson-500" aria-label={t('Filters applied')} />}
        </button>
        {open && (
          <div role="dialog" aria-label={t('Report filters')}
            className="absolute right-0 z-40 mt-2 w-[min(92vw,420px)] space-y-4 rounded ex-glass p-4 shadow-lg">
            <Chips label={t('Risk')} options={ALL_RISKS} selected={filters.risk}
              onChange={(risk) => setFilters({ risk })} format={(v) => t(riskLabels[v])} />
            <Chips label={t('Sources')} options={sources} selected={filters.source}
              onChange={(source) => setFilters({ source: source.length === sources.length ? [] : source })} format={(v) => v} />
            {!sources.length && <p className="-mt-2 text-xs text-zinc-400">{t('No sources yet')}</p>}
            <Chips label={t('Attribution')} options={ALL_ATTRIBUTION} selected={filters.attribution}
              onChange={(attribution) => setFilters({ attribution })} format={(v) => t(v)} />
            <div className="flex justify-end border-t border-ink-700 pt-3">
              <button type="button" className="ex-btn-ghost text-xs" onClick={resetFilters} disabled={!narrowed}>
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> {t('Reset filters')}
              </button>
            </div>
          </div>
        )}
      </div>
      <DateRangeFilter />
    </div>
  );
}
