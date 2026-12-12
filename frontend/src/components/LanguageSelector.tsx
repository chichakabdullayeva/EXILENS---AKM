import { Check, ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { LANGUAGE_NAMES, LOCALES, useI18n, type Locale } from '../i18n/I18nProvider';

function Flag({ locale }: { locale: Locale }) {
  if (locale === 'az') {
    return (
      <svg viewBox="0 0 30 20" className="h-[15px] w-[22px] rounded-[2px]" aria-hidden="true">
        <rect width="30" height="20" fill="#00b5e2" />
        <rect y="6.67" width="30" height="6.67" fill="#ef3340" />
        <rect y="13.33" width="30" height="6.67" fill="#509e2f" />
        <circle cx="14" cy="10" r="2.6" fill="#fff" />
        <circle cx="14.8" cy="10" r="2.1" fill="#ef3340" />
        <path d="M17.6 8.9l.3.8.9-.1-.7.6.4.8-.8-.4-.6.6.1-.9-.8-.4.9-.1z" fill="#fff" />
      </svg>
    );
  }
  if (locale === 'ru') {
    return (
      <svg viewBox="0 0 30 20" className="h-[15px] w-[22px] rounded-[2px]" aria-hidden="true">
        <rect width="30" height="20" fill="#fff" />
        <rect y="6.67" width="30" height="6.67" fill="#0039a6" />
        <rect y="13.33" width="30" height="6.67" fill="#d52b1e" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 60 40" className="h-[15px] w-[22px] rounded-[2px]" aria-hidden="true">
      <rect width="60" height="40" fill="#012169" />
      <path d="M0,0 60,40 M60,0 0,40" stroke="#fff" strokeWidth="8" />
      <path d="M0,0 60,40 M60,0 0,40" stroke="#c8102e" strokeWidth="3" />
      <path d="M30,0 v40 M0,20 h60" stroke="#fff" strokeWidth="12" />
      <path d="M30,0 v40 M0,20 h60" stroke="#c8102e" strokeWidth="7" />
    </svg>
  );
}

/** Flag-only language selector with a small chevron. */
export function LanguageSelector() {
  const { locale, setLocale, t } = useI18n();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  return (
    <div className="relative" ref={root}>
      <button
        type="button"
        className="flex h-8 items-center gap-1.5 rounded border border-ink-600 bg-ink-800 px-2.5 hover:border-zinc-600"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={t('Language: {language}', { language: LANGUAGE_NAMES[locale] })}
        title={LANGUAGE_NAMES[locale]}
        onClick={() => setOpen((value) => !value)}
        data-testid="language-selector"
      >
        <Flag locale={locale} />
        <ChevronDown className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
      </button>
      {open && (
        <ul
          role="listbox"
          aria-label={t('Language')}
          className="absolute right-0 z-50 mt-2 w-48 overflow-hidden rounded ex-glass py-1 shadow-lg"
        >
          {LOCALES.map((choice) => (
            <li key={choice} role="option" aria-selected={choice === locale}>
              <button
                type="button"
                className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm text-zinc-200 hover:bg-ink-750"
                onClick={() => {
                  setLocale(choice);
                  setOpen(false);
                }}
                data-testid={`language-${choice}`}
              >
                <Flag locale={choice} />
                <span className="flex-1">{LANGUAGE_NAMES[choice]}</span>
                {choice === locale && <Check className="h-4 w-4 text-crimson-400" aria-hidden="true" />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
