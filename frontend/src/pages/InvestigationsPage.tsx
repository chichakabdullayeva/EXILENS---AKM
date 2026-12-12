import { ExternalLink, LifeBuoy, Plus, Ticket } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { CaseDetail, CaseItem, CaseList } from '../api/types';
import { DataTable } from '../components/DataTable';
import { Drawer, Modal } from '../components/Modal';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, FormInput, KeyValue, LoadingState, PageHeader, Select, SeverityBadge, StatusBadge,
  TextArea,
} from '../components/ui';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const CASE_TONES: Record<string, 'warning' | 'info' | 'success' | 'neutral'> = {
  Open: 'warning', Investigating: 'info', Resolved: 'success', Closed: 'neutral',
};
const JIRA_TONES: Record<string, 'success' | 'warning' | 'neutral'> = {
  'Jira ticket linked': 'success', 'Awaiting Jira verification': 'warning', 'No Jira ticket yet': 'neutral', 'Not configured': 'neutral',
};

function EvidencePicker({ options, selected, onChange }: {
  options: CaseList['findings']; selected: number[]; onChange: (ids: number[]) => void;
}) {
  const { t } = useI18n();
  const [filter, setFilter] = useState('');
  const shown = options.filter((f) => !filter || `#${f.id} ${f.indicator} ${f.source_name}`.toLowerCase().includes(filter.toLowerCase())).slice(0, 50);
  return (
    <fieldset>
      <legend className="ex-label">{t('Add evidence')}</legend>
      <input className="ex-input mb-2" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t('Filter findings')}
        aria-label={t('Filter findings')} />
      <div className="max-h-48 space-y-1 overflow-y-auto rounded border border-ink-700 p-2">
        {shown.map((f) => (
          <label key={f.id} className="flex cursor-pointer items-center gap-3 rounded px-2 py-1.5 text-sm hover:bg-ink-750">
            <input type="checkbox" className="accent-crimson-600" checked={selected.includes(f.id)}
              onChange={(e) => onChange(e.target.checked ? [...selected, f.id] : selected.filter((id) => id !== f.id))} />
            <span className="ex-mono w-10 text-zinc-400">#{f.id}</span>
            <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200">{f.indicator}</span>
            <SeverityBadge risk={f.risk} />
          </label>
        ))}
        {!shown.length && <p className="px-2 py-1 text-xs text-zinc-400">{t('No findings available.')}</p>}
      </div>
    </fieldset>
  );
}

function CaseForm({ list, detail, onSaved, onCancel }: {
  list: CaseList; detail?: CaseDetail; onSaved: (id: number) => void; onCancel: () => void;
}) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const current = detail?.case;
  const [title, setTitle] = useState(current?.title ?? '');
  const [status, setStatus] = useState(current?.status ?? 'Open');
  const [assignee, setAssignee] = useState(current?.assignee_id ?? list.members[0]?.id ?? 0);
  const [note, setNote] = useState('');
  const [evidence, setEvidence] = useState<number[]>([]);
  const linked = new Set(detail?.evidence.map((e) => e.id) ?? []);
  const submit = async () => {
    const result = await action.run(() => (current
      ? api.updateCase(current.id, { title: title.trim(), note: note.trim(), status, assignee_id: assignee, add_finding_ids: evidence, revision: current.revision })
      : api.createCase({ title: title.trim(), note: note.trim(), status, assignee_id: assignee, finding_ids: evidence })));
    if (result.ok) {
      notify('success', current ? t('Investigation updated.') : t('Investigation #{id} opened.', { id: result.value.id }));
      onSaved(result.value.id);
    } else notify('error', t(result.error.message));
  };
  const canSave = title.trim() && note.trim() && (current || evidence.length);
  return (
    <div className="space-y-4" data-testid="case-form">
      <FormInput label={t('Incident title')} value={title} maxLength={150} onChange={(e) => setTitle(e.target.value)} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Select label={t('Incident status')} value={status} onChange={(e) => setStatus(e.target.value)}
          options={list.states.map((s) => ({ value: s, label: t(s) }))} />
        <Select label={t('Assigned to')} value={String(assignee)} onChange={(e) => setAssignee(Number(e.target.value))}
          options={list.members.map((m) => ({ value: String(m.id), label: m.email }))} />
      </div>
      <EvidencePicker options={list.findings.filter((f) => !linked.has(f.id))} selected={evidence} onChange={setEvidence} />
      <TextArea label={t('Investigation note')} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)}
        hint={t('Every save records a note in the investigation timeline.')} />
      <div className="flex justify-end gap-2">
        <button type="button" className="ex-btn-secondary" onClick={onCancel}>{t('Cancel')}</button>
        <button type="button" className="ex-btn-primary" onClick={submit} disabled={action.pending || !canSave} data-testid="save-case">
          {t('Save incident')}
        </button>
      </div>
    </div>
  );
}

function JiraPanel({ detail, onChanged }: { detail: CaseDetail; onChanged: () => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [key, setKey] = useState('');
  const jira = detail.jira;
  const create = async () => {
    const result = await action.run(() => api.createCaseJira(detail.case.id));
    if (result.ok) notify('success', t('Jira ticket {key} linked.', { key: result.value.key }));
    else notify('error', t(result.error.message));
    onChanged();
  };
  const verify = async () => {
    const result = await action.run(() => api.verifyCaseJira(detail.case.id, key.trim()));
    if (result.ok) notify('success', t('Jira ticket linked'));
    else notify('error', t(result.error.message));
    onChanged();
  };
  return (
    <section className="rounded border border-ink-700 p-4" data-testid="jira-panel">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white"><Ticket className="h-4 w-4 text-sky-300" aria-hidden="true" />Jira Cloud</h3>
        <StatusBadge label={jira.state} tone={JIRA_TONES[jira.state] ?? 'neutral'} />
      </div>
      {jira.key && jira.url && (
        <a href={jira.url} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex items-center gap-1.5 text-sm text-sky-300 hover:text-sky-200">
          <ExternalLink className="h-4 w-4" aria-hidden="true" /> Jira · {jira.key}
        </a>
      )}
      {!jira.configured && !jira.key && <p className="mt-2 text-xs text-zinc-400">{t('A workspace Owner can connect Jira Cloud in Settings.')}</p>}
      {jira.configured && jira.state === 'No Jira ticket yet' && (
        <button type="button" className="ex-btn-secondary mt-3" onClick={create} disabled={action.pending}>{t('Create Jira ticket')}</button>
      )}
      {jira.label && (
        <div className="mt-3 space-y-2">
          <p className="text-xs text-zinc-400">{t('Search Jira for this label to verify the ticket.')}</p>
          <code className="ex-mono block rounded bg-ink-750 px-2 py-1 text-zinc-200">{jira.label}</code>
          {jira.configured && (
            <div className="flex gap-2">
              <input className="ex-input" value={key} onChange={(e) => setKey(e.target.value)} maxLength={64} placeholder="SEC-123" aria-label={t('Jira ticket key')} />
              <button type="button" className="ex-btn-secondary" onClick={verify} disabled={action.pending || key.trim().length < 3}>{t('Link Jira ticket')}</button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function CaseDrawer({ id, list, onClose, onChanged }: { id: number; list: CaseList; onClose: () => void; onChanged: () => void }) {
  const { t, formatDate } = useI18n();
  const navigate = useNavigate();
  const detail = useApi(() => api.caseDetail(id), [id]);
  const [editing, setEditing] = useState(false);
  const d = detail.data;
  useEffect(() => setEditing(false), [id]);
  return (
    <Drawer open onClose={onClose} title={d ? `#${d.case.id} · ${d.case.title}` : t('Investigation')}>
      {detail.error && <ErrorState message={detail.error.message} onRetry={detail.reload} />}
      {!d && !detail.error && <LoadingState />}
      {d && (editing ? (
        <CaseForm list={list} detail={d} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); detail.reload(); onChanged(); }} />
      ) : (
        <div className="space-y-4" data-testid="case-detail">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge label={d.case.status} tone={CASE_TONES[d.case.status]} dot />
            <SeverityBadge risk={d.case.severity} />
            <button type="button" className="ex-btn-secondary ml-auto" onClick={() => setEditing(true)} data-testid="edit-case">{t('Update investigation')}</button>
          </div>
          <dl className="grid grid-cols-2 gap-4">
            <KeyValue label={t('Assigned to')}>{d.case.assignee ?? '—'}</KeyValue>
            <KeyValue label={t('linked findings')}>{d.case.findings}</KeyValue>
          </dl>
          <JiraPanel detail={d} onChanged={detail.reload} />
          <section>
            <h3 className="mb-2 text-sm font-semibold text-white">{t('Linked evidence')}</h3>
            <ul className="divide-y divide-ink-700">
              {d.evidence.map((e) => (
                <li key={e.id}>
                  <button type="button" className="flex w-full items-center gap-3 py-2 text-left hover:bg-[var(--ex-row-hover)]" onClick={() => navigate(`/findings?id=${e.id}`)}>
                    <span className="ex-mono w-10 text-zinc-400">#{e.id}</span>
                    <span className="ex-mono min-w-0 flex-1 truncate text-zinc-200">{e.indicator}</span>
                    <span className="hidden text-xs text-zinc-400 sm:block">{e.source_name}</span>
                    <SeverityBadge risk={e.risk} />
                  </button>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h3 className="mb-3 text-sm font-semibold text-white">{t('Investigation timeline')}</h3>
            <ol className="relative space-y-4 border-l border-ink-600 pl-5">
              {d.events.map((event) => (
                <li key={event.id} className="relative">
                  <span className="absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full bg-crimson-500" aria-hidden="true" />
                  <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                    <StatusBadge label={event.status} tone={CASE_TONES[event.status]} />
                    <span>{event.author}</span><span>·</span><span>{formatDate(event.created_at)}</span>
                    {event.assignee && <span>· {t('Assigned to')}: {event.assignee}</span>}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-zinc-200">{event.note}</p>
                </li>
              ))}
            </ol>
          </section>
        </div>
      ))}
    </Drawer>
  );
}

export default function InvestigationsPage() {
  const { t } = useI18n();
  const { version, bump } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const [status, setStatus] = useState('');
  const list = useApi(() => api.cases(), [version]);
  const selected = Number(params.get('id')) || null;
  const data = list.data;
  const rows = data?.items.filter((c) => !status || c.status === status) ?? [];
  const open = data?.items.filter((c) => c.status === 'Open' || c.status === 'Investigating').length ?? 0;

  return (
    <div data-testid="page-investigations">
      <PageHeader title={t('Investigations')} subtitle={t('Track incidents, related findings and linked tickets.')}
        actions={<button type="button" className="ex-btn-primary" onClick={() => setCreating(true)} disabled={!data?.findings.length} data-testid="new-case">
          <Plus className="h-4 w-4" aria-hidden="true" /> {t('New incident')}</button>} />
      {list.error && <div className="ex-card"><ErrorState message={list.error.message} onRetry={list.reload} /></div>}
      {!data && !list.error && <LoadingState />}
      {data && (
        <ChartCard title={t('{count} open incidents', { count: open })} subtitle={t('{count} incidents in total', { count: data.items.length })}
          actions={<select className="ex-input h-8 w-auto py-1 text-xs" value={status} onChange={(e) => setStatus(e.target.value)} aria-label={t('Incident status')}>
            <option value="">{t('All statuses')}</option>
            {data.states.map((s) => <option key={s} value={s}>{t(s)}</option>)}
          </select>}>
          <DataTable testId="cases-table" caption={t('Investigations')} rows={rows} rowKey={(c) => c.id}
            onRowClick={(c) => setParams({ id: String(c.id) })}
            empty={<EmptyState icon={LifeBuoy} title={t('No incidents yet')} description={t('Open an incident and link findings as evidence to track an investigation.')} />}
            columns={[
              { key: 'id', header: 'ID', render: (c: CaseItem) => <span className="ex-mono text-zinc-400">#{c.id}</span> },
              { key: 'title', header: t('Incident'), render: (c: CaseItem) => <span className="block max-w-[360px] truncate text-zinc-100">{c.title}</span> },
              { key: 'status', header: t('Status'), render: (c: CaseItem) => <StatusBadge label={c.status} tone={CASE_TONES[c.status]} dot /> },
              { key: 'severity', header: t('Severity'), render: (c: CaseItem) => <SeverityBadge risk={c.severity} /> },
              { key: 'assignee', header: t('Assigned to'), hideBelow: 'md', render: (c: CaseItem) => <span className="block max-w-[220px] truncate">{c.assignee ?? '—'}</span> },
              { key: 'findings', header: t('Findings'), hideBelow: 'sm', render: (c: CaseItem) => c.findings },
            ]} />
        </ChartCard>
      )}
      {data && (
        <Modal wide open={creating} onClose={() => setCreating(false)} title={t('New incident')}>
          <CaseForm list={data} onCancel={() => setCreating(false)} onSaved={(id) => { setCreating(false); bump(); setParams({ id: String(id) }); }} />
        </Modal>
      )}
      {data && selected && <CaseDrawer id={selected} list={data} onClose={() => setParams({})} onChanged={bump} />}
    </div>
  );
}
