import { Network } from 'lucide-react';
import { useMemo, useState, type FormEvent, type KeyboardEvent } from 'react';
import { api } from '../api/endpoints';
import type { AssetGraph as Graph, AssetGraphNode } from '../api/types';
import { useAction, useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { useToast } from './Toast';
import { ChartCard, EmptyState, ErrorState, FormInput, KeyValue, LoadingState, Notice, StatusBadge } from './ui';

const NODE_W = 188;
const NODE_H = 34;
const ROW = 46;
const COL = 250;
const PAD = 16;
/** Column of each kind: organisation-wide identifiers, domains, what lives under a domain, software. */
const COLUMN: Record<string, number> = {
  Brand: 0, 'Cloud tenant': 0, ASN: 0, 'Project reference': 0, Repository: 0, 'Key identifier': 0, 'Secret SHA-256': 0,
  'Document SHA-256': 0, Domain: 1, Email: 2, 'Canary email': 2, IP: 2, Software: 3,
};

export interface Placed extends AssetGraphNode { x: number; y: number }

/** Column layout: each kind in its column; nodes under a domain are ordered like their domain to limit crossings. */
export function layout(graph: Graph): { nodes: Placed[]; width: number; height: number } {
  const parentOf = new Map<string, string>();
  for (const edge of graph.edges) if (!parentOf.has(edge.from)) parentOf.set(edge.from, edge.to);
  const columns: AssetGraphNode[][] = [[], [], [], []];
  for (const node of graph.nodes) columns[COLUMN[node.kind] ?? 2].push(node);
  const order = new Map<string, number>();
  columns[1].forEach((node, index) => order.set(node.id, index));
  const rank = (node: AssetGraphNode) => {
    let parent = parentOf.get(node.id);
    for (let hops = 0; parent && !order.has(parent) && hops < 3; hops += 1) parent = parentOf.get(parent);
    return parent !== undefined && order.has(parent) ? order.get(parent)! : Number.MAX_SAFE_INTEGER;
  };
  for (const column of [columns[0], columns[2], columns[3]]) column.sort((a, b) => rank(a) - rank(b) || a.label.localeCompare(b.label));
  const used = columns.map((column, index) => ({ column, index })).filter(({ column }) => column.length);
  const placed: Placed[] = [];
  used.forEach(({ column }, position) => column.forEach((node, row) => placed.push({ ...node, x: PAD + position * COL, y: PAD + row * ROW })));
  const tallest = Math.max(1, ...used.map(({ column }) => column.length));
  return { nodes: placed, width: PAD * 2 + Math.max(0, used.length - 1) * COL + NODE_W, height: PAD * 2 + (tallest - 1) * ROW + NODE_H };
}

function tone(node: AssetGraphNode) {
  if (node.high > 0) return { stroke: 'rgb(var(--c-crimson-400))', fill: 'rgba(225, 29, 72, 0.12)' };
  if (node.findings > 0) return { stroke: 'rgb(var(--c-amber-300))', fill: 'rgba(245, 158, 11, 0.10)' };
  return { stroke: 'rgb(var(--c-zinc-600))', fill: 'transparent' };
}

function OwnerForm({ node, onSaved }: { node: AssetGraphNode; onSaved: () => void }) {
  const { t } = useI18n();
  const { notify } = useToast();
  const action = useAction();
  const [team, setTeam] = useState(node.team ?? '');
  const [contact, setContact] = useState('');
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await action.run(() => api.setAssetOwner(node.asset_id!, team.trim(), contact.trim() || null));
    if (result.ok) {
      notify('success', t('Owner team saved.'));
      onSaved();
    } else notify('error', t(result.error.message));
  };
  return (
    <form onSubmit={submit} className="mt-3 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" data-testid="asset-owner-form">
      <FormInput label={t('Owner team')} value={team} maxLength={80} onChange={(e) => setTeam(e.target.value)} />
      <FormInput label={t('Contact email (optional)')} type="email" value={contact} maxLength={254} onChange={(e) => setContact(e.target.value)}
        hint={t('Alerts for this asset are also emailed to this address (masked indicators only).')} />
      <button type="submit" className="ex-btn-secondary" disabled={action.pending}>{t('Save owner')}</button>
    </form>
  );
}

/** Who owns which asset, how assets relate and where the open exposure sits. */
export function AssetGraph({ canManage }: { canManage: boolean }) {
  const { t } = useI18n();
  const { version, bump } = useWorkspace();
  const graph = useApi(() => api.assetGraph(), [version]);
  const [selected, setSelected] = useState<string | null>(null);
  const placed = useMemo(() => (graph.data ? layout(graph.data) : null), [graph.data]);
  const byId = useMemo(() => new Map(placed?.nodes.map((n) => [n.id, n]) ?? []), [placed]);
  const node = selected ? byId.get(selected) : undefined;
  const choose = (id: string) => setSelected((current) => (current === id ? null : id));
  const onKey = (event: KeyboardEvent, id: string) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      choose(id);
    }
  };

  return (
    <ChartCard testId="asset-graph" title={t('Asset ownership graph')}
      subtitle={t('Assets, the relationships you recorded and those derived from the values (dashed), owner teams and open findings.')}>
      {graph.error && <ErrorState message={graph.error.message} onRetry={graph.reload} />}
      {!graph.data && !graph.error && <LoadingState />}
      {graph.data && !graph.data.nodes.length && <EmptyState icon={Network} title={t('No assets registered in this workspace.')} />}
      {graph.data && placed && graph.data.nodes.length > 0 && (
        <>
          {graph.data.unowned_with_findings > 0 && (
            <div className="mb-3"><Notice tone="warning">
              {t('{count} assets with open findings have no owner team. Select an asset to record who acts on it.', { count: graph.data.unowned_with_findings })}
            </Notice></div>
          )}
          <div className="overflow-auto rounded border border-ink-700" style={{ maxHeight: 520 }}>
            <svg width={placed.width} height={placed.height} aria-labelledby="asset-graph-title" data-testid="asset-graph-svg">
              <title id="asset-graph-title">{t('Asset ownership graph')}</title>
              {graph.data.edges.map((edge, index) => {
                const from = byId.get(edge.from);
                const to = byId.get(edge.to);
                if (!from || !to) return null;
                const leftToRight = from.x > to.x;
                const [a, b] = leftToRight ? [to, from] : [from, to];
                const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2, x2 = b.x, y2 = b.y + NODE_H / 2;
                const same = a.x === b.x;
                const path = same
                  ? `M ${a.x + NODE_W} ${y1} C ${a.x + NODE_W + 40} ${y1}, ${b.x + NODE_W + 40} ${y2}, ${b.x + NODE_W} ${y2}`
                  : `M ${x1} ${y1} C ${(x1 + x2) / 2} ${y1}, ${(x1 + x2) / 2} ${y2}, ${x2} ${y2}`;
                const active = selected && (edge.from === selected || edge.to === selected);
                return (
                  <path key={index} d={path} fill="none" strokeWidth={active ? 2 : 1.2}
                    stroke={active ? 'rgb(var(--c-sky-300))' : 'rgb(var(--c-zinc-600))'} strokeDasharray={edge.derived ? '4 4' : undefined}>
                    <title>{`${from.label} — ${t(edge.relation)} — ${to.label}`}</title>
                  </path>
                );
              })}
              {placed.nodes.map((n) => {
                const { stroke, fill } = tone(n);
                const label = n.label.length > 26 ? `${n.label.slice(0, 25)}…` : n.label;
                const heading = `${t(n.kind)}${n.team ? ` · ${n.team}` : ''}`;
                const badge = n.findings > 99 ? '99+' : String(n.findings);
                return (
                  <g key={n.id} transform={`translate(${n.x}, ${n.y})`} role="button" tabIndex={0} className="cursor-pointer focus:outline-none"
                    aria-pressed={selected === n.id} onClick={() => choose(n.id)} onKeyDown={(e) => onKey(e, n.id)}>
                    {/* The name comes from the visible text (WCAG 2.5.3 Label in Name); the full value and count are the description. */}
                    <desc>{`${n.label}. ${t('{count} open findings', { count: n.findings })}`}</desc>
                    <rect width={NODE_W} height={NODE_H} rx={6} fill={fill} stroke={selected === n.id ? 'rgb(var(--c-sky-300))' : stroke}
                      strokeWidth={selected === n.id ? 2 : 1} />
                    <text x={10} y={14} fontSize={10} fill="rgb(var(--c-zinc-400))">{heading}</text>
                    <text x={10} y={27} fontSize={12} className="ex-mono" fill="rgb(var(--c-zinc-100))">{label}</text>
                    {n.findings > 0 && (
                      <g transform={`translate(${NODE_W - 24}, 9)`}>
                        <rect width={18} height={16} rx={8} fill={stroke} />
                        <text x={9} y={12} fontSize={10} textAnchor="middle" fill="#fff">{badge}</text>
                      </g>
                    )}
                  </g>
                );
              })}
            </svg>
          </div>
          <p className="mt-2 text-xs text-zinc-500">{t('Solid lines: recorded relationships. Dashed lines: derived from the address or host name. Red: high-risk open findings; amber: other open findings.')}</p>
          {node && (
            <div className="mt-4 rounded border border-ink-700 p-3" data-testid="asset-graph-detail">
              <div className="flex flex-wrap items-center gap-2">
                <span className="ex-mono text-sm text-white">{node.label}</span>
                <StatusBadge label={t(node.kind)} tone="neutral" />
                {node.verified !== null && <StatusBadge label={node.verified ? t('Verified') : t('Awaiting DNS verification')} tone={node.verified ? 'success' : 'warning'} />}
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <KeyValue label={t('Owner team')}>{node.team ?? t('Not assigned')}</KeyValue>
                <KeyValue label={t('Priority')}>{node.priority ? t(node.priority) : '—'}</KeyValue>
                <KeyValue label={t('Open findings')}>{node.findings}</KeyValue>
                <KeyValue label={t('High risk')}>{node.high}</KeyValue>
              </dl>
              {canManage && node.asset_id !== null && <OwnerForm key={node.id} node={node} onSaved={() => { bump(); graph.reload(); }} />}
            </div>
          )}
          {graph.data.teams.length > 0 && (
            <p className="mt-3 text-xs text-zinc-400">{t('Owner teams')}: {graph.data.teams.join(', ')}</p>
          )}
        </>
      )}
    </ChartCard>
  );
}
