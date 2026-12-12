import { Check, Monitor, Moon, Sun } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import { THEME_CHOICES, useTheme, type ThemeChoice } from '../state/ThemeProvider';

const ICONS = { dark: Moon, light: Sun, system: Monitor } as const;
const NAMES: Record<ThemeChoice, string> = { dark: 'Dark', light: 'Light', system: 'Same as device' };

/** Dark, light or the device setting; sits next to the language selector. */
export function ThemeSelector() {
  const { t } = useI18n();
  const { choice, setChoice } = useTheme();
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

  const Current = ICONS[choice];
  return (
    <div className="relative" ref={root}>
      <button
        type="button"
        className="flex h-8 w-8 items-center justify-center rounded border border-ink-600 bg-ink-800 text-zinc-200 hover:border-zinc-600"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={t('Theme: {theme}', { theme: t(NAMES[choice]) })}
        title={t('Theme: {theme}', { theme: t(NAMES[choice]) })}
        onClick={() => setOpen((value) => !value)}
        data-testid="theme-selector"
      >
        <Current className="h-4 w-4" aria-hidden="true" />
      </button>
      {open && (
        <ul role="listbox" aria-label={t('Theme')}
          className="absolute right-0 z-50 mt-2 w-48 overflow-hidden rounded ex-glass py-1 shadow-lg">
          {THEME_CHOICES.map((item) => {
            const Icon = ICONS[item];
            return (
              <li key={item} role="option" aria-selected={item === choice}>
                <button type="button" className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm text-zinc-200 hover:bg-ink-750"
                  onClick={() => {
                    setChoice(item);
                    setOpen(false);
                  }}
                  data-testid={`theme-${item}`}>
                  <Icon className="h-4 w-4 text-zinc-400" aria-hidden="true" />
                  <span className="flex-1">{t(NAMES[item])}</span>
                  {item === choice && <Check className="h-4 w-4 text-crimson-400" aria-hidden="true" />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
