import { Copy, Mail } from 'lucide-react';
import type { TakedownRequest } from '../api/types';
import { useI18n } from '../i18n/I18nProvider';
import { Modal } from './Modal';
import { useToast } from './Toast';
import { KeyValue, LoadingState, Notice } from './ui';

/** Registrar abuse contact and a ready complaint for a look-alike domain. The customer sends it from their mailbox. */
export function TakedownModal({ request, loading, onClose }: {
  request: TakedownRequest | null; loading: boolean; onClose: () => void;
}) {
  const { t } = useI18n();
  const { notify } = useToast();
  const copy = async () => {
    if (!request) return;
    await navigator.clipboard?.writeText(`${request.subject}\n\n${request.letter}`).catch(() => undefined);
    notify('info', t('Copied.'));
  };
  const mailto = request?.abuse_email
    ? `mailto:${request.abuse_email}?subject=${encodeURIComponent(request.subject)}&body=${encodeURIComponent(request.letter)}`
    : null;
  return (
    <Modal open wide onClose={onClose} title={t('Takedown request')} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={onClose}>{t('Close')}</button>
        {request && <button type="button" className="ex-btn-secondary" onClick={copy}><Copy className="h-4 w-4" aria-hidden="true" />{t('Copy text')}</button>}
        {mailto && <a className="ex-btn-primary" href={mailto}><Mail className="h-4 w-4" aria-hidden="true" />{t('Open in my email')}</a>}
      </>}>
      {loading && <LoadingState />}
      {request && (
        <div className="space-y-4" data-testid="takedown-request">
          {request.error && <Notice tone="warning">{t(request.error)}</Notice>}
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <KeyValue label={t('Look-alike domain')}><span className="ex-mono">{request.domain}</span></KeyValue>
            <KeyValue label={t('Registrar')}>{request.registrar ?? '—'}</KeyValue>
            <KeyValue label={t('Abuse email')}><span className="ex-mono break-all">{request.abuse_email ?? '—'}</span></KeyValue>
            <KeyValue label={t('Abuse phone')}><span className="ex-mono">{request.abuse_phone ?? '—'}</span></KeyValue>
          </dl>
          <div>
            <p className="ex-label">{t('Subject')}</p>
            <p className="ex-mono rounded border border-ink-700 bg-[var(--ex-field)] px-3 py-2 text-xs text-zinc-100">{request.subject}</p>
          </div>
          <div>
            <p className="ex-label">{t('Complaint text (review before sending)')}</p>
            <pre className="ex-mono max-h-72 overflow-auto whitespace-pre-wrap rounded border border-ink-700 bg-[var(--ex-field)] px-3 py-2 text-xs text-zinc-100">{request.letter}</pre>
          </div>
          <p className="text-xs text-zinc-400">{t('EXILENS does not send this request. Send it from your own mailbox: registrars act on reports from the brand owner.')}</p>
        </div>
      )}
    </Modal>
  );
}
