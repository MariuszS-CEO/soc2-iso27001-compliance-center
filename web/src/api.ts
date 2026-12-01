// Typed client for the Compliance Center API. The bearer token lives in sessionStorage so it is
// dropped when the tab closes; see docs/security.md for the trade-offs versus cookies.

export type Role = "owner" | "admin" | "compliance_manager" | "contributor" | "auditor_readonly";
export type GapStatus = "implemented" | "partial" | "missing" | "not_applicable";
export type ControlStatus = "not_started" | "in_progress" | "implemented" | "not_applicable";
export type Level = "low" | "medium" | "high" | "critical";

export interface User { id: string; email: string; full_name: string; role: Role; is_active: boolean; last_login_at: string | null }
export interface Me { user: User; tenant: { id: string; name: string; slug: string }; permissions: string[] }
export interface Framework { id: string; code: string; name: string; version: string; scope: string; requirement_count: number }
export interface Requirement { id: string; ref: string; title: string; category: string }
export interface Control {
  id: string; code: string; title: string; description: string; domain: string; status: ControlStatus;
  owner_id: string | null; owner_name: string | null; implementation_notes: string; na_justification: string;
  review_frequency_days: number; last_reviewed_at: string | null; review_overdue: boolean; gap_status: GapStatus;
  frameworks: string[]; evidence_count: number; updated_at: string;
}
export interface ControlDetail extends Control {
  mappings: { requirement_id: string; framework: string; ref: string; title: string }[];
  evidence: Evidence[]; policy_ids: string[]; risk_ids: string[];
}
export interface Evidence {
  id: string; title: string; description: string; kind: string; status: "pending_review" | "accepted" | "rejected";
  source_url: string | null; file_name: string | null; file_size: number | null; sha256: string | null;
  collected_on: string; valid_until: string | null; is_expired: boolean; is_current: boolean;
  uploaded_by: string | null; reviewed_by: string | null; review_comment: string; control_ids: string[];
}
export interface Policy {
  id: string; code: string; title: string; status: "draft" | "in_review" | "approved" | "retired"; version: number;
  owner_id: string | null; last_edited_by: string | null; approved_by: string | null; approved_at: string | null;
  next_review_date: string | null; review_overdue: boolean; is_sample: boolean; control_ids: string[]; body?: string;
}
export interface PolicyVersion { version: number; body: string; approved_by: string | null; approved_at: string }
export interface Risk {
  id: string; ref: string; title: string; description: string; category: string; likelihood: number; impact: number;
  residual_likelihood: number | null; residual_impact: number | null; inherent_score: number; residual_score: number | null;
  severity: Level; treatment: string; treatment_plan: string; status: string; owner_id: string | null;
  due_date: string | null; control_ids: string[];
}
export interface Vendor {
  id: string; name: string; service: string; website: string | null; criticality: Level; risk_rating: Level;
  data_classification: string; processes_personal_data: boolean; dpa_signed: boolean; baa_signed: boolean;
  assurance_reports: string; status: string; owner_id: string | null; last_review_date: string | null;
  next_review_date: string | null; review_overdue: boolean; dpa_missing: boolean; notes: string;
}
export interface Counts { implemented: number; partial: number; missing: number; not_applicable: number }
export interface Dashboard {
  as_of: string; tenant: string; disclaimer: string; overall_readiness_pct: number;
  frameworks: { code: string; name: string; version: string; readiness_pct: number; counts: Counts; requirements: number }[];
  controls: { total: number; by_status: Record<string, number>; by_gap: Counts; review_overdue: number; unowned: number };
  evidence: { total: number; accepted_current: number; pending_review: number; rejected: number; expired: number; expiring_30d: number };
  policies: { total: number; by_status: Record<string, number>; review_overdue: number };
  risks: { open: number; by_severity: Record<string, number>; heatmap: number[][];
    top: { id: string; ref: string; title: string; score: number; severity: Level; treatment: string; owner: string | null }[] };
  vendors: { active: number; by_criticality: Record<string, number>; review_overdue: number; personal_data_without_dpa: number };
  attention: string[];
}
export interface GapReport {
  as_of: string; disclaimer: string;
  controls: { counts: Counts; readiness_pct: number;
    items: { id: string; code: string; title: string; declared_status: string; gap_status: GapStatus; current_evidence: number; reason: string }[] };
  frameworks: { code: string; name: string; version: string; readiness_pct: number; counts: Counts;
    requirements: { id: string; ref: string; title: string; category: string; status: GapStatus; controls: string[] }[] }[];
}
export interface AuditEvent { id: string; actor_id: string | null; action: string; entity_type: string; entity_id: string | null; detail: Record<string, unknown>; created_at: string }

const TOKEN_KEY = "cc.token";
export const auth = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

type Query = Record<string, string | number | boolean | undefined | null>;

async function request<T>(method: string, path: string, body?: unknown, query?: Query): Promise<T> {
  const url = new URL(`/api/v1${path}`, window.location.origin);
  Object.entries(query ?? {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v)); });
  const headers: Record<string, string> = {};
  const token = auth.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const res = await fetch(url, { method, headers, body: payload });
  if (res.status === 401 && path !== "/auth/login") {
    auth.clear();
    window.dispatchEvent(new Event("cc:logout"));
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const data = await res.json();
      msg = typeof data.detail === "string" ? data.detail : data.detail?.map((d: { msg: string }) => d.msg).join("; ") ?? msg;
    } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>("GET", path, undefined, query),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  del: (path: string) => request<void>("DELETE", path),
  async download(path: string, filename: string) {
    const blob = await request<Blob>("GET", path);
    const href = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href, download: filename });
    a.click();
    URL.revokeObjectURL(href);
  },
};
