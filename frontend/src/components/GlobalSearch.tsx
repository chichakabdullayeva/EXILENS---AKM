import { CornerDownLeft, Loader2, Search, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { SearchItem } from '../api/types';
import { useDebounced } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { NAV_ITEMS, pathFor } from './navigation';
import { SeverityBadge, SourceIcon, StatusBadge } from './ui';

const CATEGORY_LABELS: Record<string, string> = {
  pages: 'Pages', findings: 'Findings', indicators: 'Masked indicators', assets: 'Assets and domains',
  sources: 'Sources', investigations: 'Investigations',
};
const MIN_QUERY = 2;

/** Ctrl/Cmd+K command palette. Results come from the server, scoped to the signed-in workspace. */
export function GlobalSearch() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const { filters } = useFilters();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [groups, setGroups] = useState<{ category: string; more: boolean; items: SearchItem[] }[]>([]);
  const debounced = useDebounced(query.trim(), 220);
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    if (open) window.setTimeout(() => input.current?.focus(), 0);
    else {
      setQuery('');
      setGroups([]);
    }
  }, [open]);

  useEffect(() => {
    const bare = debounced.replace(/^#/, '');
    if (!open || bare.length < (/^\d+$/.test(bare) ? 1 : MIN_QUERY)) {
      setGroups([]);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    api.search(debounced, filters.include_demo, controller.signal)
      .then((result) => setGroups(result.groups))
      .catch((error: Error) => {
        if (error.name !== 'AbortError') setFailed(true);
      })
      .finally(() => !controller.signal.aborted && setLoading(false));
    return () => controller.abort();
  }, [debounced, open, filters.include_demo]);

  const pages = useMemo<SearchItem[]>(() => {
    const needle = query.trim().toLocaleLowerCase();
    if (needle.length < MIN_QUERY) return [];
    return NAV_ITEMS.filter((item) => [t(item.label), item.label, ...(item.keywords ?? [])]
      .some((label) => label.toLocaleLowerCase().includes(needle)))
      .map((item) => ({
        category: 'pages', key: `page:${item.id}`, title: t(item.label), detail: '', severity: null, state: null,
        source: null, page: item.id, record_id: null,
      }));
  }, [query, t]);

  const all = useMemo(() => {
    const merged = pages.length ? [{ category: 'pages', more: false, items: pages }, ...groups] : groups;
    return merged;
  }, [pages, groups]);
  const flat = useMemo(() => all.flatMap((group) => group.items), [all]);

  useEffect(() => setActive(0), [flat.length]);

  const choose = (item: SearchItem) => {
    setOpen(false);
    navigate(pathFor(item.page, item.record_id));
  };

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((value) => Math.min(value + 1, Math.max(flat.length - 1, 0)));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((value) => Math.max(value - 1, 0));
    } else if (event.key === 'Enter' && flat[active]) {
      event.preventDefault();
      choose(flat[active]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      setOpen(false);
      trigger.current?.focus();
    }
  };

  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
  const shortcut = isMac ? '⌘K' : 'Ctrl + K';
  const tooShort = query.trim().replace(/^#/, '').length < MIN_QUERY && !/^#?\d+$/.test(query.trim());
  let index = -1;

  return (
    <>
      <button ref={trigger} type="button" onClick={() => setOpen(true)} data-testid="global-search"
        className="flex h-8 w-full items-center gap-2.5 rounded border border-ink-600 bg-[var(--ex-field)] px-2.5 text-left text-sm text-zinc-400 transition-colors hover:border-zinc-600"
        title={t('Search the workspace ({shortcut})', { shortcut })}>
        <Search className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="flex-1 truncate">{t('Search')}</span>
        <kbd className="hidden rounded-sm border border-ink-600 px-1.5 font-mono text-[11px] text-zinc-500 sm:inline">{shortcut}</kbd>
      </button>
      {open && createPortal(
        <div className="fixed inset-0 z-[70] flex items-start justify-center bg-black/70 px-3 pt-[10vh]"
          onMouseDown={(event) => event.target === event.currentTarget && setOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label={t('Global search')}
            className="w-full max-w-2xl overflow-hidden rounded ex-glass shadow-lg" onKeyDown={onKeyDown}>
            <div className="flex items-center gap-3 border-b border-ink-700 px-4">
              <Search className="h-5 w-5 text-zinc-400" aria-hidden="true" />
              <input ref={input} value={query} onChange={(event) => setQuery(event.target.value)} maxLength={80}
                className="h-14 flex-1 bg-transparent text-base text-white placeholder:text-zinc-400 focus:outline-none"
                placeholder={t('Search findings, indicators, assets, sources, investigations…')}
                role="combobox" aria-expanded={flat.length > 0} aria-controls="global-search-results"
                aria-activedescendant={flat[active] ? `search-${flat[active].key}` : undefined}
                aria-autocomplete="list" data-testid="global-search-input" />
              {loading && <Loader2 className="h-4 w-4 animate-spin text-zinc-400" aria-label={t('Searching…')} />}
              <button type="button" className="ex-btn-ghost p-1.5" onClick={() => setOpen(false)} aria-label={t('Close')}>
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <div id="global-search-results" role="listbox" className="max-h-[60vh] overflow-y-auto p-2" aria-label={t('Results')}>
              {tooShort && (
                <p className="px-3 py-6 text-center text-sm text-zinc-400">{t('Type at least two characters, or #ID.')}</p>
              )}
              {!tooShort && failed && <p className="px-3 py-6 text-center text-sm text-crimson-400">{t('Search is unavailable. Try again.')}</p>}
              {!tooShort && !failed && !loading && flat.length === 0 && (
                <p className="px-3 py-6 text-center text-sm text-zinc-400" role="status">{t('No results in this workspace.')}</p>
              )}
              {all.map((group) => (
                <div key={group.category} role="group" aria-label={t(CATEGORY_LABELS[group.category] ?? group.category)} className="mb-2">
                  <p className="px-3 pb-1 pt-2 text-2xs font-semibold uppercase tracking-[0.12em] text-zinc-400">
                    {t(CATEGORY_LABELS[group.category] ?? group.category)}
                  </p>
                  {group.items.map((item) => {
                    index += 1;
                    const current = index;
                    return (
                      <div key={item.key} id={`search-${item.key}`} role="option" aria-selected={current === active}
                        onMouseEnter={() => setActive(current)} onClick={() => choose(item)}
                        className={`flex cursor-pointer items-center gap-3 rounded px-3 py-2.5 ${current === active ? 'bg-ink-700' : 'hover:bg-ink-750'}`}>
                        {item.source ? <SourceIcon source={item.source} /> : <span className="h-4 w-4" aria-hidden="true" />}
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm text-zinc-100">{item.title}</span>
                          {item.detail && <span className="block truncate text-xs text-zinc-400">{t(item.detail)}</span>}
                        </span>
                        {item.severity && <SeverityBadge risk={item.severity} />}
                        {item.state && <StatusBadge label={item.state} tone={item.state === 'Verified' ? 'success' : 'neutral'} />}
                        {current === active && <CornerDownLeft className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />}
                      </div>
                    );
                  })}
                  {group.more && <p className="px-3 py-1 text-xs text-zinc-400">{t('More results available — refine the search.')}</p>}
                </div>
              ))}
            </div>
            <div className="flex items-center gap-4 border-t border-ink-700 px-4 py-2 text-xs text-zinc-400">
              <span>↑↓ {t('Navigate')}</span>
              <span>↵ {t('Open')}</span>
              <span>Esc {t('Close')}</span>
              <span className="ml-auto">{t('Indicators are masked')}</span>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
