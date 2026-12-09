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

export type CompanySort = "-created_at" | "created_at" | "-updated_at" | "company_name" | "-company_name";

export interface CompanyQuery {
  search?: string;
  country?: string;
  industry?: string;
  company_status?: CompanyStatus;
  duplicate_status?: DuplicateStatus;
  has_website?: boolean;
  sort?: CompanySort;
  limit?: number;
  offset?: number;
}

export interface EvidenceRef {
  source_document_id: string | null;
  source_url: string | null;
  quote: string | null;
}

export interface Finding {
  value: string;
  kind: "fact" | "inference" | "hypothesis" | "unknown";
  evidence: EvidenceRef[];
}

export interface CompanyResearch {
  id: string;
  research_summary: string | null;
  business_model: string | null;
  products_and_services: Finding[] | null;
  industries_served: Finding[] | null;
  research_confidence: "high" | "medium" | "low" | "unknown";
  model_name: string | null;
  created_at: string;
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

function errorMessage(body: unknown, fallback: string): string {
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_PATH}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  const text = await res.text();
  const body: unknown = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, errorMessage(body, `Request failed (${res.status})`), body);
  return body as T;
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
  createCompany: (data: CompanyCreate) =>
    request<Company>("/companies", { method: "POST", body: JSON.stringify(compact(data)) }),
  updateCompany: (id: string, data: CompanyUpdate) =>
    request<Company>(`/companies/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteCompany: (id: string) => request<null>(`/companies/${encodeURIComponent(id)}`, { method: "DELETE" }),
  companyResearch: (id: string) =>
    request<Page<CompanyResearch> & { company_id: string }>(`/companies/${encodeURIComponent(id)}/research`),
};
