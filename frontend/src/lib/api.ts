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

export interface CompanyWebsite {
  id: string;
  url: string;
  domain: string;
  is_primary: boolean;
  source: "uploaded" | "manual" | "discovered";
  verified: boolean;
  created_at: string;
}

export interface Company {
  id: string;
  name: string;
  primary_domain: string | null;
  country: string | null;
  city: string | null;
  industry_input: string | null;
  notes: string | null;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
  websites: CompanyWebsite[];
}

export interface CompanyPage {
  items: Company[];
  total: number;
  limit: number;
  offset: number;
}

export interface CompanyCreate {
  name: string;
  website?: string;
  country?: string;
  city?: string;
  industry?: string;
  notes?: string;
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
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  const text = await res.text();
  const body: unknown = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, errorMessage(body, `Request failed (${res.status})`), body);
  return body as T;
}

export const api = {
  systemStatus: () => request<SystemStatus>(`${API_BASE_PATH}/system/status`),
  submitWorkerPing: () => request<{ task_id: string }>(`${API_BASE_PATH}/system/worker-ping`, { method: "POST" }),
  taskState: (id: string) => request<TaskState>(`${API_BASE_PATH}/system/tasks/${encodeURIComponent(id)}`),
  listCompanies: (params: { search?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set("search", params.search);
    qs.set("limit", String(params.limit ?? 50));
    qs.set("offset", String(params.offset ?? 0));
    return request<CompanyPage>(`${API_BASE_PATH}/companies?${qs}`);
  },
  getCompany: (id: string) => request<Company>(`${API_BASE_PATH}/companies/${encodeURIComponent(id)}`),
  createCompany: (data: CompanyCreate) =>
    request<Company>(`${API_BASE_PATH}/companies`, { method: "POST", body: JSON.stringify(data) }),
};
