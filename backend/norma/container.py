"""Composición de dependencias según APP_MODE y BEDROCK_MODE (Req. 18.2, 18.6)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings
from .connectors import ConnectorRegistry
from .connectors.bcn import BcnConnector
from .connectors.demo_connector import DemoConnector
from .connectors.http_connector import HttpConnector
from .connectors.manual import ManualConnector
from .core.pipeline import Pipeline
from .ports import ActionAdapter, Notifier, ObjectStore, OcrProvider, Repository


@dataclass
class Container:
    settings: Settings
    repo: Repository
    store: ObjectStore
    ocr: OcrProvider
    analyzer: Any
    connectors: ConnectorRegistry
    pipeline: Pipeline
    adapter: ActionAdapter
    dispatcher: Any
    notifier: Notifier | None = None


def build_analyzer(settings: Settings, store: ObjectStore) -> Any:
    from .analysis.cached import CachedAnalyzer

    if settings.bedrock_mode == "aws":
        from .analysis.bedrock_client import BedrockAnalyzer

        inner = BedrockAnalyzer(settings.bedrock_model_id, region=settings.aws_region)
        return CachedAnalyzer(inner, store, settings.bedrock_model_id)
    if settings.bedrock_mode == "mock":
        from .analysis.mock_client import MockAnalyzer

        # Modo mock: usa la cache si existe (Req. 31.4) y nunca guarda la respuesta fija.
        return CachedAnalyzer(MockAnalyzer(), store, settings.bedrock_model_id, write=False)
    raise ValueError(f"BEDROCK_MODE no soportado: {settings.bedrock_mode}")


def compute_label() -> str:
    """Entorno de cómputo del Recorrido: "AWS Lambda" solo si de verdad corre en Lambda (Req. 40.3)."""
    return "AWS Lambda" if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") else "Equipo local"


def build_container(settings: Settings | None = None, **overrides: Any) -> Container:
    settings = settings or Settings.from_env()

    if settings.app_mode == "local":
        from .adapters.local.actions import LocalActionAdapter
        from .adapters.local.object_store import LocalObjectStore
        from .adapters.local.ocr import StubOcr
        from .adapters.local.sqlite_repo import SqliteRepository

        data_dir = Path(settings.local_data_dir)
        store = overrides.get("store") or LocalObjectStore(data_dir / "s3", settings.public_api_url)
        repo = overrides.get("repo") or SqliteRepository(data_dir / "state.db")
        ocr = overrides.get("ocr") or StubOcr()
        adapter = overrides.get("adapter") or LocalActionAdapter(store, repo, settings.ses_sender)
        from .adapters.local.notifier import LocalNotifier

        notifier = overrides.get("notifier") or LocalNotifier(store, settings.ses_sender)
    elif settings.app_mode == "aws":
        from .adapters.aws.actions import AwsActionAdapter
        from .adapters.aws.dynamo_repo import DynamoRepository
        from .adapters.aws.s3_store import S3ObjectStore
        from .adapters.aws.textract_ocr import TextractOcr

        store = overrides.get("store") or S3ObjectStore(settings.bucket_name, region=settings.aws_region)
        repo = overrides.get("repo") or DynamoRepository(
            settings.table_sources,
            settings.table_versions,
            settings.table_events,
            region=settings.aws_region,
            check_runs_table=settings.table_check_runs,
        )
        ocr = overrides.get("ocr") or TextractOcr(region=settings.aws_region)
        adapter = overrides.get("adapter") or AwsActionAdapter(
            store=store,
            repo=repo,
            sender=settings.ses_sender,
            scheduler_role_arn=settings.scheduler_role_arn,
            schedule_group=settings.schedule_group,
            region=settings.aws_region,
        )
        from .adapters.aws.notifier import SesNotifier

        notifier = overrides.get("notifier") or SesNotifier(store, settings.ses_sender, region=settings.aws_region)
    else:
        raise ValueError(f"APP_MODE no soportado: {settings.app_mode}")

    analyzer = overrides.get("analyzer") or build_analyzer(settings, store)
    connectors = overrides.get("connectors") or ConnectorRegistry(
        http=HttpConnector(),
        demo=DemoConnector(settings.samples_dir, repo),
        manual=ManualConnector(store),
        bcn=BcnConnector(repo, store),
    )
    pipeline = Pipeline(
        repo=repo,
        store=store,
        connectors=connectors,
        analyzer=analyzer,
        ocr=ocr,
        manual_budget_s=settings.manual_budget_s,
        scheduled_budget_s=settings.scheduled_budget_s,
        backfill_budget_s=settings.backfill_budget_s,
        compute_label=overrides.get("compute_label") or compute_label(),
        notifier=notifier,
        app_url=settings.app_url,
        notice_cap=settings.daily_notice_cap,
    )
    from .actions.dispatcher import ActionDispatcher

    dispatcher = ActionDispatcher(repo, adapter, daily_email_cap=settings.daily_email_cap)
    return Container(settings, repo, store, ocr, analyzer, connectors, pipeline, adapter, dispatcher, notifier)
