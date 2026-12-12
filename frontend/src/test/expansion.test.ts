import { describe, expect, it } from 'vitest';
import type { AssetGraph } from '../api/types';
import { layout } from '../components/AssetGraph';
import { lagText } from '../components/ExposureTimeline';
import { epssText } from '../components/SoftwareInventory';

const t = (key: string, vars?: Record<string, string | number>) =>
  key.replace(/\{(\w+)\}/g, (_, name: string) => String(vars?.[name] ?? ''));

const node = (id: string, kind: string, label: string) => ({
  id, asset_id: Number(id.slice(1)), kind, label, priority: 'High', verified: kind === 'Domain' ? true : null,
  team: null, findings: 0, high: 0,
});

describe('asset graph layout', () => {
  it('puts each kind in its column and orders children like their domain', () => {
    const graph: AssetGraph = {
      nodes: [node('a1', 'Domain', 'b.example'), node('a2', 'Domain', 'a.example'), node('a3', 'Email', 'x@a.example'),
        node('a4', 'Email', 'y@b.example'), node('a5', 'Brand', 'Northwind')],
      edges: [{ from: 'a3', to: 'a2', relation: 'belongs to', derived: true, reference: null, expires: null },
        { from: 'a4', to: 'a1', relation: 'belongs to', derived: true, reference: null, expires: null }],
      teams: [], unowned_with_findings: 0,
    };
    const placed = layout(graph);
    const at = Object.fromEntries(placed.nodes.map((n) => [n.id, n]));
    expect(at.a5.x).toBeLessThan(at.a1.x);                 // organisation-wide identifiers first
    expect(at.a1.x).toBeLessThan(at.a3.x);                 // domains before what lives under them
    expect(at.a4.y).toBeLessThan(at.a3.y);                 // children follow their domain's order (b before a)
    expect(placed.width).toBeGreaterThan(0);
    expect(placed.height).toBeGreaterThan(0);
  });

  it('skips empty columns', () => {
    const placed = layout({ nodes: [node('a1', 'Email', 'x@a.example')], edges: [], teams: [], unowned_with_findings: 0 });
    expect(placed.nodes[0].x).toBe(16);
  });
});

describe('timeline and EPSS wording', () => {
  it('describes the detection lag in hours or days', () => {
    expect(lagText(null, t)).toBeNull();
    expect(lagText(0.4, t)).toBe('Detected within an hour of publication.');
    expect(lagText(5.2, t)).toBe('Detected 5 hours after publication.');
    expect(lagText(72, t)).toBe('Detected 3 days after publication.');
  });

  it('formats EPSS as a percentage with one decimal', () => {
    expect(epssText(0.91234, String)).toBe('91.2 %');
    expect(epssText(null, String)).toBeNull();
  });
});
