// Cliente de la API REST de Norma Clara. La URL base viene de VITE_API_URL (Req. 18.5).
export const API_URL: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type SourceStatus = "OK" | "NOISE_FILTERED" | "CRITICAL_CHANGE";

export interface Source {
  source_id: string;
  name: string;
  agency: string;
  domain: string;
  source_url: string;
  connector_type: "CHILE_MP" | "CHILE_ADUANA" | "MANUAL" | "DEMO";
  latest_version_label: string | null;
  latest_critical_event_id: string | null;
  current_status: SourceStatus;
  noise_discarded_count: number;
  last_checked_at: string | null;
  checklist_count: number;
  owner_email: string;
}

export interface RadarResponse {
  metrics: { watched: number; noise_discarded: number; critical_pending: number; noise_events: number };
  sources: Source[];
}

export type StageStatus = "passed" | "stopped" | "failed" | "warning" | "skipped";

export interface StageInfo {
  stage: "hash" | "diff" | "semantic" | "guardrail";
  status: StageStatus;
  detail: string | null;
}

export interface CycleResult {
  source_id: string;
  outcome:
    | "NO_CHANGE"
    | "INITIAL_SNAPSHOT"
    | "NOISE"
    | "CRITICAL"
    | "ANALYSIS_FAILED"
    | "FETCH_FAILED"
    | "CONCURRENT_UPDATE";
  stage_stopped: string | null;
  event_id: string | null;
  token_reduction_pct: number | null;
  latency_ms: number;
  analysis_cached: boolean;
  ocr_used: boolean;
  version_label: string | null;
  message: string | null;
  stages: StageInfo[];
}

export interface Change {
  clause_ref: string;
  page_v1: number;
  page_v2: number;
  verbatim_before: string;
  verbatim_after: string;
  delta_type: string;
  action_required: string;
  citation_verified: boolean;
  verification_score: number;
  score_before: number;
  score_after: number;
  numeric_mismatch: boolean;
  numeric_mismatch_before: boolean;
  numeric_mismatch_after: boolean;
}

export interface ActionPayload {
  subject?: string | null;
  body?: string | null;
  title?: string | null;
  due_date?: string | null;
  item_label?: string | null;
}

export interface ProposedAction {
  action_id: string;
  type: "DRAFT_EMAIL" | "CREATE_DEADLINE_EVENT" | "UPDATE_CHECKLIST";
  target_role: string;
  payload: ActionPayload;
  status: "PENDING_APPROVAL" | "DISPATCHED" | "DISMISSED";
  dispatched_at: string | null;
  dismissed_at: string | null;
  due_date_past: boolean;
  artifact_key: string | null;
  external_id: string | null;
  external_url: string | null;
  ics_path?: string;
}

export interface EventDetail {
  source_id: string;
  event_id: string;
  event_type: "CRITICAL" | "NOISE";
  created_at: string;
  v1_label: string | null;
  v2_label: string | null;
  token_reduction_pct: number;
  severity: "NONE" | "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  risk_category: string | null;
  summary_title: string;
  business_impact: string;
  noise_reason: string | null;
  changes: Change[];
  proposed_actions: ProposedAction[];
  stage_stopped: string;
  latency_ms: number;
  hunks_truncated: boolean;
  analysis_cached: boolean;
  presigned_url_v1: string | null;
  presigned_url_v2: string | null;
  v1_page_count: number | null;
  v2_page_count: number | null;
  v1_sha256: string | null;
  v2_sha256: string | null;
  source: { source_id: string; name: string; agency: string; source_url: string; owner_email: string } | null;
}

export interface NoiseEntry {
  source_id: string;
  event_id: string;
  source_name: string;
  created_at: string;
  v1_label: string | null;
  v2_label: string | null;
  stage_stopped: string;
  noise_reason: string | null;
  token_reduction_pct: number;
  alerts_sent: number;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "No se pudo conectar con la API");
  }
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = "Datos inválidos: revisa los campos editados";
    } catch {
      /* respuesta sin JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export type DeploymentProfile = "demo" | "produccion";

export interface Health {
  status: string;
  app_mode: string;
  bedrock_mode: string;
  deployment_profile: DeploymentProfile;
}

export const api = {
  health: () => request<Health>("/api/health"),
  radar: () => request<RadarResponse>("/api/radar"),
  check: (sourceId: string) => request<CycleResult>(`/api/sources/${sourceId}/check`, { method: "POST" }),
  upload: (sourceId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<CycleResult>(`/api/sources/${sourceId}/upload`, { method: "POST", body: form });
  },
  event: (sourceId: string, eventId: string) => request<EventDetail>(`/api/events/${sourceId}/${eventId}`),
  noiseLog: () => request<{ total: number; events: NoiseEntry[] }>("/api/noise-log"),
  dispatch: (sourceId: string, eventId: string, actionId: string, edited: ActionPayload) =>
    request<ProposedAction>(
      `/api/events/${sourceId}/${eventId}/actions/${actionId}/dispatch`,
      json({ edited_payload: edited }),
    ),
  dismiss: (sourceId: string, eventId: string, actionId: string) =>
    request<ProposedAction>(`/api/events/${sourceId}/${eventId}/actions/${actionId}/dismiss`, { method: "POST" }),
  resetDemo: () => request<{ reset: boolean }>("/api/demo/reset", { method: "POST" }),
};

export const absoluteApiUrl = (path: string) => `${API_URL}${path}`;
