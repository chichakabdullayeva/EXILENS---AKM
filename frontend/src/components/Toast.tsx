import { CheckCircle2, Info, X, XCircle } from 'lucide-react';
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import { useI18n } from '../i18n/I18nProvider';

type Kind = 'success' | 'error' | 'info';
interface ToastItem {
  id: number;
  kind: Kind;
  message: string;
}

interface ToastValue {
  notify: (kind: Kind, message: string) => void;
}

const ToastContext = createContext<ToastValue | null>(null);
let nextId = 1;

/** Toasts report only what the API returned; a success toast is shown only after a 2xx response. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const [items, setItems] = useState<ToastItem[]>([]);
  const dismiss = useCallback((id: number) => setItems((current) => current.filter((item) => item.id !== id)), []);
  const notify = useCallback((kind: Kind, message: string) => {
    const id = nextId++;
    setItems((current) => [...current.slice(-3), { id, kind, message }]);
    window.setTimeout(() => dismiss(id), kind === 'error' ? 8000 : 5000);
  }, [dismiss]);
  const value = useMemo(() => ({ notify }), [notify]);
  const icons = { success: CheckCircle2, error: XCircle, info: Info };
  const colors = { success: 'text-emerald-400', error: 'text-crimson-400', info: 'text-sky-400' };
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[80] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
        {items.map((item) => {
          const Icon = icons[item.kind];
          return (
            <div key={item.id} role={item.kind === 'error' ? 'alert' : 'status'}
              className="pointer-events-auto flex items-start gap-3 rounded ex-glass px-4 py-3 shadow-lg">
              <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${colors[item.kind]}`} aria-hidden="true" />
              <p className="flex-1 text-sm text-zinc-100">{item.message}</p>
              <button type="button" className="text-zinc-400 hover:text-zinc-200" onClick={() => dismiss(item.id)} aria-label={t('Close')}>
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastValue {
  const value = useContext(ToastContext);
  if (!value) throw new Error('useToast must be used inside ToastProvider');
  return value;
}
