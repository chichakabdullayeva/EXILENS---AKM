import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import catalog from './catalog.generated.json';

export type Locale = 'en' | 'az' | 'ru';
export const LOCALES: Locale[] = ['en', 'az', 'ru'];
export const LANGUAGE_NAMES: Record<Locale, string> = { en: 'English', az: 'Azərbaycan dili', ru: 'Русский' };
const STORAGE_KEY = 'exilens.locale';
const INTL: Record<Locale, string> = { en: 'en-GB', az: 'az-Latn-AZ', ru: 'ru-RU' };

type Catalog = Record<string, { az: string; ru: string }>;
const CATALOG = catalog as Catalog;

export type Vars = Record<string, string | number>;

/** Translate an English source string (the same keys as the backend catalog) and fill {placeholders}. */
export function translate(locale: Locale, message: string, vars?: Vars): string {
  const entry = CATALOG[message];
  const text = locale === 'en' || !entry ? message : entry[locale] || message;
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (match, key: string) => (key in vars ? String(vars[key]) : match));
}

export function hasTranslation(message: string): boolean {
  const entry = CATALOG[message];
  return Boolean(entry && entry.az && entry.ru);
}

function initialLocale(): Locale {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = params.get('lang');
  if (fromQuery && (LOCALES as string[]).includes(fromQuery)) {
    // A ?lang= link chooses the language once: it is remembered and removed from the address, so a later choice
    // in the language menu is not overridden on the next reload.
    window.localStorage.setItem(STORAGE_KEY, fromQuery);
    params.delete('lang');
    const rest = params.toString();
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${rest ? `?${rest}` : ''}${window.location.hash}`);
    return fromQuery as Locale;
  }
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return stored && (LOCALES as string[]).includes(stored) ? (stored as Locale) : 'en';
}

interface I18nValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (message: string, vars?: Vars) => string;
  formatDate: (value: string | null | undefined, withTime?: boolean) => string;
  /** Compact day, month and time (UTC) for dense tables. */
  formatShort: (value: string | null | undefined) => string;
  formatNumber: (value: number) => string;
  /** "4 minutes ago", in the current language. */
  formatRelative: (value: string | null | undefined) => string;
}

const I18nContext = createContext<I18nValue | null>(null);

export function I18nProvider({ children, initial }: { children: ReactNode; initial?: Locale }) {
  const [locale, setLocaleState] = useState<Locale>(() => initial ?? initialLocale());

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    window.localStorage.setItem(STORAGE_KEY, next);
  }, []);

  const value = useMemo<I18nValue>(() => {
    const dateTime = new Intl.DateTimeFormat(INTL[locale], {
      day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', hour12: false,
    });
    const dateOnly = new Intl.DateTimeFormat(INTL[locale], { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC' });
    const numbers = new Intl.NumberFormat(INTL[locale]);
    const short = new Intl.DateTimeFormat(INTL[locale], {
      day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', hour12: false,
    });
    const relative = new Intl.RelativeTimeFormat(INTL[locale], { numeric: 'auto', style: 'long' });
    const parse = (value: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
    return {
      locale,
      setLocale,
      t: (message, vars) => translate(locale, message, vars),
      formatDate: (value, withTime = true) => {
        if (!value) return '—';
        const date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
        if (Number.isNaN(date.getTime())) return '—';
        return (withTime ? dateTime : dateOnly).format(date);
      },
      formatShort: (value) => {
        if (!value) return '—';
        const date = parse(value);
        return Number.isNaN(date.getTime()) ? '—' : short.format(date);
      },
      formatNumber: (value) => numbers.format(value),
      formatRelative: (value) => {
        if (!value) return '—';
        const date = parse(value);
        if (Number.isNaN(date.getTime())) return '—';
        const seconds = Math.round((date.getTime() - Date.now()) / 1000);
        const steps: [Intl.RelativeTimeFormatUnit, number][] = [['day', 86400], ['hour', 3600], ['minute', 60]];
        for (const [unit, size] of steps) if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
        return relative.format(0, 'minute');
      },
    };
  }, [locale, setLocale]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const value = useContext(I18nContext);
  if (!value) throw new Error('useI18n must be used inside I18nProvider');
  return value;
}
