import { download, request, requestText, type Query } from './client';
import type {
  ClusterList, ExecutiveSummary, SourceHealth, SoftwareInventory, MispState, DiscordState, IntelSources,
  AlertList, Analysis, AssetGraph, AssetItem, AssetList, CaseDetail, CaseList, ExposureTimeline, FindingDetail, FindingPage, FindingRow,
  JiraCaseState, JiraStatus, Overview, PriorityChange, RelatedGroup, ReportPreview, SearchResponse, SessionInfo,
  SettingsInfo, SourceList, TelegramStatus, WorkspaceInfo, IntegrationRow, Onboarding, BulkResult, WorkspaceProfile,
  MemberItem, CatalogList, CatalogSuggestion, PlatformSettings, LeakDumpResult, WebhookStatus,
  WeeklyReportState, MfaChallenge, MfaSetup, MfaStatus, InvitationItem, InvitationInfo, PlatformOverview,
  AttackSurfaceDomain, AuditList, PlatformAdminItem, PlatformDashboard, PlatformWorkspace, TakedownRequest,
  DarkwebAdmin, DarkwebOverview,
} from './types';

export interface ReportFilters {
  risk: string[];
  source: string[];
  attribution: string[];
  date_from: string | null;
  date_to: string | null;
  include_demo: boolean;
}

export interface RegisterBody {
  company: string;
  email: string;
  password: string;
  domain?: string | null;
  industry?: string | null;
  country?: string | null;
  size?: string | null;
  accept_terms: boolean;
  turnstile_token?: string | null;
}

export interface BulkBody {
  text?: string;
  items?: { kind: string; value: string; priority?: string }[];
  default_priority?: string;
}

export function filterQuery(filters: ReportFilters): Query {
  return {
    risk: filters.risk.length === 3 ? undefined : filters.risk,
    source: filters.source.length ? filters.source : undefined,
    attribution: filters.attribution.length === 4 ? undefined : filters.attribution,
    date_from: filters.date_from,
    date_to: filters.date_to,
    include_demo: filters.include_demo,
  };
}

export const api = {
  // auth
  session: () => request<SessionInfo>('/auth/session'),
  login: (email: string, password: string) =>
    request<SessionInfo | MfaChallenge>('/auth/login', { method: 'POST', body: { email, password } }),
  loginMfa: (challenge: string, code: string) =>
    request<SessionInfo>('/auth/login/mfa', { method: 'POST', body: { challenge, code } }),
  mfa: () => request<MfaStatus>('/auth/mfa'),
  authOptions: () => request<{ email: boolean; google?: boolean; turnstile_site_key?: string | null }>('/auth/options'),
  googleSignup: (token: string) => request<{ email: string }>(`/auth/google/signup?token=${encodeURIComponent(token)}`),
  completeGoogleSignup: (body: { token: string; company: string; domain?: string | null; industry?: string | null;
    country?: string | null; size?: string | null; accept_terms: boolean }) =>
    request<SessionInfo>('/auth/google/signup', { method: 'POST', body }),
  verifyEmail: (token: string) => request<{ verified: boolean }>('/auth/email/verify', { method: 'POST', body: { token } }),
  emailChange: () => request<{ pending: { new_email: string; expires: string } | null }>('/auth/email/change'),
  requestEmailChange: (password: string, new_email: string) =>
    request<{ pending: { new_email: string; expires: string } | null }>('/auth/email/change', { method: 'POST', body: { password, new_email } }),
  confirmEmailChange: (token: string) => request<{ email: string }>('/auth/email/change/confirm', { method: 'POST', body: { token } }),
  resendVerification: () => request<{ sent: boolean }>('/auth/email/resend', { method: 'POST' }),
  forgotPassword: (email: string, turnstileToken?: string | null) =>
    request<{ sent: boolean }>('/auth/password/forgot', { method: 'POST', body: { email, turnstile_token: turnstileToken || undefined } }),
  resetPassword: (token: string, next: string) =>
    request<{ ok: boolean }>('/auth/password/reset', { method: 'POST', body: { token, new: next } }),
  mfaSetup: () => request<MfaSetup>('/auth/mfa/setup', { method: 'POST' }),
  mfaEnable: (code: string) => request<MfaStatus>('/auth/mfa/enable', { method: 'POST', body: { code } }),
  mfaRecoveryCodes: (code: string) => request<MfaStatus>('/auth/mfa/recovery-codes', { method: 'POST', body: { code } }),
  mfaDisable: (password: string, code: string) =>
    request<MfaStatus>('/auth/mfa/disable', { method: 'POST', body: { password, code } }),
  register: (body: RegisterBody) => request<SessionInfo>('/auth/register', { method: 'POST', body }),
  changePassword: (current: string, next: string) =>
    request<SessionInfo>('/auth/password', { method: 'POST', body: { current, new: next } }),
  passwordRange: (prefix: string) => requestText(`/exposure/password-range/${prefix}`),
  onboarding: () => request<Onboarding>('/onboarding'),
  bulkPreview: (body: BulkBody) => request<BulkResult>('/assets/bulk/preview', { method: 'POST', body }),
  bulkApply: (body: BulkBody) => request<BulkResult>('/assets/bulk/apply', { method: 'POST', body }),
  profile: () => request<WorkspaceProfile>('/settings/profile'),
  saveProfile: (body: { company: string; industry: string | null; country: string | null; size: string | null; website: string | null }) =>
    request<{ ok: boolean }>('/settings/profile', { method: 'PUT', body }),
  members: () => request<{ items: MemberItem[]; can_manage: boolean; require_mfa?: boolean }>('/settings/members'),
  invitations: () => request<{ items: InvitationItem[] }>('/settings/invitations'),
  invite: (email: string, role: 'Analyst' | 'Owner') =>
    request<{ items: InvitationItem[] }>('/settings/invitations', { method: 'POST', body: { email, role } }),
  resendInvitation: (id: number) => request<{ items: InvitationItem[] }>(`/settings/invitations/${id}/resend`, { method: 'POST' }),
  revokeInvitation: (id: number) => request<{ items: InvitationItem[] }>(`/settings/invitations/${id}`, { method: 'DELETE' }),
  setMfaPolicy: (require_mfa: boolean) =>
    request<{ require_mfa: boolean }>('/settings/security-policy', { method: 'PUT', body: { require_mfa } }),
  invitation: (token: string) => request<InvitationInfo>(`/auth/invitation?token=${encodeURIComponent(token)}`),
  acceptInvitation: (token: string, password: string) =>
    request<SessionInfo>('/auth/invitation/accept', { method: 'POST', body: { token, password, accept_terms: true } }),
  removeMember: (id: number) => request<{ removed: string }>(`/settings/members/${id}`, { method: 'DELETE' }),
  requirePasswordChange: (id: number) =>
    request<{ ok: boolean }>(`/settings/members/${id}/require-password-change`, { method: 'POST' }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),

  // workspace and analytics
  workspace: (includeDemo: boolean) => request<WorkspaceInfo>('/workspace', { query: { include_demo: includeDemo } }),
  overview: (filters: ReportFilters) => request<Overview>('/overview', { query: filterQuery(filters) }),
  analysis: (filters: ReportFilters) => request<Analysis>('/analysis', { query: filterQuery(filters) }),

  // findings
  findings: (filters: ReportFilters, extra: Query) =>
    request<FindingPage>('/findings', { query: { ...filterQuery(filters), ...extra } }),
  finding: (id: number) => request<FindingDetail>(`/findings/${id}`),
  findingTimeline: (id: number) => request<ExposureTimeline>(`/findings/${id}/timeline`),
  clusterTimeline: (id: number) => request<ExposureTimeline>(`/clusters/${id}/timeline`),
  relatedFindings: (includeDemo: boolean) => request<RelatedGroup[]>('/findings/related', { query: { include_demo: includeDemo } }),
  review: (id: number, decision: string, note: string, expected_revision: number) =>
    request<{ ok: boolean }>(`/findings/${id}/review`, { method: 'POST', body: { decision, note, expected_revision } }),
  suppression: (id: number, enabled: boolean) =>
    request<{ ok: boolean }>(`/findings/${id}/suppression`, { method: 'POST', body: { enabled } }),
  advisory: (id: number) =>
    request<{ summary: string; alternative: string; missing: string }>(`/findings/${id}/advisory`, { method: 'POST' }),

  // assets
  assets: () => request<AssetList>('/assets'),
  assetGraph: () => request<AssetGraph>('/assets/graph'),
  software: () => request<SoftwareInventory>('/intel/software'),
  addSoftware: (body: { vendor: string; product: string; version: string; asset_id: number | null }) =>
    request<{ id: number }>('/intel/software', { method: 'POST', body }),
  deleteSoftware: (id: number) => request<{ ok: boolean }>(`/intel/software/${id}`, { method: 'DELETE' }),
  misp: () => request<MispState>('/intel/misp'),
  saveMisp: (url: string, api_key: string) => request<MispState>('/intel/misp', { method: 'PUT', body: { url, api_key } }),
  removeMisp: () => request<MispState>('/intel/misp', { method: 'DELETE' }),
  discord: () => request<DiscordState>('/intel/discord'),
  saveDiscord: (token: string, channels: string) => request<DiscordState>('/intel/discord', { method: 'PUT', body: { token, channels } }),
  removeDiscord: () => request<DiscordState>('/intel/discord', { method: 'DELETE' }),
  intelSources: () => request<IntelSources>('/platform/intel-sources'),
  saveIntelSources: (body: Partial<{ openphish_approved: boolean; common_crawl_off: boolean; bluesky_handle: string;
    bluesky_app_password: string; gitlab_token: string; mastodon_instance: string; mastodon_token: string;
    matrix_homeserver: string; matrix_token: string; matrix_rooms: string[] }>) =>
    request<IntelSources>('/platform/intel-sources', { method: 'PUT', body }),
  setAssetOwner: (id: number, team: string, contact: string | null) =>
    request<{ team: string | null }>(`/assets/${id}/owner`, { method: 'PUT', body: { team, contact } }),
  asset: (id: number) => request<{ asset: AssetItem; findings: FindingRow[] }>(`/assets/${id}`),
  createAsset: (kind: string, value: string, priority: string, givenTo?: string) =>
    request<{ id: number }>('/assets', { method: 'POST', body: { kind, value, priority, given_to: givenTo || undefined } }),
  setPriority: (id: number, priority: string) => request<{ ok: boolean }>(`/assets/${id}`, { method: 'PATCH', body: { priority } }),
  deleteAsset: (id: number) => request<{ deleted: string }>(`/assets/${id}`, { method: 'DELETE' }),
  sourceHealth: () => request<SourceHealth>('/platform/source-health'),
  clusters: () => request<ClusterList>('/clusters'),
  decideCluster: (id: number, decision: string, note: string) =>
    request<{ status: string; findings_confirmed: number }>(`/clusters/${id}/decision`, { method: 'POST', body: { decision, note } }),
  registerDocument: (name: string, priority: string, fingerprints: string[]) =>
    request<{ id: number }>('/assets/document-fingerprints', { method: 'POST', body: { name, priority, fingerprints } }),
  verifyDomain: (id: number) => request<{ verified: boolean }>(`/assets/${id}/verify`, { method: 'POST' }),
  previewPriorities: (form: FormData) =>
    request<{ changes: PriorityChange[] }>('/assets/priority-import/preview', { method: 'POST', form }),
  applyPriorities: (form: FormData) => request<{ updated: number }>('/assets/priority-import/apply', { method: 'POST', form }),

  // sources
  sources: () => request<SourceList>('/sources'),
  createSource: (asset_id: number, source: string, location: string) =>
    request<{ ok: boolean }>('/sources', { method: 'POST', body: { asset_id, source, location } }),
  toggleSource: (id: number, enabled: boolean) =>
    request<{ enabled: boolean }>(`/sources/${id}`, { method: 'PATCH', body: { enabled } }),
  checkSource: (id: number) => request<{ new_findings: number }>(`/sources/${id}/check`, { method: 'POST' }),
  // platform catalog (platform administrators)
  catalog: () => request<CatalogList>('/platform/catalog'),
  addCatalog: (source: string, location: string, label: string) =>
    request<{ id: number }>('/platform/catalog', { method: 'POST', body: { source, location, label } }),
  toggleCatalog: (id: number, enabled: boolean) =>
    request<{ enabled: boolean }>(`/platform/catalog/${id}`, { method: 'PATCH', body: { enabled } }),
  removeCatalog: (id: number) => request<{ ok: boolean }>(`/platform/catalog/${id}`, { method: 'DELETE' }),
  checkCatalog: (id: number) => request<{ new_findings: number }>(`/platform/catalog/${id}/check`, { method: 'POST' }),
  platformSettings: () => request<PlatformSettings>('/platform/settings'),
  savePlatformSettings: (body: Partial<{ github_token: string; brave_api_key: string; brave_storage_rights: boolean;
    telegram_keywords: string[]; telegram_auto_add: boolean; resend_api_key: string; email_from: string;
    public_url: string; google_client_id: string; google_client_secret: string; worker_ping_url: string; backup_s3_endpoint: string; backup_s3_region: string; backup_s3_bucket: string;
    backup_s3_access_key: string; backup_s3_secret_key: string; turnstile_site_key: string; turnstile_secret_key: string }>) =>
    request<PlatformSettings>('/platform/settings', { method: 'PUT', body }),
  testProvider: (provider: 'github' | 'brave' | 'email') => request<{ ok: boolean }>(`/platform/settings/test/${provider}`, { method: 'POST' }),
  suggestions: () => request<{ items: CatalogSuggestion[] }>('/platform/suggestions'),
  decideSuggestion: (id: number, accept: boolean) =>
    request<{ ok: boolean }>(`/platform/suggestions/${id}`, { method: 'POST', body: { accept } }),
  platformOverview: () => request<PlatformOverview>('/platform/overview'),
  platformDashboard: () => request<PlatformDashboard>('/platform/dashboard'),
  platformWorkspaces: () => request<{ items: PlatformWorkspace[] }>('/platform/workspaces'),
  deletePlatformWorkspace: (id: number, confirm: string) =>
    request<{ deleted: { name: string; accounts: number; assets: number; findings: number } }>(`/platform/workspaces/${id}`, { method: 'DELETE', body: { confirm } }),
  platformAdmins: () => request<{ items: PlatformAdminItem[] }>('/platform/admins'),
  audit: () => request<AuditList>('/audit'),
  attackSurface: () => request<{ domains: AttackSurfaceDomain[] }>('/attack-surface'),
  lookalikeTakedown: (id: number) => request<TakedownRequest>(`/attack-surface/lookalikes/${id}/takedown`, { method: 'POST' }),
  findingTakedown: (id: number) => request<TakedownRequest>(`/findings/${id}/takedown`, { method: 'POST' }),
  platformAudit: () => request<AuditList>('/audit/platform'),
  downloadBackup: () => download('/platform/backup', undefined, 'exilens-backup.json.gz.enc'),
  offsiteBackup: () => request<{ ok: boolean; bytes: number }>('/platform/backup/offsite', { method: 'POST' }),
  darkweb: () => request<DarkwebOverview>('/darkweb'),
  platformDarkweb: () => request<DarkwebAdmin>('/platform/darkweb'),
  savePlatformDarkweb: (body: { allowlist?: string; ransomware_live_approved?: boolean; ransomware_live_api_key?: string }) =>
    request<DarkwebAdmin>('/platform/darkweb', { method: 'PUT', body }),
  runDarkweb: (source: 'ransomware_live' | 'onion_page') =>
    request<{ queued: boolean; new_findings: number | null }>(`/platform/darkweb/run/${source}`, { method: 'POST' }),
  addPlatformAdmin: (email: string) => request<{ items: PlatformAdminItem[] }>('/platform/admins', { method: 'POST', body: { email } }),
  removePlatformAdmin: (id: number) => request<{ items: PlatformAdminItem[] }>(`/platform/admins/${id}`, { method: 'DELETE' }),
  runDiscovery: () => request<{ found: number; already_known?: number }>('/platform/discovery/run', { method: 'POST' }),
  bulkCatalog: (text: string) => request<{ added: number; items: { line: string; source: string; status: 'added' | 'exists' | 'invalid'; message: string | null }[] }>(
    '/platform/catalog/bulk', { method: 'POST', body: { text } }),
  checkPaste: (asset_id: number, url: string) =>
    request<{ new_findings: number }>('/sources/paste-check', { method: 'POST', body: { asset_id, url } }),
  checkLeakDump: (upload_id: string, label: string, visibility: 'public' | 'unknown', lines: string[]) =>
    request<LeakDumpResult>('/sources/leak-dump', { method: 'POST', body: { upload_id, label, visibility, lines } }),

  // investigations
  cases: () => request<CaseList>('/investigations'),
  caseDetail: (id: number) => request<CaseDetail>(`/investigations/${id}`),
  createCase: (body: { title: string; note: string; status: string; assignee_id: number; finding_ids: number[] }) =>
    request<{ id: number }>('/investigations', { method: 'POST', body }),
  updateCase: (id: number, body: {
    title: string; note: string; status: string; assignee_id: number; add_finding_ids: number[]; revision: number;
  }) => request<{ id: number }>(`/investigations/${id}`, { method: 'PUT', body }),
  createCaseJira: (id: number) => request<{ key: string; jira: JiraCaseState }>(`/investigations/${id}/jira`, { method: 'POST' }),
  verifyCaseJira: (id: number, key: string) =>
    request<{ jira: JiraCaseState }>(`/investigations/${id}/jira/verify`, { method: 'POST', body: { key } }),

  // alerts and integrations
  alerts: (query: Query) => request<AlertList>('/alerts', { query }),
  integrations: () => request<{ items: IntegrationRow[] }>('/integrations'),
  telegram: () => request<TelegramStatus>('/integrations/telegram'),
  saveTelegramBot: (token: string, group: string) =>
    request<{ ok: boolean }>('/integrations/telegram/bot', { method: 'PUT', body: { token, group } }),
  telegramPairing: () => request<{ link: string; expires_in: number }>('/integrations/telegram/pairing', { method: 'POST' }),
  telegramTest: () => request<{ status: string }>('/integrations/telegram/test', { method: 'POST' }),
  disconnectTelegram: () => request<{ ok: boolean }>('/integrations/telegram', { method: 'DELETE' }),
  webhook: () => request<WebhookStatus>('/integrations/webhook'),
  saveWebhook: (url: string) => request<WebhookStatus>('/integrations/webhook', { method: 'PUT', body: { url } }),
  toggleWebhook: (enabled: boolean) => request<WebhookStatus>('/integrations/webhook', { method: 'PATCH', body: { enabled } }),
  removeWebhook: () => request<WebhookStatus>('/integrations/webhook', { method: 'DELETE' }),
  testWebhook: () => request<WebhookStatus>('/integrations/webhook/test', { method: 'POST' }),
  weeklyReport: () => request<WeeklyReportState>('/reports/weekly'),
  saveWeeklyReport: (enabled: boolean, webhook: boolean, telegram: boolean) =>
    request<WeeklyReportState>('/reports/weekly', { method: 'PUT', body: { enabled, webhook, telegram } }),
  sendWeeklyReport: () => request<WeeklyReportState>('/reports/weekly/send', { method: 'POST' }),
  jira: () => request<JiraStatus>('/integrations/jira'),
  saveJira: (body: { site: string; project: string; email: string; token: string; scoped: boolean }) =>
    request<{ ok: boolean }>('/integrations/jira', { method: 'PUT', body }),
  disconnectJira: () => request<{ ok: boolean }>('/integrations/jira', { method: 'DELETE' }),
  jiraTest: () => request<{ key: string }>('/integrations/jira/test', { method: 'POST' }),
  verifyJiraTest: (key: string) => request<{ ok: boolean }>('/integrations/jira/test/verify', { method: 'POST', body: { key } }),

  // reports
  reportPreview: (filters: ReportFilters) => request<ReportPreview>('/reports/preview', { query: filterQuery(filters) }),
  exportCsv: (filters: ReportFilters) => download('/reports/export.csv', filterQuery(filters), 'exilens-findings.csv'),
  exportPdf: (filters: ReportFilters) => download('/reports/export.pdf', filterQuery(filters), 'exilens-report.pdf'),
  exportStix: (filters: ReportFilters) => download('/reports/stix.json', filterQuery(filters), 'exilens-stix.json'),
  exportMisp: (filters: ReportFilters) => download('/reports/misp.json', filterQuery(filters), 'exilens-misp.json'),
  executiveSummary: (days: number, includeDemo: boolean) =>
    request<ExecutiveSummary>('/reports/executive', { query: { days, include_demo: includeDemo } }),
  exportExecutivePdf: (days: number, includeDemo: boolean) =>
    download('/reports/executive.pdf', { days, include_demo: includeDemo }, 'exilens-executive.pdf'),

  // settings
  settings: () => request<SettingsInfo>('/settings'),
  addAnalyst: (email: string, password: string) =>
    request<{ ok: boolean }>('/settings/analysts', { method: 'POST', body: { email, password } }),
  savePolicy: (category: string, priority: string) =>
    request<{ ok: boolean }>('/settings/policies', { method: 'PUT', body: { category, priority } }),
  saveRelation: (body: { parent: number; child: number; relation: string; reference: string; days: number }) =>
    request<{ ok: boolean }>('/settings/relations', { method: 'POST', body }),
  saveBudget: (limit: number) => request<{ ok: boolean }>('/settings/ai-budget', { method: 'PUT', body: { limit } }),
  loadDemo: () => request<{ new_findings: number }>('/settings/demo', { method: 'POST' }),

  // search
  search: (q: string, includeDemo: boolean, signal?: AbortSignal) =>
    request<SearchResponse>('/search', { query: { q, include_demo: includeDemo }, signal }),
};
