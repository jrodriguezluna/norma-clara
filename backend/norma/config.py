"""Configuración leída desde variables de entorno (Req. 7.4, 18.2, 19.8)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_ID = "us.anthropic.claude-sonnet-4-6"
DEPLOYMENT_PROFILES = ("demo", "produccion")


def _default_samples_dir() -> str:
    # En Lambda las muestras se empaquetan junto al código (/var/task/samples).
    packaged = Path(__file__).resolve().parents[1] / "samples"
    if packaged.is_dir():
        return str(packaged)
    return str(REPO_ROOT / "samples")


@dataclass(frozen=True)
class Settings:
    app_mode: str = "local"
    bedrock_mode: str = "mock"
    bedrock_model_id: str = DEFAULT_MODEL_ID
    aws_region: str = "us-east-1"
    local_data_dir: str = str(REPO_ROOT / "local_data")
    samples_dir: str = field(default_factory=_default_samples_dir)
    public_api_url: str = "http://localhost:8000"
    bucket_name: str = ""
    table_sources: str = "WatchSources"
    table_versions: str = "DocumentVersions"
    table_events: str = "ComplianceEvents"
    table_check_runs: str = "CheckRuns"
    daily_email_cap: int = 20
    daily_notice_cap: int = 10  # Avisos por correo al día, aparte de daily_email_cap (Req. 41.12)
    app_url: str = ""  # URL del frontend para el enlace del Aviso, sin "/" final (Req. 41.3)
    ses_sender: str = ""
    scheduler_role_arn: str = ""
    schedule_group: str = "norma-clara"
    allowed_origins: tuple[str, ...] = ("http://localhost:5173",)
    manual_budget_s: float = 25.0
    scheduled_budget_s: float = 120.0
    backfill_budget_s: float = 600.0
    demo_reset_cooldown_s: int = 60
    manual_check_cooldown_s: int = 60
    deployment_profile: str = "demo"

    @property
    def is_demo(self) -> bool:
        return self.deployment_profile == "demo"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        profile = (env("DEPLOYMENT_PROFILE") or "demo").strip().lower()
        if profile not in DEPLOYMENT_PROFILES:
            raise ValueError(
                f"DEPLOYMENT_PROFILE inválido: {profile!r}. Valores permitidos: {', '.join(DEPLOYMENT_PROFILES)}"
            )
        origins = tuple(
            o.strip()
            for o in env("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
            if o.strip()
        )
        return cls(
            app_mode=env("APP_MODE", "local").lower(),
            bedrock_mode=env("BEDROCK_MODE", "mock").lower(),
            bedrock_model_id=env("BEDROCK_MODEL_ID") or DEFAULT_MODEL_ID,
            aws_region=env("AWS_REGION") or env("AWS_DEFAULT_REGION") or "us-east-1",
            local_data_dir=env("LOCAL_DATA_DIR") or str(REPO_ROOT / "local_data"),
            samples_dir=env("SAMPLES_DIR") or _default_samples_dir(),
            public_api_url=(env("PUBLIC_API_URL") or "http://localhost:8000").rstrip("/"),
            bucket_name=env("BUCKET_NAME", ""),
            table_sources=env("TABLE_SOURCES", "WatchSources"),
            table_versions=env("TABLE_VERSIONS", "DocumentVersions"),
            table_events=env("TABLE_EVENTS", "ComplianceEvents"),
            table_check_runs=env("TABLE_CHECK_RUNS", "CheckRuns"),
            daily_email_cap=int(env("DAILY_EMAIL_CAP", "20")),
            daily_notice_cap=int(env("DAILY_NOTICE_CAP") or "10"),
            app_url=(env("APP_URL") or "").strip().rstrip("/"),
            ses_sender=env("SES_SENDER", ""),
            scheduler_role_arn=env("SCHEDULER_ROLE_ARN", ""),
            schedule_group=env("SCHEDULE_GROUP", "norma-clara"),
            allowed_origins=origins,
            manual_budget_s=float(env("MANUAL_BUDGET_S", "25")),
            scheduled_budget_s=float(env("SCHEDULED_BUDGET_S", "120")),
            backfill_budget_s=float(env("BACKFILL_BUDGET_S", "600")),
            demo_reset_cooldown_s=int(env("DEMO_RESET_COOLDOWN_S", "60")),
            manual_check_cooldown_s=int(env("MANUAL_CHECK_COOLDOWN_S", "60")),
            deployment_profile=profile,
        )


def build_container(settings: Settings | None = None, **overrides):
    """Atajo a `norma.container.build_container` (import diferido para evitar ciclos)."""
    from .container import build_container as _build

    return _build(settings, **overrides)
