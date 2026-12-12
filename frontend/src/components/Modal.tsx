import { X } from 'lucide-react';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { useI18n } from '../i18n/I18nProvider';

function useDialogBehaviour(open: boolean, onClose: () => void) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose();
      }
      if (event.key === 'Tab' && panel.current) {
        const focusable = panel.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    const timer = window.setTimeout(() => {
      const target = panel.current?.querySelector<HTMLElement>('[data-autofocus]')
        ?? panel.current?.querySelector<HTMLElement>('input, select, textarea, button');
      target?.focus();
    }, 0);
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      window.clearTimeout(timer);
      document.body.style.overflow = '';
      previous?.focus?.();
    };
  }, [open, onClose]);
  return panel;
}

export function Modal({ open, onClose, title, children, footer, wide = false }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  const { t } = useI18n();
  const panel = useDialogBehaviour(open, onClose);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/70 p-0 sm:items-center sm:p-6"
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div ref={panel} role="dialog" aria-modal="true" aria-label={title}
        className={`flex max-h-[92vh] w-full flex-col overflow-hidden rounded-t ex-glass shadow-lg sm:rounded ${wide ? 'sm:max-w-3xl' : 'sm:max-w-lg'}`}>
        <header className="flex items-center justify-between gap-3 border-b border-ink-700 px-5 py-4">
          <h2 className="text-base font-semibold text-white">{title}</h2>
          <button type="button" className="ex-btn-ghost p-1.5" onClick={onClose} aria-label={t('Close')}>
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-ink-700 px-5 py-3">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

export function Drawer({ open, onClose, title, children, footer }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode;
}) {
  const { t } = useI18n();
  const panel = useDialogBehaviour(open, onClose);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-[60] flex justify-end bg-black/60"
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div ref={panel} role="dialog" aria-modal="true" aria-label={title}
        className="flex h-full w-full max-w-2xl flex-col ex-glass shadow-lg" data-testid="drawer">
        <header className="flex items-center justify-between gap-3 border-b border-ink-700 px-5 py-4">
          <h2 className="truncate text-base font-semibold text-white">{title}</h2>
          <button type="button" className="ex-btn-ghost p-1.5" onClick={onClose} aria-label={t('Close')}>
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-5">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-ink-700 px-5 py-3">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

/** With requireText, the confirm button stays disabled until that exact text is typed (irreversible deletions). */
export function ConfirmationDialog({ open, title, message, confirmLabel, onConfirm, onCancel, danger = false, pending = false, requireText }: {
  open: boolean; title: string; message: string; confirmLabel: string; onConfirm: () => void; onCancel: () => void;
  danger?: boolean; pending?: boolean; requireText?: string;
}) {
  const { t } = useI18n();
  const inputId = useId();
  const [typed, setTyped] = useState('');
  useEffect(() => { if (!open) setTyped(''); }, [open]);
  const blocked = Boolean(requireText) && typed.trim() !== requireText?.trim();
  return (
    <Modal open={open} onClose={onCancel} title={title} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={onCancel}>{t('Cancel')}</button>
        <button type="button" className={danger ? 'ex-btn-danger' : 'ex-btn-primary'} onClick={onConfirm} disabled={pending || blocked}
          data-testid="confirm-action">
          {confirmLabel}
        </button>
      </>
    }>
      <p className="text-sm leading-6 text-zinc-300">{message}</p>
      {requireText && (
        <div className="mt-4">
          <label htmlFor={inputId} className="mb-1.5 block text-xs font-medium text-zinc-300">
            {t('Type {name} to confirm', { name: requireText })}
          </label>
          <input id={inputId} className="ex-input w-full" value={typed} maxLength={120} autoComplete="off" spellCheck={false}
            onChange={(e) => setTyped(e.target.value)} data-autofocus data-testid="confirm-text" />
        </div>
      )}
    </Modal>
  );
}
