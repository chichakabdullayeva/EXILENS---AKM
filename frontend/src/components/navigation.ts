import {
  BarChart3, Bell, Boxes, FileText, GitMerge, Home, LifeBuoy, Radar, Search, Settings, Share2, ShieldCheck, Skull,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  id: string;
  path: string;
  label: string;
  icon: LucideIcon;
  keywords?: string[];
}

/** The workspace pages, in the order of the sidebar. */
export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', path: '/overview', label: 'Overview', icon: Home, keywords: ['dashboard', 'home'] },
  { id: 'findings', path: '/findings', label: 'Findings', icon: Search, keywords: ['indicators', 'triage'] },
  { id: 'assets', path: '/assets', label: 'Assets', icon: Boxes, keywords: ['domains', 'dns'] },
  { id: 'surface', path: '/attack-surface', label: 'Attack surface', icon: Radar,
    keywords: ['dmarc', 'spf', 'subdomains', 'typosquat', 'look-alike', 'phishing'] },
  { id: 'darkweb', path: '/dark-web', label: 'Dark web', icon: Skull,
    keywords: ['ransomware', 'onion', 'tor', 'leak sites'] },
  { id: 'sources', path: '/sources', label: 'Sources', icon: Share2, keywords: ['monitoring', 'collection'] },
  { id: 'clusters', path: '/clusters', label: 'Exposure clusters', icon: GitMerge,
    keywords: ['correlation', 'related', 'incidents', 'cross-source'] },
  { id: 'investigations', path: '/investigations', label: 'Investigations', icon: LifeBuoy, keywords: ['incidents', 'cases', 'jira'] },
  { id: 'alerts', path: '/alerts', label: 'Alerts', icon: Bell, keywords: ['telegram', 'notifications', 'delivery'] },
  { id: 'analysis', path: '/analysis', label: 'Analysis', icon: BarChart3, keywords: ['trends', 'charts'] },
  { id: 'reports', path: '/reports', label: 'Reports', icon: FileText, keywords: ['export', 'csv', 'pdf'] },
  { id: 'settings', path: '/settings', label: 'Settings', icon: Settings, keywords: ['team', 'integrations', 'policies'] },
];

/** Sidebar sections: watch, act, report. Settings sits apart at the bottom. */
export const NAV_GROUPS: { label: string; ids: string[] }[] = [
  { label: 'Monitor', ids: ['overview', 'findings', 'assets', 'surface', 'darkweb', 'sources'] },
  { label: 'Respond', ids: ['clusters', 'investigations', 'alerts'] },
  { label: 'Report', ids: ['analysis', 'reports'] },
];

/** Platform administration, shown only to platform administrators (above Settings). */
export const ADMIN_ITEM: NavItem = { id: 'admin', path: '/admin', label: 'Admin console', icon: ShieldCheck };

export function pathFor(page: string, recordId?: number | null): string {
  const item = NAV_ITEMS.find((entry) => entry.id === page);
  const base = item?.path ?? '/overview';
  return recordId ? `${base}?id=${recordId}` : base;
}
