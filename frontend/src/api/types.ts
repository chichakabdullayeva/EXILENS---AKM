/** Response shapes of the EXILENS API (see backend api/routers). */
export type Risk = 'HIGH' | 'MEDIUM' | 'LOW';
export type Role = 'Owner' | 'Analyst';
export type Tone = 'success' | 'danger' | 'warning' | 'info' | 'neutral';
export type Attribution = 'Pending' | 'Confirmed' | 'Rejected' | 'Needs evidence';
export type Priority = 'Low' | 'Medium' | 'High' | 'Critical';

export interface Account {
  id: number;
  email: string;
  role: Role;
  company: string;
}

export interface SessionInfo {
  account: Account;
  csrf: string;
  must_change_password: boolean;
  email_verified?: boolean;
  mfa_setup_required?: boolean;
  platform_admin?: boolean;
  idle_seconds: number;
  max_seconds: number;
}

export interface WorkspaceInfo {
  company: string;
  role: Role;
  email: string;
  members: { email: string; role: Role }[];
  has_demo: boolean;
  show_demo: boolean;
  sources_present: string[];
  counters: { findings: number; pending_alerts: number };
}

export interface FindingRow {
  id: number;
  detected_at: string;
  source: string;
  source_name: string;
  type: string;
  indicator: string;
  risk: Risk;
  score: number;
  reason: string;
  url: string | null;
  category: string;
  business_priority: Priority;
  bps: number;
  tcs: number;
  tcs_reason: string;
  exposure: string;
  visibility: string;
  validity: string;
  environment: string;
  escalate: boolean;
  asset: string;
  asset_id: number;
  attribution: Attribution;
  review_revision: number;
  origin: 'Synthetic demo' | 'Monitoring result';
}

export interface FindingPage {
  total: number;
  page: number;
  page_size: number;
  items: FindingRow[];
  sources_present: string[];
  has_demo: boolean;
  show_demo: boolean;
}

export interface FindingDetail {
  finding: FindingRow;
  reviews: { revision: number; decision: Attribution; note: string; reviewer: string; created_at: string }[];
  evidence: {
    id: number;
    observation_id: number | null;
    origin: string;
    visibility: string;
    validity: string;
    environment: string;
    created_at: string | null;
  }[];
  investigations: { id: number; title: string; status: string }[];
  suppressed: boolean;
  advisory_available: boolean;
  decisions: Attribution[];
  /** Ordered response steps (English keys, translated in the UI). */
  playbook: string[];
  /** The full playbook: who acts, how fast, which evidence to keep and when the response is complete. */
  playbook_guide: PlaybookGuide;
  /** For a canary address: the one party it was given to. */
  canary_given_to: string | null;
}

export interface PlaybookGuide {
  kind: string;
  steps: string[];
  urgency: string;
  owner: string;
  evidence: string[];
  done_when: string;
}

export type TimelineKind = 'published' | 'detected' | 'seen_again' | 'also_seen' | 'correlated' | 'review'
  | 'cluster_decision' | 'investigation';

export interface TimelineEvent {
  kind: TimelineKind;
  at: string | null;
  /** English template with {named} values, translated in the UI. */
  text: string;
  values: Record<string, string>;
  finding_id?: number;
  cluster_id?: number;
  case_id?: number;
  url?: string | null;
  actor?: string | null;
  note?: string;
  indicator?: string;
}

export interface ExposureTimeline {
  finding_id?: number;
  cluster_id?: number;
  display_id?: string;
  status?: string;
  summary: { first_event: string | null; last_event: string | null; events: number; sources: string[];
    detection_lag_hours: number | null };
  events: TimelineEvent[];
}

export interface RelatedGroup {
  indicator: string;
  type: string;
  sources: string[];
  finding_ids: number[];
}

export interface TimelinePoint {
  date: string;
  HIGH: number;
  MEDIUM: number;
  LOW: number;
}

export interface Metrics {
  total: number;
  high: number;
  high_critical_priority: number;
  confirmed: number;
  awaiting_review: number;
  new_recent: number;
  sources: number;
}

export interface NamedCount {
  name: string;
  count: number;
}

export interface IntegrationRow {
  name: string;
  icon: string;
  state: string;
  tone: Tone;
  meta: string | null;
  test?: string | null;
}

export interface SourceHealth {
  id: number;
  source: string;
  location: string;
  domain: string | null;
  enabled: boolean;
  state: string;
  tone: Tone;
  started: string | null;
  finished: string | null;
  findings: number | null;
  error: string | null;
}

export interface Overview {
  company: string;
  role: Role;
  has_demo: boolean;
  show_demo: boolean;
  demo_rows: number;
  filters_narrowed: boolean;
  metrics: Metrics;
  timeline: { granularity: 'day' | 'week'; points: TimelinePoint[] };
  severity: { risk: Risk; count: number; share: number }[];
  recent: FindingRow[];
  sources_summary: (NamedCount & { state: 'Active' | 'Paused' | null })[];
  source_counts: { total: number; active: number; paused: number };
  /** Automatic monitoring (platform catalog, Certificate Transparency) covers a verified domain. */
  automatic_monitoring: boolean;
  categories: NamedCount[];
  domain_coverage: {
    total: number;
    verified: number;
    domains: { id: number; value: string; verified: boolean; priority: Priority }[];
  };
  source_health: SourceHealth[];
  latest_check: { source: string; status: string; started: string | null; finished: string | null } | null;
  open_investigations: number;
  investigations_total: number;
  integrations: IntegrationRow[];
  telegram_deliveries: { sent: number; pending: number };
  awaiting_review: FindingRow[];
}

export interface Analysis {
  total: number;
  metrics: Metrics;
  timeline: { granularity: 'day' | 'week'; points: TimelinePoint[] };
  severity: { risk: Risk; count: number; share: number }[];
  sources: NamedCount[];
  categories: NamedCount[];
  exposure: NamedCount[];
  attribution: NamedCount[];
  assets: NamedCount[];
  domain_coverage: { total: number; verified: number };
  response: ResponseMetrics;
}

export interface ResponseMetrics {
  detection: { median_minutes: number | null; samples: number };
  triage: { median_hours: number | null; samples: number; pending: number };
  resolution: { median_hours: number | null; resolved: number; open: number };
}

export interface AssetItem {
  id: number;
  kind: string;
  value: string;
  priority: Priority;
  verified: boolean | null;
  verified_at: string | null;
  findings: number;
  dns_record?: { name: string; type: string; value: string };
  /** Canary email: the one party the address was given to. */
  given_to?: string | null;
}

export interface AssetList {
  items: AssetItem[];
  kinds: string[];
  priorities: Priority[];
  can_manage: boolean;
}

export interface PriorityChange {
  id: number;
  kind: string;
  value: string;
  current: Priority;
  new: Priority;
}

export interface SourceRun {
  id: number;
  source: string;
  location: string;
  asset_id: number;
  domain: string | null;
  started: string | null;
  finished: string | null;
  status: string;
  findings: number;
  error: string | null;
}

export interface AutomaticCoverage {
  enabled: boolean;
  verified_domains: number;
  sources: { source: string; label: string; last_checked: string | null; status: string | null }[];
  certificate: { last_checked: string | null; status: string; findings: number } | null;
  checks: { source: string; configured: boolean; last_checked: string | null; status: string | null; findings: number | null;
    /** Why a check is not available (for example a provider restriction), shown under it. */
    note?: string | null }[];
}

export interface KeyState {
  configured: boolean;
  origin: 'saved' | 'environment' | null;
}

export interface PlatformSettings {
  encryption_ready: boolean;
  telegram_ready: boolean;
  providers: Record<'github_search' | 'brave_search' | 'breach_check' | 'telegram_discovery', boolean>;
  github_token: KeyState;
  brave_api_key: KeyState;
  brave_storage_rights: boolean;
  telegram_keywords: string[];
  telegram_auto_add: boolean;
  resend_api_key: KeyState;
  email_from: string;
  public_url: string;
  email_ready: boolean;
  effective_public_url: string;
  google_client_id: string;
  google_client_secret: KeyState;
  google_ready: boolean;
  google_redirect_uri: string;
  worker_ping_url: KeyState;
  backup_s3_endpoint: string;
  backup_s3_region: string;
  backup_s3_bucket: string;
  backup_s3_access_key: KeyState;
  backup_s3_secret_key: KeyState;
  backup_ready: boolean;
  backup_last_upload: string | null;
  turnstile_site_key: string;
  turnstile_secret_key: KeyState;
}

export interface AuditEntry {
  id: number;
  at: string;
  actor: string | null;
  action: string;
  target: string;
}

export interface AuditList {
  items: AuditEntry[];
  retention_days: number;
}

export interface OperationsStatus {
  watch: boolean;
  email_recipients: number;
  telegram_chats: number;
  heartbeat_url: boolean;
  worker_stopped: boolean;
  failing_checks: number;
  failing_jobs: { key: string; failures: number; error: string | null; failed_at: string | null }[];
  worker_last_seen: string | null;
}

export interface CatalogSuggestion {
  id: number;
  location: string;
  title: string;
  keyword: string;
  members: number | null;
  status: 'Pending' | 'Added' | 'Dismissed';
  found_at: string | null;
}

export interface CatalogItem {
  id: number;
  source: string;
  location: string;
  label: string;
  enabled: boolean;
  last_checked: string | null;
  last_status: string | null;
  last_error: string | null;
  last_findings: number | null;
}

export interface CatalogList {
  enabled: boolean;
  types: string[];
  verified_domains: number;
  items: CatalogItem[];
}

export interface SourceList {
  can_manage: boolean;
  types: string[];
  verified_domains: { id: number; value: string }[];
  automatic: AutomaticCoverage;
  items: SourceHealth[];
  runs: SourceRun[];
  observations: {
    id: number;
    source: string;
    url: string;
    asset_id: number;
    received: string | null;
    published: string | null;
    digest: string;
  }[];
}

export interface CaseItem {
  id: number;
  title: string;
  status: string;
  revision: number;
  assignee_id: number;
  assignee: string | null;
  severity: Risk | null;
  findings: number;
}

export interface CaseList {
  items: CaseItem[];
  members: { id: number; email: string }[];
  states: string[];
  findings: { id: number; indicator: string; source_name: string; risk: Risk }[];
}

export interface JiraCaseState {
  state: string;
  configured: boolean;
  key: string | null;
  label: string | null;
  url: string | null;
}

export interface CaseDetail {
  case: CaseItem;
  evidence: { id: number; indicator: string; source_name: string; source: string; risk: Risk }[];
  events: {
    id: number;
    created_at: string | null;
    author: string | null;
    assignee: string | null;
    status: string;
    note: string;
  }[];
  jira: JiraCaseState;
}

export interface AlertList {
  counts: Record<string, number>;
  retrying: number;
  items: {
    finding_id: number;
    channel: string;
    status: string;
    attempts: number;
    indicator: string;
    risk: Risk;
    source: string;
    detected_at: string | null;
  }[];
  channels: string[];
  states: string[];
  telegram: { state: string; tone: Tone; meta: string | null; test: string | null };
  limit: number;
}

export interface TelegramStatus {
  state: string;
  tone: Tone;
  meta: string | null;
  test: string | null;
  bot: { username: string; title: string | null; chat: string; ready: boolean } | null;
  paired: boolean;
  test_status: string | null;
  test_active: boolean;
  pairing_available: boolean;
}

export interface JiraStatus {
  state: string;
  tone: Tone;
  meta: string | null;
  site: string | null;
  project: string | null;
  managed: boolean;
  ready: boolean | null;
  test_label: string | null;
  test_key: string | null;
  test_url: string | null;
}

export interface ReportPreview {
  company: string;
  total: number;
  risks: Record<Risk, number>;
  sources: string[];
  confirmed: number;
  demo_rows: number;
  filters_narrowed: boolean;
  rows: FindingRow[];
  sources_present: string[];
  has_demo: boolean;
}

export interface SettingsInfo {
  company: string;
  role: Role;
  email: string;
  members: { email: string; role: Role }[];
  policies: { category: string; priority: Priority; revision: number }[];
  relations: { from: string; relation: string; to: string; reference: string; expires: string }[];
  ai_daily_limit: number;
  categories: string[];
  priorities: Priority[];
  relation_types: string[];
  assets: { id: number; value: string }[];
  has_demo: boolean;
  can_manage: boolean;
}

export interface SearchItem {
  category: string;
  key: string;
  title: string;
  detail: string;
  severity: Risk | null;
  state: string | null;
  source: string | null;
  page: string;
  record_id: number | null;
}

export interface SearchResponse {
  query: string;
  total: number;
  groups: { category: string; more: boolean; items: SearchItem[] }[];
}

export interface OnboardingStep {
  id: string;
  title: string;
  page: string;
  owner_only: boolean;
  done: boolean;
}

export interface Onboarding {
  steps: OnboardingStep[];
  done: number;
  total: number;
  complete: boolean;
}

export type BulkStatus = 'new' | 'exists' | 'duplicate' | 'invalid' | 'created';

export interface BulkRow {
  line: number;
  kind: string | null;
  priority: Priority | null;
  value: string;
  display: string;
  status: BulkStatus;
  message: string | null;
  id?: number;
}

export interface BulkResult {
  rows: BulkRow[];
  counts: Record<BulkStatus, number>;
}

export interface WorkspaceProfile {
  company: string;
  industry: string | null;
  country: string | null;
  size: string | null;
  website: string | null;
  industries: string[];
  sizes: string[];
  can_manage: boolean;
}

export interface MemberItem {
  id: number;
  email: string;
  role: Role;
  must_change_password: boolean;
  reason: string | null;
  mfa_enabled?: boolean;
  you: boolean;
}

export interface LeakDumpResult {
  received: number;
  matched: number;
  ignored: number;
  new_findings: number;
  domains: { domain: string; lines: number; new_findings: number }[];
  kinds: Record<string, number>;
}

export interface WebhookStatus {
  configured: boolean;
  host?: string;
  enabled?: boolean;
  last_status?: 'Sent' | 'Failed' | null;
  last_error?: string | null;
  last_sent: string | null;
  created_at: string | null;
  signing_secret?: string;
}

export interface WeeklyReportSummary {
  workspace: string;
  period_start: string;
  period_end: string;
  new_findings: number;
  risk: Record<'HIGH' | 'MEDIUM' | 'LOW', number>;
  credentials: number;
  sources: Record<string, number>;
  top: { id: number; type: string; indicator: string; risk: string; score: number; source: string }[];
  verified_domains: number;
  open_investigations: number;
}

export interface WeeklyReportState {
  enabled: boolean;
  webhook: boolean;
  telegram: boolean;
  available: { webhook: boolean; telegram: boolean };
  last_sent: string | null;
  last_status: 'Sent' | 'Partial' | 'Failed' | null;
  last_error: string | null;
  next_due: string | null;
  preview: WeeklyReportSummary;
}

export interface MfaChallenge {
  mfa_required: true;
  challenge: string;
}

export interface MfaStatus {
  enabled: boolean;
  enabled_at: string | null;
  recovery_remaining: number;
  recovery_codes?: string[];
}

export interface MfaSetup {
  secret: string;
  uri: string;
  qr_svg: string;
}

export interface InvitationItem {
  id: number;
  email: string;
  role: Role;
  invited_by: string;
  created: string;
  expires: string;
}

export interface InvitationInfo {
  company: string;
  email: string;
  role: Role;
}

export interface PlatformOverview {
  workspaces: number;
  accounts: number;
  verified_domains: number;
  findings_week: number;
  catalog_sources: number;
  providers: Record<string, boolean>;
}

export interface PlatformAdminItem {
  account_id: number;
  email: string;
  environment: boolean;
  you: boolean;
}

export interface PlatformDashboard {
  totals: { workspaces: number; accounts: number; verified_domains: number; findings: number; findings_week: number;
    high_week: number; catalog_sources: number; admins: number };
  findings_by_day: TimelinePoint[];
  checks_by_day: { date: string; ok: number; failed: number }[];
  worker_last_seen: string | null;
  failing_sources: { label: string; location: string; error: string | null }[];
  setup: Record<string, boolean>;
  recent_signups: { workspace: string; owner: string; joined: string | null }[];
  operations: OperationsStatus;
}

export interface PlatformWorkspace {
  id: number;
  name: string;
  owner: string | null;
  members: number;
  verified_domains: number;
  findings: number;
  findings_week: number;
  joined: string | null;
}

export interface EmailCheck {
  status: 'pass' | 'warn' | 'fail' | 'info';
  hint: string | null;
  record?: string | null;
  policy?: string | null;
  mode?: string | null;
  selectors?: string[];
  issue?: string | null;
}

export interface EmailPosture {
  domain: string;
  mx: string[];
  receives_mail: boolean;
  spf: EmailCheck;
  dmarc: EmailCheck;
  mta_sts: EmailCheck;
  tls_rpt: EmailCheck;
  dkim: EmailCheck;
  issues: string[];
  grade: 'A' | 'B' | 'C' | 'D';
}

export interface SubdomainItem {
  id: number;
  name: string;
  first_seen: string | null;
  last_seen: string | null;
  cname: string | null;
  addresses: string[];
  takeover: string | null;
}

export interface LookalikeItem {
  id: number;
  name: string;
  technique: string;
  mx: boolean;
  addresses: string[];
  first_seen: string | null;
  last_seen: string | null;
}

export interface AttackSurfaceDomain {
  asset_id: number;
  domain: string;
  email: EmailPosture | null;
  email_checked_at: string | null;
  subdomains: SubdomainItem[];
  lookalikes: LookalikeItem[];
}

export interface TakedownRequest {
  domain: string;
  registrar: string | null;
  abuse_email: string | null;
  abuse_phone: string | null;
  rdap_url: string;
  subject: string;
  letter: string;
  error: string | null;
}

export type Confidence = 'LOW' | 'MEDIUM' | 'HIGH';

export interface DarkwebItem {
  id: number;
  source_type: string;
  source_label: string;
  source_name: string;
  source_url: string;
  organization: string;
  matched: string;
  match_kind: string;
  entity_type: string;
  risk_score: number;
  risk_level: Risk;
  confidence: Confidence;
  corroborated_by: string[];
  verification: string;
  discovered: string | null;
  first_seen: string;
  last_seen: string;
  created_at: string;
  group: string | null;
  country: string | null;
}

export interface DarkwebOverview {
  summary: { total: number; new: number; ransomware_claims: number; onion_sources: number; high_risk: number; last_success: string | null };
  distribution: { source_type: string; label: string; count: number }[];
  collectors: { source_type: string; label: string; enabled: boolean; last_success: string | null }[];
  items: DarkwebItem[];
}

export interface DarkwebAdmin {
  enabled: boolean;
  ransomware_live: { feed_enabled: boolean; approved: boolean; ready: boolean; api_key: { configured: boolean; origin: string | null } };
  tor: { enabled: boolean; proxy: string; ready: boolean };
  interval_minutes: number;
  allowlist_text: string;
  rejected: { line: string; reason: string }[];
  sources: { url: string; status: string | null; error: string | null; title: string | null; last_checked: string | null; last_success: string | null }[];
}

export interface ExposureCluster {
  id: number;
  display_id: string;
  indicator: string;
  group: string;
  status: 'Open' | 'Confirmed' | 'Rejected';
  findings: number;
  sources: string[];
  locations: number;
  first_seen: string | null;
  last_seen: string | null;
  confidence: 'High' | 'Medium' | 'Low';
  reasons: string[];
  exact_proof: boolean;
  business_priority: string;
  highest_risk: number;
  members: { finding_id: number; source: string; source_name: string; url: string; indicator: string; type: string;
    risk: string; found: string | null }[];
}

export interface ClusterList {
  items: ExposureCluster[];
  counts: Record<'Open' | 'Confirmed' | 'Rejected', number>;
}

export interface SourceHealth {
  worker: { last_seen: string | null; stale: boolean };
  deliveries: { pending: number; dead_letter: number };
  sources: { source: string; name: string; jobs: number; state: string; states: Record<string, number>;
    last_success: string | null; runs_24h: number; failed_24h: number; rate_limited_24h: number; p95_ms: number | null }[];
  jobs: { key: string; source: string; label: string; interval: number; state: string; last_success: string | null;
    last_failure: string | null; last_error: string | null; failures: number; runs_24h: number; failed_24h: number;
    rate_limited_24h: number; median_ms: number | null; p95_ms: number | null; retry_at: string | null }[];
}

export interface ExecutiveFigures {
  findings: number; high: number; confirmed: number; secrets: number; escalations: number; dismissed: number;
}

export interface ExecutiveSummary {
  company: string;
  period: { days: 7 | 30 | 90; start: string; end: string; previous_start: string };
  posture: { level: 'Critical' | 'Elevated' | 'Guarded' | 'Low'; reason: string; trend: 'Worsening' | 'Stable' | 'Improving'; trend_reason: string };
  current: ExecutiveFigures;
  previous: ExecutiveFigures;
  messages: { text: string; values: Record<string, number> }[];
  categories: { category: string; current: number; previous: number }[];
  sources: { source: string; findings: number }[];
  daily: { date: string; findings: number; high: number }[];
  incidents: { id: number; display_id: string; indicator: string; group: string; confidence: 'High' | 'Medium' | 'Low';
    sources: string[]; locations: number; business_priority: string; last_seen: string }[];
  open_incidents: number;
  pending_high: number;
  top_findings: { id: number; indicator: string; category: string; risk: Risk; exposure: string; asset: string; source: string;
    business_priority: string; detected_at: string; escalate: boolean }[];
  response: { current: ResponseMetrics; previous: ResponseMetrics };
  actions: { kind: string; findings: number; step: string }[];
  coverage: { verified_domains: number; assets: number; sources: number };
  includes_demo: boolean;
  demo: { findings: number; only: boolean };
}

export interface AssetGraphNode {
  id: string;
  asset_id: number | null;
  kind: string;
  label: string;
  priority: string | null;
  verified: boolean | null;
  team: string | null;
  findings: number;
  high: number;
}

export interface AssetGraph {
  nodes: AssetGraphNode[];
  edges: { from: string; to: string; relation: string; derived: boolean; reference: string | null; expires: string | null }[];
  teams: string[];
  unowned_with_findings: number;
}

export interface KevMatch {
  cve: string; name: string; vendor: string; product: string; date_added: string; due_date: string | null;
  ransomware: string; action: string; epss: number | null; epss_percentile: number | null; url: string;
}

export interface SoftwareInventory {
  items: { id: number; vendor: string; product: string; version: string; asset_id: number | null; matches: KevMatch[] }[];
  catalog_loaded: boolean;
  matched: number;
  attribution: string;
}

export interface ConnectorState {
  configured: boolean;
  enabled?: boolean;
  last_checked?: string | null;
  last_status?: string | null;
}

export interface MispState extends ConnectorState { url?: string; has_key?: boolean }
export interface DiscordState extends ConnectorState { channels?: string[] }

export interface IntelSources {
  encryption_ready: boolean;
  ready: Record<'phishing_database' | 'openphish' | 'common_crawl' | 'bluesky' | 'gitlab_snippets' | 'mastodon' | 'matrix', boolean>;
  openphish_approved: boolean;
  common_crawl_off: boolean;
  bluesky_handle: string;
  mastodon_instance: string;
  matrix_homeserver: string;
  matrix_rooms: string[];
  bluesky_app_password: KeyState;
  gitlab_token: KeyState;
  mastodon_token: KeyState;
  matrix_token: KeyState;
}
