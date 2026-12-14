"""Modelos de datos (contrato 02 + correcciones del diseño)."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Enumeraciones
# ---------------------------------------------------------------------------

ConnectorType = Literal["CHILE_MP", "CHILE_ADUANA", "CHILE_BCN", "CHILE_HTTP", "MANUAL", "DEMO"]
SourceStatus = Literal["OK", "NOISE_FILTERED", "CRITICAL_CHANGE"]
PipelineOutcome = Literal[
    "INITIAL_SNAPSHOT", "COSMETIC_DISCARDED", "SUBSTANTIVE_CHANGE", "ANALYSIS_FAILED"
]
EventType = Literal["CRITICAL", "NOISE"]
ActionStatus = Literal["PENDING_APPROVAL", "DISPATCHED", "DISMISSED", "SUPERSEDED"]
IngestMode = Literal["LIVE", "SCHEDULED", "BACKFILL"]
ActionType = Literal["DRAFT_EMAIL", "CREATE_DEADLINE_EVENT", "UPDATE_CHECKLIST"]
Severity = Literal["NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
RiskCategory = Literal[
    "PLAZOS", "GARANTIA_Y_MULTAS", "REQUISITO_TECNICO", "ARANCEL_O_CERTIFICADO", "EVALUACION", "OTRO"
]
DeltaType = Literal[
    "THRESHOLD_INCREASED",
    "DEADLINE_SHORTENED",
    "NEW_REQUIREMENT_ADDED",
    "REQUIREMENT_REMOVED",
    "PENALTY_MODIFIED",
    "OTHER_OPERATIONAL",
]


class Stage(str, Enum):
    STAGE_0_HASH = "STAGE_0_HASH"
    STAGE_1_DIFF = "STAGE_1_DIFF"
    STAGE_2_COSMETIC = "STAGE_2_COSMETIC"
    STAGE_2_SEMANTIC = "STAGE_2_SEMANTIC"
    STAGE_3_CRITICAL = "STAGE_3_CRITICAL"


class Outcome(str, Enum):
    NO_CHANGE = "NO_CHANGE"
    INITIAL_SNAPSHOT = "INITIAL_SNAPSHOT"
    NOISE = "NOISE"
    CRITICAL = "CRITICAL"
    ANALYSIS_FAILED = "ANALYSIS_FAILED"
    FETCH_FAILED = "FETCH_FAILED"
    CONCURRENT_UPDATE = "CONCURRENT_UPDATE"
    DOCUMENT_REJECTED = "DOCUMENT_REJECTED"


# ---------------------------------------------------------------------------
# Utilidades de tiempo e identificadores
# ---------------------------------------------------------------------------

COMPACT_TS = "%Y%m%dT%H%M%SZ"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def compact_ts(dt: datetime | None = None) -> str:
    """`version_ts` en formato `YYYYMMDDTHHMMSSZ` (Req. 3.6)."""
    return (dt or utcnow()).astimezone(timezone.utc).strftime(COMPACT_TS)


def parse_compact_ts(value: str) -> datetime:
    return datetime.strptime(value, COMPACT_TS).replace(tzinfo=timezone.utc)


def iso_now() -> str:
    return utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    """Lee `YYYY-MM-DDTHH:MM:SSZ` (o solo la fecha) como UTC."""
    if "T" not in value:
        fmt = "%Y-%m-%d"
    else:
        fmt = "%Y-%m-%dT%H:%M:%S.%fZ" if "." in value else "%Y-%m-%dT%H:%M:%SZ"
    return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)


def new_event_id(dt: datetime | None = None) -> str:
    """`evt-{YYYYMMDDTHHMMSSZ}-{6 hex}` (Req. 9.9)."""
    return f"evt-{compact_ts(dt)}-{secrets.token_hex(3)}"


def next_version_label(label: str | None) -> str:
    """Etiqueta siguiente: None -> v1, vN -> v(N+1) (Req. 3.4)."""
    if not label:
        return "v1"
    try:
        return f"v{int(label.lstrip('vV')) + 1}"
    except ValueError:
        return "v2"


# ---------------------------------------------------------------------------
# Entidades persistidas
# ---------------------------------------------------------------------------


class TeamProfile(BaseModel):
    model_config = ConfigDict(extra="allow")
    company_role: str = ""
    critical_focus: list[str] = Field(default_factory=list)
    target_deadline: str | None = None
    owner_email: str = ""


class ChecklistItem(BaseModel):
    item_label: str
    priority: str = "MEDIUM"
    source_url: str = ""
    event_id: str | None = None
    action_id: str | None = None
    created_at: str = Field(default_factory=iso_now)


class WatchSource(BaseModel):
    source_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    name: str
    agency: str
    domain: str
    source_url: str
    connector_type: ConnectorType
    team_profile: TeamProfile = Field(default_factory=TeamProfile)
    last_sha256: str | None = None
    latest_version_label: str | None = None
    latest_version_ts: str | None = None
    latest_critical_event_id: str | None = None
    current_status: SourceStatus = "OK"
    reference_url: str | None = None  # página oficial para el usuario (Req. 26.1)
    last_manual_check_at: str | None = None  # límite de revisión manual (Req. 32.4)
    noise_discarded_count: int = 0
    last_checked_at: str | None = None
    checklist: list[ChecklistItem] = Field(default_factory=list)
    demo_cursor: int = 0


class Version(BaseModel):
    source_id: str
    version_ts: str = Field(pattern=r"^\d{8}T\d{6}Z$")
    version_label: str
    sha256: str
    s3_raw_key: str
    s3_parsed_key: str
    page_count: int
    ocr_used: bool = False
    ocr_warning: str | None = None
    pipeline_outcome: PipelineOutcome
    published_at: str | None = None  # Fecha_del_Documento YYYY-MM-DD (Req. 26.3)
    origin_url: str | None = None
    origin_note: str | None = None
    char_count: int = 0
    created_at: str = Field(default_factory=iso_now)


class ChangeRecord(BaseModel):
    clause_ref: str
    page_v1: int
    page_v2: int
    verbatim_before: str
    verbatim_after: str
    delta_type: DeltaType
    action_required: str
    citation_verified: bool = False
    verification_score: float = 0.0
    score_before: float = 0.0
    score_after: float = 0.0
    numeric_mismatch: bool = False
    numeric_mismatch_before: bool = False
    numeric_mismatch_after: bool = False
    # Página donde el guardrail encontró cada cita, si difiere de la citada por el modelo
    # (la cita estaba en la página siguiente). None = la página citada (Req. 8.12).
    verified_page_v1: int | None = None
    verified_page_v2: int | None = None


class ActionPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    subject: str | None = None
    body: str | None = None
    title: str | None = None
    due_date: str | None = None
    item_label: str | None = None


class ProposedAction(BaseModel):
    action_id: str
    type: ActionType
    target_role: str
    payload: ActionPayload = Field(default_factory=ActionPayload)
    status: ActionStatus = "PENDING_APPROVAL"
    dispatched_at: str | None = None
    dismissed_at: str | None = None
    due_date_past: bool = False
    artifact_key: str | None = None
    external_id: str | None = None


TraceStatus = Literal["passed", "stopped", "failed", "warning", "skipped"]


class TraceStep(BaseModel):
    """Un paso del Recorrido con su duración medida (Req. 40.1)."""

    step: str
    status: TraceStatus = "skipped"
    service: str | None = None
    ms: int | None = None
    detail: str | None = None


class HumanReview(BaseModel):
    """Decisión de una persona que reclasifica un Evento (no es resultado del modelo).

    El análisis original del modelo (`summary_title`, `business_impact`, `changes`)
    se conserva en el Evento para consulta. Las Acciones_Propuestas del modelo se
    descartan y `discarded_actions` dice cuántas eran.
    """

    decision: Literal["NOISE"]
    reason: str = Field(min_length=1, max_length=600)
    reviewed_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    original_event_type: EventType = "CRITICAL"
    original_severity: Severity = "NONE"
    discarded_actions: int = 0


NoticeStatus = Literal["PENDING", "SENDING", "SENT", "FAILED", "SKIPPED"]


class Notification(BaseModel):
    """Estado_del_Aviso por correo de un Evento crítico detectado en vivo (Req. 41.8)."""

    status: NoticeStatus = "PENDING"
    attempts: int = 0  # intentos fallidos
    recipient: str | None = None
    claimed_at: str | None = None  # cuándo un proceso lo tomó (SENDING)
    sent_at: str | None = None
    message_id: str | None = None
    artifact_key: str | None = None
    reason: str | None = None  # NO_RECIPIENT | DAILY_CAP | texto corto del error


class Event(BaseModel):
    source_id: str
    event_id: str
    event_type: EventType
    created_at: str = Field(default_factory=iso_now)
    v1_ts: str
    v2_ts: str
    v1_label: str | None = None
    v2_label: str | None = None
    s3_diff_key: str | None = None
    token_reduction_pct: float = 0.0
    is_substantive_change: bool = False
    noise_reason: str | None = None
    severity: Severity = "NONE"
    risk_category: RiskCategory | None = None
    summary_title: str = ""
    business_impact: str = ""
    changes: list[ChangeRecord] = Field(default_factory=list)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    stage_stopped: str
    latency_ms: int = 0
    hunks_truncated: bool = False
    analysis_cached: bool = False
    ingest_mode: IngestMode = "LIVE"  # Req. 30.4
    reflow_hunks_dropped: int = 0  # Req. 29.2
    hunks_sent: int = 0  # Req. 36.5
    hunks_total: int = 0
    published_at_v2: str | None = None  # Fecha_del_Documento de la Versión nueva
    occurred_at: str | None = None  # orden de la actividad (Req. 33.3)
    trace: list[TraceStep] | None = None  # Recorrido (Req. 40.4); None en Eventos anteriores
    human_review: HumanReview | None = None  # Req. 30.10: reclasificado por una persona
    notification: Notification | None = None  # Req. 41.8; None en importados y Eventos anteriores

    def has_pending_actions(self) -> bool:
        return any(a.status == "PENDING_APPROVAL" for a in self.proposed_actions)


# ---------------------------------------------------------------------------
# Payload editable desde la UI (Req. 14.10, 19.6)
# ---------------------------------------------------------------------------


class EditedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=5000)
    title: str | None = Field(default=None, max_length=200)
    due_date: str | None = Field(default=None, max_length=40)
    item_label: str | None = Field(default=None, max_length=300)


class DispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edited_payload: EditedPayload | None = None


# ---------------------------------------------------------------------------
# Tool Schema de Bedrock (contrato 02, sección 4)
# ---------------------------------------------------------------------------


CheckTrigger = Literal["MANUAL", "SCHEDULED"]
CHECK_RUN_TTL_DAYS = 90


class CheckResult(BaseModel):
    source_id: str
    outcome: str
    stage_stopped: str | None = None
    event_id: str | None = None
    message: str | None = None


class CheckRun(BaseModel):
    """Revision: una pasada de vigilancia manual o programada (Req. 32)."""

    run_id: str = Field(default_factory=lambda: f"run-{compact_ts()}-{secrets.token_hex(3)}")
    started_at: str = Field(default_factory=lambda: utcnow().strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
    trigger: CheckTrigger
    results: list[CheckResult] = Field(default_factory=list)


class ToolChange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    clause_ref: str
    page_v1: int
    page_v2: int
    verbatim_before: str
    verbatim_after: str
    delta_type: DeltaType
    action_required: str


class ToolAction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action_id: str
    type: ActionType
    target_role: str
    payload: ActionPayload = Field(default_factory=ActionPayload)


class ToolAnalysis(BaseModel):
    """Respuesta validada de `record_compliance_analysis`."""

    model_config = ConfigDict(extra="ignore")
    is_substantive_change: bool
    noise_reason: str | None = None
    severity: Severity
    risk_category: RiskCategory | None = None
    summary_title: str
    business_impact: str
    changes: list[ToolChange]
    proposed_actions: list[ToolAction] = Field(max_length=3)


TOOL_NAME = "record_compliance_analysis"

TOOL_SPEC: dict[str, Any] = {
    "toolSpec": {
        "name": TOOL_NAME,
        "description": (
            "Registra el analisis de impacto normativo comparando bloques modificados "
            "entre v1 y v2 de un documento oficial."
        ),
        "inputSchema": {
            "json": {
                "type": "object",
                "required": [
                    "is_substantive_change",
                    "severity",
                    "summary_title",
                    "business_impact",
                    "changes",
                    "proposed_actions",
                ],
                "properties": {
                    "is_substantive_change": {
                        "type": "boolean",
                        "description": (
                            "True solo si el cambio altera obligaciones, plazos, montos, garantias, "
                            "requisitos tecnicos, aranceles o criterios de admisibilidad."
                        ),
                    },
                    "noise_reason": {
                        "type": ["string", "null"],
                        "description": (
                            "Explicacion breve si is_substantive_change es false "
                            "(ej. correccion ortografica o cambio de pie de pagina)."
                        ),
                    },
                    "severity": {"type": "string", "enum": ["NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                    "risk_category": {
                        "type": "string",
                        "enum": [
                            "PLAZOS",
                            "GARANTIA_Y_MULTAS",
                            "REQUISITO_TECNICO",
                            "ARANCEL_O_CERTIFICADO",
                            "EVALUACION",
                            "OTRO",
                        ],
                    },
                    "summary_title": {
                        "type": "string",
                        "description": "Titulo ejecutivo de maximo 120 caracteres enfocado en la consecuencia practica.",
                    },
                    "business_impact": {
                        "type": "string",
                        "description": (
                            "Explicacion directa de que multa, descalificacion o retencion ocurre "
                            "si el equipo no actua."
                        ),
                    },
                    "changes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": [
                                "clause_ref",
                                "page_v1",
                                "page_v2",
                                "verbatim_before",
                                "verbatim_after",
                                "delta_type",
                                "action_required",
                            ],
                            "properties": {
                                "clause_ref": {"type": "string"},
                                "page_v1": {"type": "integer"},
                                "page_v2": {"type": "integer"},
                                "verbatim_before": {"type": "string"},
                                "verbatim_after": {"type": "string"},
                                "delta_type": {
                                    "type": "string",
                                    "enum": [
                                        "THRESHOLD_INCREASED",
                                        "DEADLINE_SHORTENED",
                                        "NEW_REQUIREMENT_ADDED",
                                        "REQUIREMENT_REMOVED",
                                        "PENALTY_MODIFIED",
                                        "OTHER_OPERATIONAL",
                                    ],
                                },
                                "action_required": {"type": "string"},
                            },
                        },
                    },
                    "proposed_actions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["action_id", "type", "target_role", "payload"],
                            "properties": {
                                "action_id": {"type": "string"},
                                "type": {
                                    "type": "string",
                                    "enum": ["DRAFT_EMAIL", "CREATE_DEADLINE_EVENT", "UPDATE_CHECKLIST"],
                                },
                                "target_role": {"type": "string"},
                                "payload": {
                                    "type": "object",
                                    "properties": {
                                        "subject": {"type": "string"},
                                        "body": {"type": "string"},
                                        "title": {"type": "string"},
                                        "due_date": {"type": "string"},
                                        "item_label": {"type": "string"},
                                    },
                                },
                            },
                        },
                    },
                },
            }
        },
    }
}
