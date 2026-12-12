import { Download, ExternalLink, FilePlus2, ListChecks, Search, ShieldOff } from 'lucide-react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { FindingDetail, FindingRow, TakedownRequest } from '../api/types';
import { DataTable, Pagination } from '../components/DataTable';
import { TakedownModal } from '../components/TakedownModal';
import { FindingTimeline } from '../components/ExposureTimeline';
import { ReportFiltersBar } from '../components/Filters';
import { Drawer, Modal } from '../components/Modal';
import { useToast } from '../components/Toast';
import {
  ChartCard, EmptyState, ErrorState, KeyValue, LoadingState, Notice, PageHeader, Select, SeverityBadge, SourceBadge,
  StatusBadge, Tabs, TextArea, FormInput,
} from '../components/ui';
import { useAction, useApi, useDebounced } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useFilters } from '../state/FiltersProvider';
import { useWorkspace } from '../state/WorkspaceProvider';

const EXPOSURE_TONE: Record<string, 'danger' | 'warning' | 'neutral' | 'success'> = {
  'Confirmed exposure': 'danger', 'Likely exposure': 'warning', 'Unverified finding': 'neutral', 'False positive': 'success',
};
const ATTRIBUTION_TONE: Record<string, 'success' | 'danger' | 'warning' | 'neutral'> = {
  Confirmed: 'danger', Rejected: 'success', 'Needs evidence': 'warning', Pending: 'neutral',
};

function ReviewForm({ detail, onSaved }: { detail: FindingDetail; onSaved: () => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [decision, setDecision] = useState('');
  const [note, setNote] = useState('');
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!decision || !note.trim()) {
      notify('error', t('Select a decision and enter a reason (1 to 1000 characters).'));
      return;
    }
    const result = await action.run(() => api.review(detail.finding.id, decision, note.trim(), detail.finding.review_revision));
    if (result.ok) {
      notify('success', t('Attribution decision saved.'));
      setNote('');
      setDecision('');
      onSaved();
    } else notify('error', t(result.error.message));
  };
  return (
    <form onSubmit={submit} className="space-y-3" data-testid="review-form">
      <Select label={t('Attribution decision')} value={decision} onChange={(e) => setDecision(e.target.value)}
        options={[{ value: '', label: t('Select a decision') }, ...detail.decisions.map((d) => ({ value: d, label: t(d) }))]} />
      <TextArea label={t('Decision reason')} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
      <button type="submit" className="ex-btn-primary" disabled={action.pending}>{t('Save decision')}</button>
    </form>
  );
}

function CreateInvestigation({ finding, open, onClose }: { finding: FindingRow; open: boolean; onClose: () => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const { bump } = useWorkspace();
  const action = useAction();
  const cases = useApi(() => api.cases(), [open]);
  const [title, setTitle] = useState('');
  const [note, setNote] = useState('');
  const [assignee, setAssignee] = useState<number | null>(null);
  useEffect(() => {
    if (open) {
      setTitle(`${t(finding.category)} · #${finding.id}`.slice(0, 150));
      setNote('');
    }
  }, [open, finding, t]);
  const members = cases.data?.members ?? [];
  const submit = async () => {
    const assigneeId = assignee ?? members[0]?.id;
    if (!assigneeId) return;
    const result = await action.run(() => api.createCase({
      title: title.trim(), note: note.trim(), status: 'Open', assignee_id: assigneeId, finding_ids: [finding.id],
    }));
    if (result.ok) {
      notify('success', t('Investigation #{id} opened.', { id: result.value.id }));
      bump();
      onClose();
    } else notify('error', t(result.error.message));
  };
  return (
    <Modal open={open} onClose={onClose} title={t('Create investigation')} footer={
      <>
        <button type="button" className="ex-btn-secondary" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="ex-btn-primary" onClick={submit} disabled={action.pending || !title.trim() || !note.trim() || !members.length}
          data-testid="create-investigation-submit">{t('Open investigation')}</button>
      </>}>
      <div className="space-y-4">
        <p className="text-sm text-zinc-400">{t('Evidence')}: <span className="ex-mono text-zinc-200">#{finding.id} · {finding.indicator}</span></p>
        <FormInput label={t('Incident title')} value={title} maxLength={150} onChange={(e) => setTitle(e.target.value)} />
        <Select label={t('Assigned to')} value={String(assignee ?? members[0]?.id ?? '')} onChange={(e) => setAssignee(Number(e.target.value))}
          options={members.map((m) => ({ value: String(m.id), label: m.email }))} />
        <TextArea label={t('Investigation note')} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
      </div>
    </Modal>
  );
}

function FindingDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, formatDate } = useI18n();
  const { notify } = useToast();
  const { bump } = useWorkspace();
  const detail = useApi(() => api.finding(id), [id]);
  const action = useAction();
  const [creating, setCreating] = useState(false);
  const [advice, setAdvice] = useState<{ summary: string; alternative: string; missing: string } | null>(null);
  const [takedown, setTakedown] = useState<{ request: TakedownRequest | null } | null>(null);
  const prepareTakedown = async () => {
    setTakedown({ request: null });
    const result = await action.run(() => api.findingTakedown(id));
    if (result.ok) setTakedown({ request: result.value });
    else {
      setTakedown(null);
      notify('error', t(result.error.message));
    }
  };
  const d = detail.data;
  const refresh = () => {
    detail.reload();
    bump();
  };
  const toggleSuppression = async (enabled: boolean) => {
    const result = await action.run(() => api.suppression(id, enabled));
    if (result.ok) {
      notify('success', t('Recurrence rule saved.'));
      detail.reload();
    } else notify('error', t(result.error.message));
  };
  const requestAdvice = async () => {
    const result = await action.run(() => api.advisory(id));
    if (result.ok) setAdvice(result.value);
    else notify('error', t(result.error.message));
  };
  return (
    <Drawer open onClose={onClose} title={t('Finding #{id}', { id })}>
      {detail.error && <ErrorState message={detail.error.message} onRetry={detail.reload} />}
      {!d && !detail.error && <LoadingState />}
      {d && (
        <div className="space-y-4" data-testid="finding-detail">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge risk={d.finding.risk} />
            <StatusBadge label={d.finding.exposure} tone={EXPOSURE_TONE[d.finding.exposure] ?? 'neutral'} />
            <StatusBadge label={d.finding.attribution} tone={ATTRIBUTION_TONE[d.finding.attribution] ?? 'neutral'} dot />
            {d.finding.origin === 'Synthetic demo' && <StatusBadge label="Synthetic demo" tone="warning" />}
          </div>
          <div className="rounded border border-ink-700 bg-[var(--ex-th)] px-4 py-3">
            <p className="text-xs text-zinc-400">{t('Masked indicator')}</p>
            <p className="ex-mono mt-1 break-all text-base text-white">{d.finding.indicator}</p>
            {d.canary_given_to && (
              <p className="mt-2 text-sm text-amber-200" data-testid="canary-given-to">
                {t('Canary address given only to: {party}', { party: d.canary_given_to })}
              </p>
            )}
          </div>
          {d.playbook.length > 0 && (
            <section className="rounded border border-sky-400/20 bg-sky-400/[0.04] px-4 py-3" data-testid="finding-playbook">
              <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-white">
                <ListChecks className="h-4 w-4 text-sky-300" aria-hidden="true" /> {t('What to do now')}
              </h3>
              {d.playbook_guide && (
                <div className="mb-2 flex flex-wrap gap-2" data-testid="playbook-meta">
                  <StatusBadge label={t(d.playbook_guide.urgency)} tone={d.playbook_guide.urgency === 'Act within 1 hour' ? 'danger' : d.playbook_guide.urgency === 'Act within 24 hours' ? 'warning' : 'neutral'} />
                  <StatusBadge label={t('Owner: {team}', { team: t(d.playbook_guide.owner) })} tone="neutral" />
                </div>
              )}
              <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-200">
                {d.playbook.map((step) => <li key={step}>{t(step)}</li>)}
              </ol>
              {d.playbook_guide && (
                <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
                  <KeyValue label={t('Evidence to keep')}>
                    <ul className="list-disc pl-4 text-zinc-300">{d.playbook_guide.evidence.map((item) => <li key={item}>{t(item)}</li>)}</ul>
                  </KeyValue>
                  <KeyValue label={t('Done when')}><span className="text-zinc-300">{t(d.playbook_guide.done_when)}</span></KeyValue>
                </dl>
              )}
              {d.finding.type === 'lookalike' && (
                <button type="button" className="ex-btn-secondary mt-3" onClick={prepareTakedown} disabled={action.pending}
                  data-testid="prepare-takedown">{t('Prepare a takedown request')}</button>
              )}
            </section>
          )}
          <dl className="grid grid-cols-2 gap-4">
            <KeyValue label={t('Category')}>{t(d.finding.category)}</KeyValue>
            <KeyValue label={t('Source')}><SourceBadge source={d.finding.source} /> <span className="text-zinc-400">· {d.finding.source_name}</span></KeyValue>
            <KeyValue label={t('Asset')}>{d.finding.asset}</KeyValue>
            <KeyValue label={t('Business priority')}>{t(d.finding.business_priority)} · BPS {d.finding.bps}</KeyValue>
            <KeyValue label="TCS">{d.finding.tcs}</KeyValue>
            <KeyValue label={t('Detected UTC')}>{formatDate(d.finding.detected_at)}</KeyValue>
            <KeyValue label={t('Visibility')}>{t(d.finding.visibility)}</KeyValue>
            <KeyValue label={t('Validity')}>{t(d.finding.validity)}</KeyValue>
          </dl>
          <div>
            <p className="text-xs text-zinc-400">{t('Score explanation')}</p>
            <p className="mt-1 text-sm text-zinc-300">{d.finding.tcs_reason}</p>
            <p className="mt-2 text-xs text-zinc-400">{t('Detector reasons')}: <span className="text-zinc-300">{d.finding.reason}</span></p>
          </div>
          {d.finding.url && d.finding.url.startsWith('https://') && (
            <a href={d.finding.url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1.5 text-sm text-sky-300 hover:text-sky-200">
              <ExternalLink className="h-4 w-4" aria-hidden="true" /> {t('Open source URL')}
            </a>
          )}

          <section>
            <h3 className="mb-2 text-sm font-semibold text-white">{t('Versioned evidence')}</h3>
            {d.evidence.length ? (
              <ul className="space-y-1.5 text-xs text-zinc-300">
                {d.evidence.map((e) => (
                  <li key={e.id} className="ex-mono">#{e.id} · {e.origin} · {t(e.visibility)} · {t(e.validity)} · {t(e.environment)} · {formatDate(e.created_at)}</li>
                ))}
              </ul>
            ) : <p className="text-xs text-zinc-400">{t('No versioned evidence for this finding.')}</p>}
            {d.advisory_available && (
              <div className="mt-3">
                <button type="button" className="ex-btn-secondary" onClick={requestAdvice} disabled={action.pending}>{t('Request advisory analysis')}</button>
                {advice && (
                  <dl className="mt-3 space-y-2 rounded border border-ink-600 p-3 text-sm">
                    <KeyValue label={t('Summary')}>{advice.summary}</KeyValue>
                    <KeyValue label={t('Alternative explanation')}>{advice.alternative}</KeyValue>
                    <KeyValue label={t('Missing fact')}>{advice.missing}</KeyValue>
                  </dl>
                )}
              </div>
            )}
          </section>

          <section>
            <h3 className="mb-2 text-sm font-semibold text-white">{t('Exposure timeline')}</h3>
            <FindingTimeline id={id} />
          </section>

          <section>
            <h3 className="mb-2 text-sm font-semibold text-white">{t('Investigations')}</h3>
            {d.investigations.length ? (
              <ul className="space-y-1 text-sm">
                {d.investigations.map((c) => (
                  <li key={c.id}><Link to={`/investigations?id=${c.id}`} className="text-sky-300 hover:text-sky-200">#{c.id} · {c.title}</Link> <StatusBadge label={c.status} /></li>
                ))}
              </ul>
            ) : <p className="text-xs text-zinc-400">{t('Not linked to an investigation.')}</p>}
            <button type="button" className="ex-btn-secondary mt-3" onClick={() => setCreating(true)} data-testid="create-investigation">
              <FilePlus2 className="h-4 w-4" aria-hidden="true" /> {t('Create investigation')}
            </button>
          </section>

          <section>
            <h3 className="mb-2 text-sm font-semibold text-white">{t('Review finding attribution')}</h3>
            <p className="mb-3 text-xs text-zinc-400">{t('BPS follows the affected asset or workspace policy. Exposure and credential validity are evaluated separately.')}</p>
            {d.reviews.length > 0 && (
              <ul className="mb-4 space-y-2">
                {d.reviews.map((r) => (
                  <li key={r.revision} className="rounded border border-ink-700 px-3 py-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge label={r.decision} tone={ATTRIBUTION_TONE[r.decision]} />
                      <span className="text-xs text-zinc-400">{r.reviewer} · {formatDate(r.created_at)}</span>
                    </div>
                    <p className="mt-1 text-zinc-300">{r.note}</p>
                  </li>
                ))}
              </ul>
            )}
            <ReviewForm detail={d} onSaved={refresh} />
            {d.finding.attribution === 'Rejected' && (
              <div className="mt-4 rounded border border-ink-700 p-3">
                <p className="mb-2 text-xs text-zinc-400">{t('Suppress repeated weak matches for this asset and source for 30 days.')}</p>
                <button type="button" className="ex-btn-secondary" disabled={action.pending}
                  onClick={() => toggleSuppression(!d.suppressed)}>
                  <ShieldOff className="h-4 w-4" aria-hidden="true" />
                  {d.suppressed ? t('Allow future matches') : t('Suppress future matches')}
                </button>
              </div>
            )}
          </section>
          <CreateInvestigation finding={d.finding} open={creating} onClose={() => { setCreating(false); detail.reload(); }} />
          {takedown && <TakedownModal request={takedown.request} loading={!takedown.request} onClose={() => setTakedown(null)} />}
        </div>
      )}
    </Drawer>
  );
}

export default function FindingsPage() {
  const { t, formatShort } = useI18n();
  const { filters } = useFilters();
  const { workspace, version } = useWorkspace();
  const { notify } = useToast();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<'findings' | 'related'>('findings');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [sort, setSort] = useState('priority');
  const debounced = useDebounced(search.trim(), 300);
  const exporting = useAction();
  const selected = Number(params.get('id')) || null;

  useEffect(() => setPage(1), [debounced, filters, pageSize, sort]);
  const list = useApi(() => api.findings(filters, { search: debounced, page, page_size: pageSize, sort }),
    [filters, debounced, page, pageSize, sort, version]);
  const related = useApi(() => (tab === 'related' ? api.relatedFindings(filters.include_demo) : Promise.resolve([])),
    [tab, filters.include_demo, version]);

  const columns = useMemo(() => [
    { key: 'id', header: 'ID', hideBelow: 'sm' as const, render: (row: FindingRow) => <span className="ex-mono text-zinc-400">#{row.id}</span> },
    { key: 'indicator', header: t('Masked indicator'), render: (row: FindingRow) => (
      <span className="min-w-0">
        <span className="ex-mono block max-w-[170px] truncate text-zinc-100 sm:max-w-[280px]" title={row.indicator}>{row.indicator}</span>
        <span className="block truncate text-xs text-zinc-400">{t(row.category)}{row.origin === 'Synthetic demo' ? ` · ${t('Synthetic demo')}` : ''}</span>
      </span>) },
    { key: 'risk', header: t('Risk'), render: (row: FindingRow) => <SeverityBadge risk={row.risk} /> },
    { key: 'exposure', header: t('Exposure'), hideBelow: 'md' as const,
      render: (row: FindingRow) => <StatusBadge label={row.exposure} tone={EXPOSURE_TONE[row.exposure] ?? 'neutral'} /> },
    { key: 'bps', header: 'BPS/TCS', hideBelow: 'xl' as const, render: (row: FindingRow) => <span className="tabular-nums">{row.bps} / {row.tcs}</span> },
    { key: 'attribution', header: t('Attribution'), hideBelow: 'lg' as const,
      render: (row: FindingRow) => <StatusBadge label={row.attribution} tone={ATTRIBUTION_TONE[row.attribution]} dot /> },
    { key: 'source', header: t('Source'), hideBelow: 'sm' as const, render: (row: FindingRow) => <SourceBadge source={row.source} /> },
    { key: 'detected', header: t('Detected'), hideBelow: 'lg' as const,
      render: (row: FindingRow) => <span className="ex-mono whitespace-nowrap text-zinc-400">{formatShort(row.detected_at)}</span> },
  ], [t, formatShort]);

  const exportCsv = async () => {
    const result = await exporting.run(() => api.exportCsv(filters));
    if (!result.ok) notify('error', t(result.error.message));
  };

  return (
    <div data-testid="page-findings">
      <PageHeader title={t('Workspace findings')} subtitle={t('Indicators are masked. Review evidence and record an attribution decision.')}
        actions={<>
          <ReportFiltersBar sources={workspace?.sources_present ?? []} />
          <button type="button" className="ex-btn-secondary h-10" onClick={exportCsv} disabled={exporting.pending}>
            <Download className="h-4 w-4" aria-hidden="true" /> {t('Export CSV')}
          </button>
        </>} />
      <Tabs active={tab} onChange={setTab} tabs={[{ id: 'findings', label: t('Findings') }, { id: 'related', label: t('Related findings across sources') }]} />
      {tab === 'findings' ? (
        <ChartCard title={t('{count} matching findings', { count: list.data?.total ?? 0 })}
          actions={<div className="flex items-center gap-2">
            <label className="sr-only" htmlFor="sort">{t('Sort by')}</label>
            <select id="sort" className="ex-input h-8 w-auto py-1 text-xs" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="priority">{t('Priority (BPS, TCS)')}</option>
              <option value="detected">{t('Newest first')}</option>
              <option value="risk">{t('Risk')}</option>
            </select>
          </div>}>
          <div className="relative mb-4">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" aria-hidden="true" />
            <input className="ex-input pl-9" value={search} onChange={(e) => setSearch(e.target.value)} maxLength={120}
              placeholder={t('Finding ID, masked indicator, asset or source')} aria-label={t('Search findings')} data-testid="findings-search" />
          </div>
          {list.error && <ErrorState message={list.error.message} onRetry={list.reload} />}
          {!list.data && !list.error && <LoadingState />}
          {list.data && (
            <>
              <DataTable testId="findings-table" caption={t('Workspace findings')} rows={list.data.items} rowKey={(row) => row.id}
                onRowClick={(row) => setParams({ id: String(row.id) })} columns={columns}
                empty={<EmptyState icon={Search} title={t('No findings match your search and workspace filters.')}
                  description={t('Clear the search or widen the filters. New findings appear after an approved source check.')} />} />
              {list.data.total > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <Pagination page={page} pageSize={pageSize} total={list.data.total} onPage={setPage} />
                  <label className="mt-4 flex items-center gap-2 text-xs text-zinc-400">
                    {t('Rows per page')}
                    <select className="ex-input h-8 w-auto py-0 text-xs" value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))}>
                      {[10, 25, 50, 100].map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </label>
                </div>
              )}
            </>
          )}
        </ChartCard>
      ) : (
        <ChartCard title={t('Related findings across sources')} subtitle={t('The same masked indicator observed in more than one source.')}>
          {related.loading && <LoadingState />}
          {related.data && (related.data.length ? (
            <DataTable caption={t('Related findings across sources')} rows={related.data} rowKey={(row) => row.finding_ids.join('-')}
              columns={[
                { key: 'indicator', header: t('Indicator'), render: (row) => <span className="ex-mono">{row.indicator}</span> },
                { key: 'type', header: t('Type'), render: (row) => row.type },
                { key: 'sources', header: t('Sources'), render: (row) => row.sources.join(', ') },
                { key: 'ids', header: t('Finding IDs'), render: (row) => row.finding_ids.map((id) => (
                  <button key={id} type="button" className="mr-2 text-sky-300 hover:text-sky-200" onClick={() => setParams({ id: String(id) })}>#{id}</button>)) },
              ]} />
          ) : <EmptyState title={t('No matching indicators across distinct sources.')} />)}
        </ChartCard>
      )}
      {selected && list.data && !list.data.items.some((row) => row.id === selected) && list.data.total === 0 && (
        <div className="mt-4"><Notice tone="warning">{t('Finding #{id} is hidden by the current report filters. Widen the filters to see it.', { id: selected })}</Notice></div>
      )}
      {selected && <FindingDrawer id={selected} onClose={() => setParams({})} />}
    </div>
  );
}
