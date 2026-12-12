import { CloudUpload, DatabaseBackup, Download, Loader2 } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { PlatformSettings as Settings } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useToast } from './Toast';
import { ChartCard, ErrorState, FormInput, KeyValue, LoadingState, Notice, StatusBadge } from './ui';

/** Encrypted backups: download now, and a daily off-site copy to an S3-compatible bucket. */
export function PlatformBackups() {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const settings = useApi(() => api.platformSettings(), []);
  const action = useAction();
  const [current, setCurrent] = useState<Settings | null>(null);
  const s = current ?? settings.data;
  const [form, setForm] = useState<{ endpoint?: string; region?: string; bucket?: string; access?: string; secret?: string }>({});
  const [downloading, setDownloading] = useState(false);

  const download = async () => {
    setDownloading(true);
    try {
      await api.downloadBackup();
      notify('success', t('Encrypted backup downloaded. Keep it with the encryption key in a safe place.'));
    } catch (error) {
      notify('error', t((error as Error).message));
    } finally {
      setDownloading(false);
    }
  };
  const save = async () => {
    if (!s) return;
    const body: Record<string, string> = {
      backup_s3_endpoint: (form.endpoint ?? s.backup_s3_endpoint).trim(),
      backup_s3_region: (form.region ?? s.backup_s3_region).trim(),
      backup_s3_bucket: (form.bucket ?? s.backup_s3_bucket).trim(),
    };
    if (form.access?.trim()) body.backup_s3_access_key = form.access.trim();
    if (form.secret?.trim()) body.backup_s3_secret_key = form.secret.trim();
    const result = await action.run(() => api.savePlatformSettings(body));
    if (result.ok) {
      setCurrent(result.value);
      setForm({});
      notify('success', t('Settings saved.'));
    } else notify('error', t(result.error.message));
  };
  const uploadNow = async () => {
    const result = await action.run(() => api.offsiteBackup());
    if (result.ok) {
      notify('success', t('Backup uploaded to off-site storage.'));
      settings.reload();
      setCurrent(null);
    } else notify('error', t(result.error.message));
  };

  return (
    <div className="space-y-4" data-testid="platform-backups">
      <ChartCard title={t('Download a backup')}
        subtitle={t('The whole database, compressed and encrypted. It can only be read with the backup key (EXILENS_BACKUP_KEY, or the platform encryption key).')}>
        <div className="space-y-4">
          <button type="button" className="ex-btn-primary" onClick={download} disabled={downloading} data-testid="backup-download">
            {downloading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Download className="h-4 w-4" aria-hidden="true" />}
            {t('Download an encrypted backup')}
          </button>
          <Notice tone="info">{t('Restore into an empty database with: python tools/restore_backup.py <file> <database URL>. Keep the key outside the hosting provider; without it the backup cannot be read.')}</Notice>
        </div>
      </ChartCard>
      <ChartCard title={t('Daily off-site copy')} testId="backup-offsite"
        subtitle={t('Uploads one encrypted backup a day to any S3-compatible bucket: Backblaze B2 and Cloudflare R2 include 10 GB free. Set a lifecycle rule in the bucket to delete old copies.')}
        actions={s && <StatusBadge dot label={s.backup_ready ? t('Active') : t('Not configured')} tone={s.backup_ready ? 'success' : 'neutral'} />}>
        {settings.error && <ErrorState message={settings.error.message} onRetry={settings.reload} />}
        {!s && !settings.error && <LoadingState />}
        {s && (
          <div className="space-y-4">
            <div className="grid gap-3 md:grid-cols-3">
              <FormInput label={t('Endpoint')} placeholder="https://s3.us-west-004.backblazeb2.com" maxLength={200}
                value={form.endpoint ?? s.backup_s3_endpoint} onChange={(e) => setForm({ ...form, endpoint: e.target.value })} />
              <FormInput label={t('Region')} placeholder="us-west-004 / auto" maxLength={40}
                value={form.region ?? s.backup_s3_region} onChange={(e) => setForm({ ...form, region: e.target.value })} />
              <FormInput label={t('Bucket')} placeholder="exilens-backups" maxLength={63}
                value={form.bucket ?? s.backup_s3_bucket} onChange={(e) => setForm({ ...form, bucket: e.target.value })} />
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <FormInput label={t('Access key ID')} type="password" autoComplete="off" maxLength={200} value={form.access ?? ''}
                hint={s.backup_s3_access_key.configured ? t('Saved. Leave empty to keep it.') : t('Stored encrypted. It is never shown again.')}
                onChange={(e) => setForm({ ...form, access: e.target.value })} />
              <FormInput label={t('Secret access key')} type="password" autoComplete="off" maxLength={200} value={form.secret ?? ''}
                hint={s.backup_s3_secret_key.configured ? t('Saved. Leave empty to keep it.') : t('Stored encrypted. It is never shown again.')}
                onChange={(e) => setForm({ ...form, secret: e.target.value })} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="ex-btn-primary" onClick={save} disabled={action.pending}>
                <DatabaseBackup className="h-4 w-4" aria-hidden="true" />{t('Save storage settings')}</button>
              <button type="button" className="ex-btn-secondary" onClick={uploadNow} disabled={action.pending || !s.backup_ready}>
                <CloudUpload className="h-4 w-4" aria-hidden="true" />{t('Upload a backup now')}</button>
            </div>
            <dl><KeyValue label={t('Last off-site backup')}>{s.backup_last_upload ? formatDate(s.backup_last_upload) : '—'}</KeyValue></dl>
          </div>
        )}
      </ChartCard>
    </div>
  );
}
