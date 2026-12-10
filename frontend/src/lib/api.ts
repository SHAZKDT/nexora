// Typed client for the Nexora backend. See lib/config.ts for how requests reach the backend.
import { API_BASE_PATH } from "@/lib/config";

export type CheckStatus = "ok" | "degraded" | "down";

export interface ComponentStatus {
  status: CheckStatus;
  detail: string | null;
}

export interface SystemStatus {
  status: CheckStatus;
  version: string;
  environment: string;
  components: Record<string, ComponentStatus>;
}

export interface TaskState {
  task_id: string;
  state: string;
  result: Record<string, unknown> | null;
}

export type CompanyStatus = "active" | "archived";
export type DuplicateStatus = "none" | "possible_duplicate" | "reviewed_distinct";
export type WebsiteType = "primary" | "secondary" | "regional" | "product" | "other";
export type VerificationStatus = "unverified" | "verified" | "rejected";

export interface CompanyWebsite {
  id: string;
  website_url: string;
  domain: string;
  website_type: WebsiteType;
  verification_status: VerificationStatus;
  source: "uploaded" | "manual" | "discovered";
  created_at: string;
}

export interface CompanyRef {
  id: string;
  company_name: string;
  website: string | null;
  country: string | null;
}

export interface Company {
  id: string;
  company_name: string;
  normalized_name: string;
  website: string | null;
  primary_domain: string | null;
  website_discovery_status: "not_required" | "required";
  industry: string | null;
  country: string | null;
  city: string | null;
  company_description: string | null;
  employee_range: string | null;
  revenue_range: string | null;
  linkedin_url: string | null;
  company_status: CompanyStatus;
  duplicate_status: DuplicateStatus;
  possible_duplicate_of: CompanyRef | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  websites: CompanyWebsite[];
  // Present in company list results (Phase 8).
  research_status?: ResearchStatus;
  qualification_status?: QualificationStatus | null;
  icp_score?: number | null;
  opportunity_status?: OpportunityStatus;
  opportunities_to_review?: number;
  opportunities_total?: number;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface CompanyCreate {
  company_name: string;
  website?: string;
  industry?: string;
  country?: string;
  city?: string;
  company_description?: string;
  employee_range?: string;
  revenue_range?: string;
  linkedin_url?: string;
  notes?: string;
}

export type CompanyUpdate = Partial<{ [K in keyof CompanyCreate]: CompanyCreate[K] | null }> & {
  company_status?: CompanyStatus;
  duplicate_status?: "reviewed_distinct";
};

export type CompanySort = "-created_at" | "created_at" | "-updated_at" | "company_name" | "-company_name" | "-icp_score" | "icp_score";

export interface CompanyQuery {
  search?: string;
  country?: string;
  industry?: string;
  city?: string;
  research_status?: ResearchStatus;
  opportunity_status?: OpportunityStatus;
  qualification_status?: QualificationStatus | "not_scored";
  min_icp_score?: number;
  max_icp_score?: number;
  company_status?: CompanyStatus;
  duplicate_status?: DuplicateStatus;
  has_website?: boolean;
  sort?: CompanySort;
  limit?: number;
  offset?: number;
}

export interface EvidenceRecord {
  claim: string;
  source_url: string | null;
  source_document_id: string | null;
  supporting_excerpt: string | null;
  evidence_type: "direct_fact" | "inference" | null;
  confidence: number | null;
  verification: "verified" | "partial" | "not_found" | "unknown_source" | null;
}

export interface CompanyResearch {
  id: string;
  research_job_id: string | null;
  company_summary: string | null;
  business_model: string | null;
  products_and_services: string[] | null;
  industries_served: string[] | null;
  customer_segments: string[] | null;
  locations: string[] | null;
  technologies: string[] | null;
  operational_signals: string[] | null;
  growth_signals: string[] | null;
  expansion_signals: string[] | null;
  hiring_signals: string[] | null;
  digital_transformation_signals: string[] | null;
  potential_challenges: string[] | null;
  unknown_information: string[] | null;
  research_confidence: "high" | "medium" | "low" | "unknown";
  confidence_score: number | null;
  evidence_references: EvidenceRecord[] | null;
  source_document_ids: string[] | null;
  model_name: string | null;
  prompt_version: string | null;
  duration_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  created_at: string;
}

export interface ResearchJob {
  id: string;
  company: { id: string; company_name: string };
  status: "pending" | "running" | "completed" | "failed" | "cancelled";
  kind: "company_research" | "opportunity_discovery";
  trigger: string;
  model_name: string | null;
  source_count: number | null;
  input_chars: number | null;
  attempts: number;
  duration_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  reused_result: boolean;
  warnings:
    | {
        type: string;
        source_url?: string;
        excerpt?: string;
        detail?: string;
        title?: string;
        reason?: string;
        product?: string;
        field?: string;
        text?: string;
        kinds?: string[];
        count?: number;
      }[]
    | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public body: unknown,
  ) {
    super(message);
  }
}

export function errorMessage(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
    if (Array.isArray(detail) && detail[0]?.msg) {
      const field = Array.isArray(detail[0].loc) ? detail[0].loc[detail[0].loc.length - 1] : null;
      return field ? `${field}: ${detail[0].msg}` : String(detail[0].msg);
    }
  }
  return fallback;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_PATH}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  const text = await res.text();
  const body: unknown = text ? JSON.parse(text) : null;
  if (res.status === 401 && !path.startsWith("/auth/")) notifySignedOut();
  if (!res.ok) throw new ApiError(res.status, errorMessage(body, `Request failed (${res.status})`), body);
  return body as T;
}

/** The session ended (expired, signed out elsewhere): the app shell sends the user to the sign-in page. */
export const SIGNED_OUT_EVENT = "nexora:signed-out";
export function notifySignedOut() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
}

/** Drop empty strings so optional fields are omitted rather than sent as "". */
function compact<T extends object>(data: T): Partial<T> {
  return Object.fromEntries(Object.entries(data).filter(([, v]) => v !== "" && v !== undefined)) as Partial<T>;
}

export const api = {
  systemStatus: () => request<SystemStatus>("/system/status"),
  submitWorkerPing: () => request<{ task_id: string }>("/system/worker-ping", { method: "POST" }),
  taskState: (id: string) => request<TaskState>(`/system/tasks/${encodeURIComponent(id)}`),

  listCompanies: (query: CompanyQuery = {}) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== "") qs.set(key, String(value));
    }
    return request<Page<Company>>(`/companies?${qs}`);
  },
  getCompany: (id: string) => request<Company>(`/companies/${encodeURIComponent(id)}`),
  createCompany: (data: CompanyCreate) => request<Company>("/companies", { method: "POST", body: JSON.stringify(compact(data)) }),
  updateCompany: (id: string, data: CompanyUpdate) =>
    request<Company>(`/companies/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteCompany: (id: string) => request<null>(`/companies/${encodeURIComponent(id)}`, { method: "DELETE" }),
};

// ---- Imports ------------------------------------------------------------------------------

export type ImportStatus = "awaiting_confirmation" | "queued" | "running" | "completed" | "failed" | "cancelled";
export type ImportIssueType = "invalid_row" | "duplicate" | "possible_duplicate";

export interface ImportJob {
  id: string;
  status: ImportStatus;
  file_format: "csv" | "xlsx" | "xls";
  sheet_name: string | null;
  uploaded_file: { original_filename: string; size_bytes: number; sha256: string };
  detected_columns: string[] | null;
  column_mapping: Record<string, string> | null;
  total_rows: number;
  processed_rows: number;
  created_rows: number;
  duplicate_rows: number;
  possible_duplicate_rows: number;
  error_rows: number;
  error_message: string | null;
  progress_percent: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ImportDetail extends ImportJob {
  preview_rows: Record<string, string>[] | null;
  target_fields: { field: string; required: boolean }[];
}

export interface ImportIssue {
  id: string;
  row_number: number;
  issue_type: ImportIssueType;
  field: string | null;
  message: string;
  row_data: Record<string, string | null> | null;
  company_id: string | null;
  related_company_id: string | null;
}

/** Upload with progress reporting (fetch cannot report upload progress). */
export function uploadImport(file: File, onProgress: (percent: number) => void): Promise<ImportDetail> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_PATH}/imports`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      if (xhr.status === 401) notifySignedOut();
      let body: unknown = null;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        /* non-JSON error page */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as ImportDetail);
      else reject(new ApiError(xhr.status, errorMessage(body, `Upload failed (${xhr.status})`), body));
    };
    xhr.onerror = () => reject(new ApiError(0, "Upload failed: could not reach the server", null));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

export const importsApi = {
  list: (query: { status?: ImportStatus; limit?: number; offset?: number } = {}) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) if (value !== undefined) qs.set(key, String(value));
    return request<Page<ImportJob>>(`/imports?${qs}`);
  },
  get: (id: string) => request<ImportDetail>(`/imports/${encodeURIComponent(id)}`),
  confirm: (id: string, column_mapping: Record<string, string | null>) =>
    request<ImportJob>(`/imports/${encodeURIComponent(id)}/confirm`, {
      method: "POST",
      body: JSON.stringify({ column_mapping }),
    }),
  issues: (id: string, query: { issue_type?: ImportIssueType; limit?: number; offset?: number } = {}) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) if (value !== undefined) qs.set(key, String(value));
    return request<Page<ImportIssue>>(`/imports/${encodeURIComponent(id)}/errors?${qs}`);
  },
  reportUrl: (id: string, issueType?: ImportIssueType) =>
    `${API_BASE_PATH}/imports/${encodeURIComponent(id)}/errors?format=csv${issueType ? `&issue_type=${issueType}` : ""}`,
};

// ---- Crawling ------------------------------------------------------------------------------

export type CrawlJobStatus = "pending" | "running" | "completed" | "partial" | "failed" | "cancelled";
export type CrawlPageStatus = "queued" | "fetched" | "duplicate" | "failed" | "blocked" | "skipped";

export interface CrawlPage {
  id: string;
  url: string;
  final_url: string | null;
  category: string;
  depth: number;
  status: CrawlPageStatus;
  attempts: number;
  http_status: number | null;
  error: string | null;
  duration_ms: number | null;
  fetched_at: string | null;
  source_document_id: string | null;
}

export interface CrawlJob {
  id: string;
  company: { id: string; company_name: string; website: string | null };
  status: CrawlJobStatus;
  start_url: string;
  scope_domains: string[] | null;
  robots_allowed: boolean | null;
  pages_discovered: number;
  pages_fetched: number;
  pages_failed: number;
  pages_blocked: number;
  pages_processed: number;
  progress_percent: number;
  error_message: string | null;
  cancel_requested_at: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface CrawlJobDetail extends CrawlJob {
  pages: CrawlPage[];
}

export interface SourceSummary {
  id: string;
  company_id: string;
  crawl_job_id: string | null;
  source_url: string | null;
  source_type: string;
  page_title: string | null;
  content_hash: string | null;
  http_status: number | null;
  fetched_at: string | null;
  crawl_status: string;
  evidence_metadata: Record<string, unknown> | null;
  excerpt: string;
}

export interface SourceDocument extends SourceSummary {
  extracted_text: string | null;
}

const qs = (query: object) =>
  new URLSearchParams(
    Object.entries(query)
      .filter(([, v]) => v !== undefined && v !== "")
      .map(([k, v]) => [k, String(v)]),
  ).toString();

export const crawlApi = {
  start: (companyId: string) => request<CrawlJob>(`/companies/${encodeURIComponent(companyId)}/crawl`, { method: "POST" }),
  list: (query: { status?: CrawlJobStatus; company_id?: string; limit?: number; offset?: number } = {}) =>
    request<Page<CrawlJob>>(`/crawl-jobs?${qs(query)}`),
  get: (id: string) => request<CrawlJobDetail>(`/crawl-jobs/${encodeURIComponent(id)}`),
  cancel: (id: string) => request<CrawlJob>(`/crawl-jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  sources: (companyId: string, query: { limit?: number; offset?: number } = {}) =>
    request<Page<SourceSummary>>(`/companies/${encodeURIComponent(companyId)}/sources?${qs(query)}`),
  source: (companyId: string, sourceId: string) =>
    request<SourceDocument>(`/companies/${encodeURIComponent(companyId)}/sources/${encodeURIComponent(sourceId)}`),
};

export const researchApi = {
  start: (companyId: string) => request<ResearchJob>(`/companies/${encodeURIComponent(companyId)}/research`, { method: "POST" }),
  jobs: (companyId: string, limit = 1) => request<Page<ResearchJob>>(`/research-jobs?${qs({ company_id: companyId, limit })}`),
  results: (companyId: string) =>
    request<Page<CompanyResearch> & { company_id: string }>(`/companies/${encodeURIComponent(companyId)}/research?limit=1`),
};

// ---- ICP and qualification ---------------------------------------------------------------------

export type QualificationStatus = "strong_fit" | "potential_fit" | "weak_fit" | "disqualified" | "needs_review";

export const SCORE_CATEGORIES = [
  "industry_fit",
  "company_size_fit",
  "geographic_fit",
  "product_relevance",
  "operational_need",
  "growth_signals",
  "technology_fit",
  "evidence_quality",
] as const;
export type ScoreCategory = (typeof SCORE_CATEGORIES)[number];

export interface DisqualificationRule {
  field: "industry" | "country" | "region" | "employee_range" | "revenue_range" | "any_text";
  values: string[];
  reason: string;
}

export interface ICPCriteria {
  target_industries: string[];
  excluded_industries: string[];
  target_countries: string[];
  target_regions: string[];
  preferred_company_sizes: string[];
  revenue_ranges: string[];
  preferred_business_models: string[];
  target_technologies: string[];
  operational_characteristics: string[];
  business_challenges: string[];
  positive_signals: string[];
  negative_signals: string[];
  disqualification_rules: DisqualificationRule[];
  weights: Record<ScoreCategory, number>;
  thresholds: { strong_fit: number; potential_fit: number; min_coverage: number };
}

export interface ICPVersion {
  id: string;
  name: string;
  version: number;
  description: string | null;
  change_note: string | null;
  is_active: boolean;
  criteria: ICPCriteria;
  created_by: string | null;
  created_at: string;
}

export interface Product {
  id: string;
  name: string;
  category: string | null;
  description: string | null;
  keywords: string[];
  problems_solved: string[];
  target_industries: string[];
  target_company_types: string[];
  business_outcomes: string[];
  operational_challenges: string[];
  disqualifying_conditions: string[];
  is_active: boolean;
}

export type ProductInput = Omit<Product, "id">;

export interface CategoryScore {
  category: ScoreCategory;
  label: string;
  weight: number;
  status: "scored" | "unknown" | "not_configured";
  score: number | null;
  explanation: string;
  evidence: { term: string; source: string; text: string }[];
}

export interface Qualification {
  id: string;
  company_id: string;
  icp_version: number | null;
  qualification_status: QualificationStatus;
  icp_score: number | null;
  coverage: number | null;
  score_breakdown: CategoryScore[] | null;
  disqualification_reasons: { rule: string; reason: string; matched: string; source: string }[] | null;
  signal_adjustments: { type: "positive" | "negative"; term: string; source: string; points: number }[] | null;
  positive_signals: string[] | null;
  negative_signals: string[] | null;
  missing_information: string[] | null;
  explanation: string | null;
  input_hash: string | null;
  engine_version: string | null;
  is_current: boolean;
  created_at: string;
}

export interface QualificationRow extends Qualification {
  company: { id: string; company_name: string; primary_domain: string | null; country: string | null; industry: string | null };
}

export interface QualificationTable {
  icp: ICPVersion | null;
  items: QualificationRow[];
  total: number;
  limit: number;
  offset: number;
  status_counts: Partial<Record<QualificationStatus, number>>;
}

export type QualificationSort = "best_fit" | "-icp_score" | "icp_score" | "company_name" | "-created_at" | "-coverage";

export const qualificationApi = {
  icps: () => request<ICPVersion[]>("/icp"),
  activeIcp: () => request<ICPVersion>("/icp/active"),
  createIcp: (body: { name: string; change_note?: string; criteria: ICPCriteria; activate: boolean }) =>
    request<ICPVersion>("/icp", { method: "POST", body: JSON.stringify(body) }),
  activateIcp: (id: string) => request<ICPVersion>(`/icp/${encodeURIComponent(id)}/activate`, { method: "POST" }),
  products: () => request<Product[]>("/products"),
  createProduct: (body: ProductInput) => request<Product>("/products", { method: "POST", body: JSON.stringify(body) }),
  updateProduct: (id: string, body: Partial<ProductInput>) =>
    request<Product>(`/products/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteProduct: (id: string) => request<null>(`/products/${encodeURIComponent(id)}`, { method: "DELETE" }),
  table: (query: {
    status?: QualificationStatus;
    min_score?: number;
    search?: string;
    sort?: QualificationSort;
    limit?: number;
    offset?: number;
  }) => request<QualificationTable>(`/qualifications?${qs(query)}`),
  recalculate: () => request<{ queued: boolean }>("/qualifications/recalculate", { method: "POST" }),
  company: (companyId: string) =>
    request<{ current: Qualification | null; history: Qualification[] }>(`/companies/${encodeURIComponent(companyId)}/qualification`),
  qualify: (companyId: string) => request<Qualification>(`/companies/${encodeURIComponent(companyId)}/qualify`, { method: "POST" }),
};

// ---- opportunities (Phase 7) ------------------------------------------------------------------

export type ReviewStatus = "pending_review" | "accepted" | "rejected" | "needs_more_info";
export type ProblemBasis = "verified_fact" | "inference" | "hypothesis";
export type RejectionReason =
  "not_relevant" | "wrong_product" | "insufficient_evidence" | "incorrect_facts" | "already_customer" | "bad_timing" | "other";
export type OpportunitySort = "priority" | "-priority_score" | "-confidence_score" | "-created_at" | "company_name";

export interface OpportunityEvidence {
  evidence_id: string | null;
  claim: string;
  source_url: string;
  source_document_id: string | null;
  supporting_excerpt: string;
  evidence_type: string;
  verification: string;
}

export interface Opportunity {
  id: string;
  company_id: string;
  company: { id: string; company_name: string; primary_domain: string | null; country: string | null; industry: string | null };
  opportunity_title: string;
  matched_product_or_service: string | null;
  product_and_service_id: string | null;
  business_problem: string | null;
  problem_basis: ProblemBasis;
  evidence_of_problem: OpportunityEvidence[];
  proposed_solution: string | null;
  expected_business_outcome: string | null;
  supporting_source_urls: string[];
  confidence: "high" | "medium" | "low" | "unknown";
  confidence_score: number | null;
  priority: "high" | "medium" | "low";
  priority_score: number | null;
  score_details: Record<string, string | number | null> | null;
  assumptions: string[];
  missing_information: string[];
  suggested_sales_questions: string[];
  review_status: ReviewStatus;
  rejection_reason: RejectionReason | null;
  review_notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  edited_by: string | null;
  edited_at: string | null;
  ai_original: Record<string, unknown> | null;
  company_research_id: string | null;
  discovery_job_id: string | null;
  created_at: string;
}

export interface OpportunityTable {
  items: Opportunity[];
  total: number;
  limit: number;
  offset: number;
  status_counts: Partial<Record<ReviewStatus, number>>;
}

export type OpportunityEdit = Partial<
  Pick<
    Opportunity,
    | "opportunity_title"
    | "business_problem"
    | "problem_basis"
    | "proposed_solution"
    | "expected_business_outcome"
    | "assumptions"
    | "missing_information"
    | "suggested_sales_questions"
  >
>;

export const opportunityApi = {
  table: (query: {
    review_status?: ReviewStatus;
    priority?: "high" | "medium" | "low";
    min_confidence?: number;
    product_id?: string;
    search?: string;
    sort?: OpportunitySort;
    limit?: number;
    offset?: number;
  }) => request<OpportunityTable>(`/opportunities?${qs(query)}`),
  get: (id: string) => request<Opportunity>(`/opportunities/${encodeURIComponent(id)}`),
  edit: (id: string, body: OpportunityEdit) =>
    request<Opportunity>(`/opportunities/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  review: (id: string, body: { status: ReviewStatus; rejection_reason?: RejectionReason; notes?: string }) =>
    request<Opportunity>(`/opportunities/${encodeURIComponent(id)}/review`, { method: "POST", body: JSON.stringify(body) }),
  company: (companyId: string) =>
    request<{ items: Opportunity[]; latest_job: ResearchJob | null; can_discover: boolean; reason: string | null }>(
      `/companies/${encodeURIComponent(companyId)}/opportunities`,
    ),
  discover: (companyId: string) =>
    request<ResearchJob>(`/companies/${encodeURIComponent(companyId)}/opportunities/discover`, { method: "POST" }),
};

// ---- sign-in, users, settings, dashboard (Phase 8) ------------------------------------------------

export type Role = "admin" | "manager" | "sales";
export type PermissionName = "read" | "research" | "manage_icp" | "delete_companies" | "manage_settings" | "manage_users";

export interface Me {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  must_change_password: boolean;
  permissions: PermissionName[];
}

export interface UserAccount {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  locked_until: string | null;
  created_at: string;
}

export const authApi = {
  me: () => request<Me>("/auth/me"),
  login: (email: string, password: string) => request<Me>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => request<null>("/auth/logout", { method: "POST" }),
  changePassword: (current_password: string, new_password: string) =>
    request<null>("/auth/password", { method: "POST", body: JSON.stringify({ current_password, new_password }) }),
};

export const usersApi = {
  list: () => request<UserAccount[]>("/users"),
  create: (body: { email: string; full_name: string; role: Role; password: string }) =>
    request<UserAccount>("/users", { method: "POST", body: JSON.stringify(body) }),
  update: (id: string, body: Partial<Pick<UserAccount, "full_name" | "role" | "is_active">>) =>
    request<UserAccount>(`/users/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  resetPassword: (id: string, password: string) =>
    request<UserAccount>(`/users/${encodeURIComponent(id)}/password`, { method: "POST", body: JSON.stringify({ password }) }),
};

export interface OrganizationProfile {
  company_name: string;
  website: string | null;
  description: string | null;
  value_proposition: string | null;
  target_markets: string | null;
  updated_by?: string | null;
  updated_at?: string;
}

export const settingsApi = {
  organization: () => request<OrganizationProfile | null>("/settings/organization"),
  saveOrganization: (body: OrganizationProfile) =>
    request<OrganizationProfile>("/settings/organization", { method: "PUT", body: JSON.stringify(body) }),
  ai: () => request<Record<string, string | number | boolean>>("/settings/ai"),
  crawler: () => request<Record<string, string | number | boolean>>("/settings/crawler"),
};

export interface QueueStatus {
  crawl: { pending: number; running: number };
  ai_research: { pending: number; running: number };
  discovery: { pending: number; running: number };
}

export interface FailedJob {
  kind: "crawl" | "ai_research" | "discovery";
  job_id: string;
  company_id: string;
  company_name: string;
  finished_at: string | null;
  error: string | null;
}

export interface ActivityItem {
  occurred_at: string;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  details: Record<string, unknown> | null;
}

export interface DashboardSummary {
  companies: { total: number; researched: number; awaiting_research: number; in_progress: number; failed: number };
  qualification: { icp: { name: string; version: number } | null; strong_fit: number; potential_fit: number; needs_review: number };
  opportunities: { total: number; to_review: number; accepted: number; rejected: number };
  imports: { total: number };
  queue: QueueStatus;
  failed_jobs: { count: number; window_days: number; items: FailedJob[] };
  recent_activity: ActivityItem[];
}

export const dashboardApi = {
  summary: () => request<DashboardSummary>("/dashboard/summary"),
  queue: () => request<QueueStatus>("/dashboard/queue"),
  failedJobs: () => request<{ items: FailedJob[]; window_days: number }>("/dashboard/failed-jobs"),
};

export type ResearchStatus = "in_progress" | "researched" | "failed" | "crawled" | "not_started";
export type OpportunityStatus = "to_review" | "accepted" | "rejected" | "none";
export type BulkAction = "crawl" | "research" | "discover" | "qualify" | "delete";

export interface CompanyFacets {
  industries: string[];
  countries: string[];
  cities: string[];
  research_status_counts: Partial<Record<ResearchStatus, number>>;
}

export interface BulkOutcome {
  company_id: string;
  company_name: string | null;
  outcome: "started" | "skipped" | "failed";
  message: string;
}

export const companyListApi = {
  facets: () => request<CompanyFacets>("/companies/facets"),
  bulk: (action: BulkAction, company_ids: string[]) =>
    request<{ results: BulkOutcome[] }>("/companies/bulk", { method: "POST", body: JSON.stringify({ action, company_ids }) }),
};
