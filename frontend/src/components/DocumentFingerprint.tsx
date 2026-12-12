import { FileUp, Loader2 } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import { useI18n } from '../i18n/I18nProvider';
import { documentFingerprints, MAX_FINGERPRINTS, MIN_FINGERPRINTS } from '../lib/fingerprint';
import { Modal } from './Modal';
import { useToast } from './Toast';
import { FormInput, Notice, Select } from './ui';

const MAX_FILE_BYTES = 2_000_000;

/** Owner tool: register a confidential document for similarity matching. The text never leaves the browser. */
export function DocumentFingerprint({ open, onClose, onSaved, priorities }: {
  open: boolean; onClose: () => void; onSaved: () => void; priorities: string[];
}) {
  const { t, formatNumber } = useI18n();
  const { notify } = useToast();
  const [name, setName] = useState('');
  const [text, setText] = useState('');
  const [priority, setPriority] = useState('High');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const readFile = (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      setError(t('Choose a text file of up to 2 MB.'));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      setText(String(reader.result ?? ''));
      if (!name) setName(file.name.replace(/\.[^.]+$/, '').slice(0, 120));
      setError(null);
    };
    reader.readAsText(file);
  };

  const save = async () => {
    setPending(true);
    setError(null);
    try {
      const fingerprints = await documentFingerprints(text);
      if (fingerprints.length < MIN_FINGERPRINTS) throw new Error('The document is too short to fingerprint: use at least about 40 words of text.');
      if (fingerprints.length > MAX_FINGERPRINTS) throw new Error('The document is too long: register at most about 20,000 words at a time.');
      await api.registerDocument(name, priority, fingerprints);
      notify('success', t('Document registered with {count} fingerprints.', { count: formatNumber(fingerprints.length) }));
      setText('');
      setName('');
      onSaved();
      onClose();
    } catch (err) {
      setError(t((err as Error).message));
    } finally {
      setPending(false);
    }
  };

  return (
    <Modal wide open={open} onClose={onClose} title={t('Register a confidential document')} footer={
      <button type="button" className="ex-btn-primary" onClick={save} disabled={pending || !name.trim() || !text.trim()}
        data-testid="document-save">
        {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} {t('Register document')}
      </button>}>
      <div className="space-y-4">
        <Notice tone="info" title={t('The document never leaves your browser')}>
          {t('Its text is cut into five-word passages and fingerprinted on this device; only the fingerprints are sent and the server stores them keyed with a secret of its own. A finding is raised when a monitored source copies the document in whole or in part, also with changed spacing, small edits or reordered paragraphs.')}
        </Notice>
        <FormInput label={t('Document name')} value={name} maxLength={120} onChange={(e) => setName(e.target.value)}
          data-testid="document-name" />
        <Select label={t('Priority')} value={priority} onChange={(e) => setPriority(e.target.value)}
          options={priorities.map((p) => ({ value: p, label: t(p) }))} />
        <textarea className="ex-input min-h-[160px] text-xs" value={text} onChange={(e) => setText(e.target.value)}
          aria-label={t('Document text')} placeholder={t('Paste the document text, or choose a text file.')} data-testid="document-text" />
        <label className="ex-btn-secondary cursor-pointer">
          <FileUp className="h-4 w-4" aria-hidden="true" /> {t('Choose a text file')}
          <input type="file" accept=".txt,.csv,.md,text/plain" className="sr-only" onChange={(e) => readFile(e.target.files?.[0])} />
        </label>
        {error && <Notice tone="danger">{error}</Notice>}
      </div>
    </Modal>
  );
}
