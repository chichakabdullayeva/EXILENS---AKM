import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { ReportFilters } from '../api/endpoints';

export const ALL_RISKS = ['HIGH', 'MEDIUM', 'LOW'];
export const ALL_ATTRIBUTION = ['Pending', 'Confirmed', 'Rejected', 'Needs evidence'];
const DEMO_KEY = 'exilens.showDemo';
const FILTER_KEY = 'exilens.reportFilters';

export const DEFAULT_FILTERS: ReportFilters = {
  risk: ALL_RISKS, source: [], attribution: ALL_ATTRIBUTION, date_from: null, date_to: null, include_demo: true,
};

interface FiltersValue {
  filters: ReportFilters;
  setFilters: (update: Partial<ReportFilters>) => void;
  resetFilters: () => void;
  narrowed: boolean;
}

const FiltersContext = createContext<FiltersValue | null>(null);

function load(): ReportFilters {
  const showDemo = window.localStorage.getItem(DEMO_KEY) !== '0';
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(FILTER_KEY) ?? 'null') as Partial<ReportFilters> | null;
    return { ...DEFAULT_FILTERS, ...(saved ?? {}), include_demo: showDemo };
  } catch {
    return { ...DEFAULT_FILTERS, include_demo: showDemo };
  }
}

/** Report filters shared by Overview, Findings, Analysis and Reports. */
export function FiltersProvider({ children }: { children: ReactNode }) {
  const [filters, setState] = useState<ReportFilters>(load);

  useEffect(() => {
    const { include_demo: demo, ...rest } = filters;
    window.sessionStorage.setItem(FILTER_KEY, JSON.stringify(rest));
    window.localStorage.setItem(DEMO_KEY, demo ? '1' : '0');
  }, [filters]);

  const value = useMemo<FiltersValue>(() => ({
    filters,
    setFilters: (update) => setState((current) => ({ ...current, ...update })),
    resetFilters: () => setState((current) => ({ ...DEFAULT_FILTERS, include_demo: current.include_demo })),
    narrowed: filters.risk.length !== 3 || filters.source.length > 0 || filters.attribution.length !== 4
      || Boolean(filters.date_from) || Boolean(filters.date_to),
  }), [filters]);

  return <FiltersContext.Provider value={value}>{children}</FiltersContext.Provider>;
}

export function useFilters(): FiltersValue {
  const value = useContext(FiltersContext);
  if (!value) throw new Error('useFilters must be used inside FiltersProvider');
  return value;
}
