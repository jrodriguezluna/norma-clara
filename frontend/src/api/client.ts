import { hideManualSources } from "../lib/radar";
// Cliente de la API REST de Norma Clara. La URL base viene de VITE_API_URL (Req. 18.5).
export const API_URL: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type SourceStatus = "OK" | "NOISE_FILTERED" | "CRITICAL_CHANGE";

export interface Source {
  source_id: string;
  name: string;
  agency: string;
  domain: string;
  source_url: string;
  connector_type: "CHILE_MP" | "CHILE_ADUANA" | "CHILE_BCN" | "CHILE_HTTP" | "MANUAL" | "DEMO";
  reference_url: string | null;
  latest_version_label: string | null;
  latest_published_at?: string | null;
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

export type TraceStepKey = "fetch" | "hash" | "extract" | "store" | "diff" | "semantic" | "guardrail" | "save";
export interface TraceStep {
  step: TraceStepKey;
  status: StageStatus;
  service: string | null;
  ms: number | null;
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
    | "DOCUMENT_REJECTED"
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
  trace?: TraceStep[];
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
  /** Página donde se halló la cita cuando no era la citada por el modelo (la siguiente). */
  verified_page_v1?: number | null;
  verified_page_v2?: number | null;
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
  status: "PENDING_APPROVAL" | "DISPATCHED" | "DISMISSED" | "SUPERSEDED";
  dispatched_at: string | null;
  dismissed_at: string | null;
  due_date_past: boolean;
  artifact_key: string | null;
  external_id: string | null;
  external_url: string | null;
  ics_path?: string;
}

/** Decisión de una persona que reclasificó un Evento; no es resultado del modelo. */
export interface HumanReviewSummary {
  decision: "NOISE";
  reason: string;
  reviewed_at: string;
}
export interface HumanReview extends HumanReviewSummary {
  original_event_type: "CRITICAL" | "NOISE";
  original_severity: string;
  discarded_actions: number;
}
export type IngestMode = "LIVE" | "SCHEDULED" | "BACKFILL";
/** Estado del Aviso por correo de un cambio crítico detectado en vivo (Req. 42.3). */
export interface Notification {
  status: "PENDING" | "SENDING" | "SENT" | "FAILED" | "SKIPPED";
  attempts: number;
  recipient: string | null;
  claimed_at: string | null;
  sent_at: string | null;
  message_id: string | null;
  accepted_by_ses?: boolean;
  artifact_key: string | null;
  reason: string | null;
  artifact_url: string | null;
}
export interface NoiseHunk {
  removed_text: string;
  added_text: string;
  page_v1: number | null;
  page_v2: number | null;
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
  v1_published_at: string | null;
  v2_published_at: string | null;
  v1_processed_at: string | null;
  v2_processed_at: string | null;
  v1_origin_note: string | null;
  v2_origin_note: string | null;
  ingest_mode: IngestMode;
  reflow_hunks_dropped: number;
  hunks_sent: number;
  hunks_total: number;
  noise_hunks: NoiseHunk[];
  human_review?: HumanReview | null;
  notification?: Notification | null;
  trace: TraceStep[] | null;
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
  human_review?: HumanReviewSummary | null;
}

export interface ActionsSummary {
  total: number;
  PENDING_APPROVAL: number;
  DISPATCHED: number;
  DISMISSED: number;
  SUPERSEDED: number;
}
export interface TimelineVersion {
  version_label: string;
  version_ts: string;
  published_at: string | null;
  processed_at: string;
  origin_note: string | null;
  origin_url: string | null;
  pipeline_outcome: string | null;
  page_count: number;
  sha256: string;
  pdf_url: string | null;
  event: {
    event_id: string;
    event_type: "CRITICAL" | "NOISE";
    severity: string;
    summary_title: string;
    noise_reason: string | null;
    ingest_mode: IngestMode;
    hunks_truncated: boolean;
    actions: ActionsSummary;
    human_review?: HumanReviewSummary | null;
  } | null;
}
export interface TimelineResponse {
  source: Source;
  versions: TimelineVersion[];
  next_check_at: string | null;
}
export interface ActivityEvent {
  kind: "event";
  id: string;
  occurred_at: string;
  source_id: string;
  source_name: string;
  event_type: "CRITICAL" | "NOISE";
  severity: string;
  summary_title: string;
  noise_reason: string | null;
  v1_label: string | null;
  v2_label: string | null;
  published_at: string | null;
  processed_at: string;
  ingest_mode: IngestMode;
  hunks_truncated: boolean;
  actions: ActionsSummary;
  human_review?: HumanReviewSummary | null;
}
export interface ActivityChecks {
  kind: "checks";
  id: string;
  occurred_at: string;
  oldest_at: string;
  count: number;
  sources_checked: number;
}
export interface ActivityCheck {
  kind: "check";
  id: string;
  occurred_at: string;
  trigger: "MANUAL" | "SCHEDULED";
  sources_checked: number;
  issues: { source_id: string; source_name: string; outcome: string; message: string | null }[];
}
export type ActivityItem = ActivityEvent | ActivityChecks | ActivityCheck;
export interface ActivityResponse {
  items: ActivityItem[];
  next_cursor: string | null;
}
export type ActivityFilter = "CRITICAL" | "NOISE" | "CHECK";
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
  radar: () => request<RadarResponse>("/api/radar").then(hideManualSources),
  check: (sourceId: string) => request<CycleResult>(`/api/sources/${sourceId}/check`, { method: "POST" }),
  upload: (sourceId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<CycleResult>(`/api/sources/${sourceId}/upload`, { method: "POST", body: form });
  },
  timeline: (sourceId: string) => request<TimelineResponse>(`/api/sources/${sourceId}/timeline`),
  activity: (opts: { limit?: number; before?: string | null; type?: ActivityFilter | null } = {}) => {
    const q = new URLSearchParams({ limit: String(opts.limit ?? 10) });
    if (opts.before) q.set("before", opts.before);
    if (opts.type) q.set("type", opts.type);
    return request<ActivityResponse>(`/api/activity?${q}`);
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
