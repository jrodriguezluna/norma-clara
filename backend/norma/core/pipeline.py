"""Pipeline_de_Vigilancia: Embudo_Anti_Ruido de cuatro etapas (Req. 3, 6-10)."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable

from ..analysis.base import (
    MIN_RETRY_BUDGET_S,
    AnalysisError,
    AnalysisRequest,
    Analyzer,
    due_date_is_past,
)
from ..models import (
    ChangeRecord,
    Event,
    HumanReview,
    Notification,
    Outcome,
    ProposedAction,
    Stage,
    ToolAnalysis,
    TraceStep,
    Version,
    WatchSource,
    compact_ts,
    iso_now,
    new_event_id,
    next_version_label,
    utcnow,
)
from ..ports import ConnectorError, FetchResult, Notifier, ObjectStore, OcrProvider, Repository
from . import citation_guardrail as guardrail
from . import notice as notice_rules
from .deadline import BACKFILL_BUDGET_S, MANUAL_BUDGET_S, SCHEDULED_BUDGET_S, Deadline
from .diff_engine import (
    diff,
    diff_key,
    drop_reflow,
    hunk_char_limit,
    hunks_to_json,
    token_reduction_pct,
    truncate_hunks,
)
from .extractor import Extraction, extract, parsed_key, raw_key
from .normalizer import comparable_paragraphs, full_text, page_texts
from .trace import Trace, services

log = logging.getLogger("norma.pipeline")

STRUCTURAL_NOISE_REASON = (
    "Solo cambiaron elementos estructurales (encabezados, pies de página, paginación o metadatos); "
    "el texto comparable es idéntico."
)
REFLOW_NOISE_REASON = "Solo cambió la paginación o el corte de párrafos."
REJECTED_EMPTY = "El documento obtenido no tiene texto legible; se mantiene la versión anterior."
REJECTED_SHRUNK = (
    "El documento obtenido tiene menos del 20% del texto de la versión anterior "
    "(descarga vacía o truncada); se mantiene la versión anterior."
)
MIN_TEXT_RATIO = 0.2
INGEST_MODES = {"manual": "LIVE", "scheduled": "SCHEDULED", "backfill": "BACKFILL"}
STAGE_KEYS = ("hash", "diff", "semantic", "guardrail")
DEFAULT_COMPUTE_LABEL = "Equipo local"
CACHE_LABEL = "Caché de análisis"


def _label(obj: Any, default: str) -> str:
    return getattr(obj, "service_label", None) or default


def fetch_label(connector: Any, source: WatchSource) -> str:
    label_for = getattr(connector, "label_for", None)
    return label_for(source) if callable(label_for) else _label(connector, "Portal oficial")


def reject_document(new_chars: int, base_chars: int) -> bool:
    """Una Versión con menos del 20% del texto de la base es una falla de obtención (Req. 28.2)."""
    return base_chars > 0 and new_chars < MIN_TEXT_RATIO * base_chars


def char_count(extraction: Extraction) -> int:
    return sum(len(t.strip()) for t in extraction.texts)


def _apply_human_review(event: Event, review: HumanReview, discarded: int) -> None:
    """Reclasifica como ruido por decisión humana, conservando el análisis del modelo (Req. 30.10).

    El Evento deja de ser crítico: no crea acciones propuestas ni cambia la fuente
    a `CRITICAL_CHANGE`. `summary_title`, `business_impact` y `changes` siguen siendo
    lo que dijo el modelo y la interfaz los muestra marcados como tal.
    """
    event.human_review = review.model_copy(
        update={
            "original_event_type": event.event_type,
            "original_severity": event.severity,
            "discarded_actions": discarded,
        }
    )
    event.event_type = "NOISE"
    event.severity = "NONE"
    event.proposed_actions = []
    event.noise_reason = f"Reclasificado como ruido en revisión humana: {review.reason}"


def occurred_at(ingest_mode: str, published_at: str | None, created_at: str) -> str:
    """Momento que ordena la actividad: Fecha_del_Documento en el historial importado (Req. 33.3)."""
    if ingest_mode == "BACKFILL" and published_at:
        return f"{published_at}T00:00:00Z"
    return created_at
_ACTION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class SourceNotFound(Exception):
    pass


@dataclass
class CycleResult:
    source_id: str
    outcome: str
    stage_stopped: str | None
    event_id: str | None = None
    token_reduction_pct: float | None = None
    latency_ms: int = 0
    analysis_cached: bool = False
    ocr_used: bool = False
    version_label: str | None = None
    message: str | None = None
    stages: list[dict[str, Any]] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)  # Recorrido (Req. 40.4)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class _Stages:
    def __init__(self) -> None:
        self.items = {k: {"stage": k, "status": "skipped", "detail": None} for k in STAGE_KEYS}

    def set(self, key: str, status: str, detail: str | None = None) -> None:
        self.items[key].update(status=status, detail=detail)

    def as_list(self) -> list[dict[str, Any]]:
        return [self.items[k] for k in STAGE_KEYS]


class Pipeline:
    def __init__(
        self,
        repo: Repository,
        store: ObjectStore,
        connectors: Any,
        analyzer: Analyzer,
        ocr: OcrProvider | None = None,
        manual_budget_s: float = MANUAL_BUDGET_S,
        scheduled_budget_s: float = SCHEDULED_BUDGET_S,
        backfill_budget_s: float = BACKFILL_BUDGET_S,
        extractor: Callable[..., Extraction] = extract,
        today: Callable[[], date] = lambda: utcnow().date(),
        compute_label: str = DEFAULT_COMPUTE_LABEL,
        clock: Callable[[], float] | None = None,
        notifier: Notifier | None = None,
        app_url: str = "",
        notice_cap: int = 10,
    ) -> None:
        self.repo = repo
        self.store = store
        self.connectors = connectors
        self.analyzer = analyzer
        self.ocr = ocr
        self.manual_budget_s = manual_budget_s
        self.scheduled_budget_s = scheduled_budget_s
        self.backfill_budget_s = backfill_budget_s
        self.extractor = extractor
        self.today = today
        self.compute_label = compute_label  # "AWS Lambda" solo si corre en Lambda (Req. 40.3)
        self.clock = clock
        self.notifier = notifier  # Aviso por correo (Req. 41); None = sin Avisos
        self.app_url = app_url
        self.notice_cap = notice_cap

    def _deadline(self, budget: float) -> Deadline:
        return Deadline(budget, self.clock) if self.clock else Deadline(budget)

    # ----------------------------------------------------------------- helpers
    def _unique_ts(self, source_id: str) -> str:
        dt = utcnow()
        while True:
            ts = compact_ts(dt)
            if self.repo.get_version(source_id, ts) is None and not self.store.exists(raw_key(source_id, ts)):
                return ts
            dt += timedelta(seconds=1)

    def _store_version(
        self,
        source: WatchSource,
        fetched: FetchResult,
        sha: str,
        label: str,
        outcome: str,
        extraction: Extraction,
    ) -> Version:
        ts = self._unique_ts(source.source_id)
        rkey, pkey = raw_key(source.source_id, ts), parsed_key(source.source_id, ts)
        self.store.put(rkey, fetched.pdf, "application/pdf")
        self.store.put(pkey, extraction.to_json(), "application/json")
        version = Version(
            source_id=source.source_id,
            version_ts=ts,
            version_label=label,
            sha256=sha,
            s3_raw_key=rkey,
            s3_parsed_key=pkey,
            page_count=extraction.page_count,
            ocr_used=extraction.ocr_used,
            ocr_warning=extraction.ocr_warning,
            pipeline_outcome=outcome,
            published_at=fetched.published_at,
            origin_url=fetched.origin_url,
            origin_note=fetched.origin_note,
            char_count=char_count(extraction),
        )
        self.repo.put_version(version)
        return version

    def _load_extraction(self, version: Version) -> Extraction:
        return Extraction.from_json(self.store.get(version.s3_parsed_key))

    def _log(self, result: CycleResult) -> None:
        log.info(
            json.dumps(
                {
                    "msg": "pipeline_cycle",
                    "source_id": result.source_id,
                    "stage_stopped": result.stage_stopped,
                    "outcome": result.outcome,
                    "ocr_used": result.ocr_used,
                    "token_reduction_pct": result.token_reduction_pct,
                    "latency_ms": result.latency_ms,
                    "analysis_cached": result.analysis_cached,
                },
                ensure_ascii=False,
            )
        )

    def _finish(self, result: CycleResult, deadline: Deadline, stages: _Stages, trace: Trace) -> CycleResult:
        result.latency_ms = deadline.elapsed_ms()
        result.stages = stages.as_list()
        result.trace = trace.as_list()
        self._log(result)
        return result

    # --------------------------------------------------------------------- run
    def _rejected(
        self, source_id: str, reason: str, deadline: Deadline, stages: _Stages, trace: Trace, extraction: Extraction
    ) -> CycleResult:
        stages.set("diff", "failed", reason)
        return self._finish(
            CycleResult(
                source_id,
                Outcome.DOCUMENT_REJECTED.value,
                Stage.STAGE_1_DIFF.value,
                ocr_used=extraction.ocr_used,
                message=reason,
            ),
            deadline,
            stages,
            trace,
        )

    def run(
        self,
        source_id: str,
        mode: str = "manual",
        advance: bool = True,
        fetched: FetchResult | None = None,
        review: HumanReview | None = None,
    ) -> CycleResult:
        """Ejecuta un ciclo. `mode` ∈ manual | scheduled | backfill.

        `fetched` permite que la Carga_Historica entregue el PDF y su procedencia
        sin pasar por el conector (Req. 30.3).
        """
        if mode not in INGEST_MODES:
            raise ValueError(f"mode inválido: {mode}")
        budget = {
            "manual": self.manual_budget_s,
            "scheduled": self.scheduled_budget_s,
            "backfill": self.backfill_budget_s,
        }[mode]
        deadline = self._deadline(budget)
        stages = _Stages()
        trace = Trace(deadline.clock)
        cpu = self.compute_label
        store_l = _label(self.store, "Almacenamiento")
        source = self.repo.get_source(source_id)
        if source is None:
            raise SourceNotFound(source_id)
        expected_sha = source.last_sha256

        # Etapa 0: obtener bytes y comparar hash ---------------------------------
        if fetched is None:
            try:
                with trace.step("fetch", cpu) as s:
                    connector = self.connectors.for_source(source)
                    portal = fetch_label(connector, source)
                    s.service = services(portal, cpu)
                    fetched = connector.fetch(source, advance=advance)
                    if fetched.reused:
                        s.set("passed", "Sin vigencia nueva: se usa la copia guardada, sin descargar",
                              services(portal, store_l, cpu))
                    else:
                        s.detail = f"PDF obtenido de {portal}"
            except ConnectorError as exc:
                trace.set_detail("fetch", "failed", f"No se pudo obtener el PDF: {exc}")
                stages.set("hash", "failed", f"No se pudo obtener el PDF: {exc}")
                return self._finish(
                    CycleResult(source_id, Outcome.FETCH_FAILED.value, None, message=str(exc)),
                    deadline, stages, trace,
                )
        else:
            note = "Descargado por la Carga_Historica" if mode == "backfill" else "PDF entregado al pipeline"
            trace.mark("fetch", "passed", None, note)

        with trace.step("hash", cpu) as s:
            sha = hashlib.sha256(fetched.pdf).hexdigest()
            if sha == expected_sha:
                s.set("stopped", "Huella SHA-256 idéntica a la versión base: sin cambios")
            elif expected_sha is None:
                s.detail = "Primera versión: no hay con qué comparar"
            else:
                s.detail = "Huella SHA-256 distinta: hay que comparar el texto"

        if sha == expected_sha:
            with trace.step("save", _label(self.repo, "Base de datos")) as s:
                self.repo.set_source_fields(source_id, {"last_checked_at": iso_now()})
                s.detail = "Se registra la hora de la revisión"
            stages.set("hash", "stopped", "SHA-256 idéntico: sin cambios")
            return self._finish(
                CycleResult(
                    source_id,
                    Outcome.NO_CHANGE.value,
                    Stage.STAGE_0_HASH.value,
                    token_reduction_pct=100.0,
                    version_label=source.latest_version_label,
                ),
                deadline,
                stages,
                trace,
            )

        base = self.repo.get_version(source_id, source.latest_version_ts) if source.latest_version_ts else None
        if expected_sha is None or base is None:
            return self._initial_snapshot(source, fetched, sha, expected_sha, deadline, stages, trace)

        stages.set("hash", "passed", "SHA-256 distinto: se compara contra la versión base")
        rejected = False
        with trace.step("extract", services("PyMuPDF", cpu, store_l)) as s:
            base_extraction = self._load_extraction(base)
            pending = self.repo.find_pending_version(source_id, sha)
            if pending is not None:
                extraction = self._load_extraction(pending)
                s.set("passed", "Texto reutilizado de la versión pendiente de análisis", services(store_l, cpu))
            else:
                extraction = self.extractor(fetched.pdf, self.ocr)
                if extraction.ocr_used:
                    s.service = services("PyMuPDF", _label(self.ocr, "OCR"), cpu, store_l)
                base_chars = base.char_count or char_count(base_extraction)
                rejected = reject_document(char_count(extraction), base_chars)
                if rejected:
                    s.set("failed", REJECTED_SHRUNK)
                else:
                    s.detail = f"{extraction.page_count} páginas, {char_count(extraction)} caracteres"
        if rejected:
            return self._rejected(source_id, REJECTED_SHRUNK, deadline, stages, trace, extraction)
        if pending is not None:
            version = pending
        else:
            with trace.step("store", services(store_l, _label(self.repo, "Base de datos"))) as s:
                version = self._store_version(
                    source, fetched, sha, next_version_label(base.version_label), "ANALYSIS_FAILED", extraction
                )
                s.detail = f"PDF y texto guardados como {version.version_label}"

        # Etapa 1: diff determinístico -------------------------------------------
        with trace.step("diff", services(cpu, store_l)) as s:
            p1 = comparable_paragraphs(base_extraction.texts)
            p2 = comparable_paragraphs(extraction.texts)
            all_hunks = diff(p1, p2)
            hunks, reflow_dropped = drop_reflow(all_hunks)
            sent, truncated = truncate_hunks(hunks, hunk_char_limit(mode))
            total_chars = sum(len(p.text) for p in p2)
            reduction = token_reduction_pct(sum(h.chars for h in sent), total_chars)
            dkey = diff_key(source_id, base.version_ts, version.version_ts)
            self.store.put(dkey, hunks_to_json(hunks, truncated, reduction), "application/json")
            if not hunks:
                s.set("stopped", "Solo cambió el formato o la paginación: 0 alertas")
            else:
                s.detail = f"{len(hunks)} bloque(s) con cambios de texto" + (
                    f", {reflow_dropped} solo de paginación descartado(s)" if reflow_dropped else ""
                )
        ingest_mode = INGEST_MODES[mode]
        created = iso_now()

        common = dict(
            source_id=source_id,
            v1_ts=base.version_ts,
            v2_ts=version.version_ts,
            v1_label=base.version_label,
            v2_label=version.version_label,
            s3_diff_key=dkey,
            token_reduction_pct=reduction,
            hunks_truncated=truncated,
            reflow_hunks_dropped=reflow_dropped,
            hunks_sent=len(sent),
            hunks_total=len(hunks),
            ingest_mode=ingest_mode,
            published_at_v2=version.published_at,
            created_at=created,
            occurred_at=occurred_at(ingest_mode, version.published_at, created),
        )

        if not hunks:
            stages.set("diff", "stopped", "Cosmético descartado — 0 alertas")
            event = Event(
                event_id=new_event_id(),
                event_type="NOISE",
                is_substantive_change=False,
                noise_reason=REFLOW_NOISE_REASON if reflow_dropped else STRUCTURAL_NOISE_REASON,
                severity="NONE",
                summary_title="Cambio estructural descartado",
                stage_stopped=Stage.STAGE_1_DIFF.value,
                **common,
            )
            return self._commit(source, expected_sha, sha, version, extraction, event, deadline, stages, trace)

        stages.set(
            "diff",
            "passed",
            f"{len(hunks)} bloque(s) modificado(s)"
            + (f", {reflow_dropped} solo de paginación descartado(s)" if reflow_dropped else ""),
        )

        # Etapa 2: análisis semántico ------------------------------------------------
        req = AnalysisRequest(
            source=source,
            v1_label=base.version_label,
            v2_label=version.version_label,
            v1_page_count=base.page_count,
            v2_page_count=version.page_count,
            hunks=sent,
            sha_v1=base.sha256,
            sha_v2=sha,
            mode=mode,
        )
        analysis_error: AnalysisError | None = None
        with trace.step("semantic", "") as s:
            try:
                result = self.analyzer.analyze(req, deadline)
            except AnalysisError as exc:
                analysis_error = exc
                s.set("failed", "Análisis pendiente, se reintentará en el próximo ciclo")
            else:
                if result.cached:
                    s.service = services(CACHE_LABEL, store_l)
                    note = "Se reutilizó el análisis en caché; no se consultó al modelo en esta revisión."
                else:
                    s.service = _label(self.analyzer, "Analizador")
                    # La conversación viene de la respuesta de Converse, no de la configuración del analizador.
                    note = (
                        f"Respuesta del modelo registrada: {len(sent)} de {len(hunks)} bloques enviados "
                        f"(reducción estimada de tokens: {reduction}%)."
                        if result.conversation
                        else "Resultado del analizador sin respuesta registrada de un modelo externo."
                    )
                if result.analysis.is_substantive_change:
                    s.detail = note
                else:
                    s.set("stopped", f"Cambio clasificado como cosmético: 0 alertas. {note}")
        if analysis_error is not None:
            exc = analysis_error
            log.warning("Análisis fallido para %s: %s", source_id, exc)
            with trace.step("save", _label(self.repo, "Base de datos")) as s:
                self.repo.update_version_outcome(source_id, version.version_ts, "ANALYSIS_FAILED")
                s.detail = "Versión guardada como pendiente de análisis"
            stages.set("semantic", "failed", "Análisis pendiente, se reintentará en el próximo ciclo")
            return self._finish(
                CycleResult(
                    source_id,
                    Outcome.ANALYSIS_FAILED.value,
                    Stage.STAGE_2_SEMANTIC.value,
                    token_reduction_pct=reduction,
                    ocr_used=extraction.ocr_used,
                    version_label=version.version_label,
                    message=str(exc),
                ),
                deadline,
                stages,
                trace,
            )

        analysis = result.analysis
        if not analysis.is_substantive_change:
            stages.set("semantic", "stopped", "Cosmético descartado — 0 alertas")
            event = Event(
                event_id=new_event_id(),
                event_type="NOISE",
                is_substantive_change=False,
                noise_reason=analysis.noise_reason or "El modelo clasificó el cambio como no sustantivo.",
                severity="NONE",
                risk_category=analysis.risk_category,
                summary_title=analysis.summary_title,
                business_impact=analysis.business_impact,
                stage_stopped=Stage.STAGE_2_COSMETIC.value,
                analysis_cached=result.cached,
                **common,
            )
            return self._commit(source, expected_sha, sha, version, extraction, event, deadline, stages, trace)

        stages.set("semantic", "passed", f"{reduction}% menos tokens")

        # Etapa 3: guardrail de citas -----------------------------------------------
        with trace.step("guardrail", services("Verificador de citas", cpu)) as s:
            v1_pages = page_texts(p1, base.page_count)
            v2_pages = page_texts(p2, version.page_count)
            ctx = (v1_pages, v2_pages, full_text(p1), full_text(p2))
            changes, failures = self._verify(analysis, *ctx)
            retried_note = ""
            if failures and not result.cached and deadline.remaining() >= MIN_RETRY_BUDGET_S:
                try:
                    retried = self.analyzer.retry(req, result, failures, deadline)
                    if len(retried.conversation) > len(result.conversation):
                        s.service = services(s.service, _label(self.analyzer, "Analizador"))
                        retried_note = ". El modelo respondió al reintento de citas."
                    if retried.analysis.is_substantive_change:
                        result, analysis = retried, retried.analysis
                        changes, failures = self._verify(analysis, *ctx)
                except AnalysisError as exc:
                    retried_note = ". El reintento de citas falló."
                    log.warning("Reintento de citas fallido para %s: %s", source_id, exc)
            verified = sum(1 for c in changes if c.citation_verified)
            s.set(
                "passed" if not failures else "warning",
                f"{verified} de {len(changes)} citas encontradas en el PDF{retried_note}",
            )
        stages.set(
            "guardrail",
            "passed" if not failures else "warning",
            f"{verified}/{len(changes)} citas verificadas",
        )
        actions = self._actions(analysis)
        event = Event(
            event_id=new_event_id(),
            event_type="CRITICAL",
            is_substantive_change=True,
            severity=analysis.severity,
            risk_category=analysis.risk_category,
            summary_title=analysis.summary_title,  # el texto del modelo se guarda completo
            business_impact=analysis.business_impact,
            changes=changes,
            proposed_actions=actions,
            stage_stopped=Stage.STAGE_3_CRITICAL.value,
            analysis_cached=result.cached,
            **common,
        )
        if review is not None:
            _apply_human_review(event, review, len(actions))
        return self._commit(source, expected_sha, sha, version, extraction, event, deadline, stages, trace)

    # --------------------------------------------------------------- sub-pasos
    def _initial_snapshot(
        self,
        source: WatchSource,
        fetched: FetchResult,
        sha: str,
        expected_sha: str | None,
        deadline: Deadline,
        stages: _Stages,
        trace: Trace,
    ) -> CycleResult:
        cpu = self.compute_label
        with trace.step("extract", services("PyMuPDF", cpu)) as s:
            extraction = self.extractor(fetched.pdf, self.ocr)
            if extraction.ocr_used:
                s.service = services("PyMuPDF", _label(self.ocr, "OCR"), cpu)
            empty = char_count(extraction) == 0
            if empty:
                s.set("failed", REJECTED_EMPTY)
            else:
                s.detail = f"{extraction.page_count} páginas, {char_count(extraction)} caracteres"
        if empty:
            return self._rejected(source.source_id, REJECTED_EMPTY, deadline, stages, trace, extraction)
        repo_l = _label(self.repo, "Base de datos")
        with trace.step("store", services(_label(self.store, "Almacenamiento"), repo_l)) as s:
            version = self._store_version(source, fetched, sha, "v1", "INITIAL_SNAPSHOT", extraction)
            s.detail = "PDF y texto guardados como v1"
        stages.set("hash", "stopped", "Primera versión registrada como base")
        with trace.step("save", repo_l) as s:
            ok = self.repo.update_source_version(
                source.source_id, expected_sha, sha, version.version_label, version.version_ts, "OK"
            )
            if ok:
                s.detail = "v1 queda como versión base"
            else:
                s.set("failed", "Otro ciclo actualizó la fuente")
        outcome = Outcome.INITIAL_SNAPSHOT if ok else Outcome.CONCURRENT_UPDATE
        return self._finish(
            CycleResult(
                source.source_id,
                outcome.value,
                Stage.STAGE_0_HASH.value,
                ocr_used=extraction.ocr_used,
                version_label=version.version_label,
            ),
            deadline,
            stages,
            trace,
        )

    def _verify(
        self, analysis: ToolAnalysis, v1_pages: dict, v2_pages: dict, v1_full: str, v2_full: str
    ) -> tuple[list[ChangeRecord], list[dict]]:
        records: list[ChangeRecord] = []
        failures: list[dict] = []
        for ch in analysis.changes:
            data = ch.model_dump()
            v = guardrail.verify(data, v1_pages, v2_pages, v1_full, v2_full)
            records.append(
                ChangeRecord(
                    **data,
                    citation_verified=v.citation_verified,
                    verification_score=v.verification_score,
                    score_before=v.score_before,
                    score_after=v.score_after,
                    numeric_mismatch=v.numeric_mismatch,
                    numeric_mismatch_before=v.numeric_mismatch_before,
                    numeric_mismatch_after=v.numeric_mismatch_after,
                    verified_page_v1=ch.page_v1 + 1 if v.page_offset_before else None,
                    verified_page_v2=ch.page_v2 + 1 if v.page_offset_after else None,
                )
            )
            if v.score_before < guardrail.THRESHOLD:
                failures.append({"field": "verbatim_before", "quote": ch.verbatim_before, "page": ch.page_v1})
            if v.score_after < guardrail.THRESHOLD:
                failures.append({"field": "verbatim_after", "quote": ch.verbatim_after, "page": ch.page_v2})
        return records, failures

    def _actions(self, analysis: ToolAnalysis) -> list[ProposedAction]:
        today = self.today()
        out: list[ProposedAction] = []
        seen: set[str] = set()
        for i, a in enumerate(analysis.proposed_actions, start=1):
            aid = a.action_id if _ACTION_ID_RE.match(a.action_id or "") else f"act-{i}"
            if aid in seen:
                aid = f"act-{i}"
            seen.add(aid)
            out.append(
                ProposedAction(
                    action_id=aid,
                    type=a.type,
                    target_role=a.target_role,
                    payload=a.payload,
                    due_date_past=a.type == "CREATE_DEADLINE_EVENT" and due_date_is_past(a.payload.due_date, today),
                )
            )
        return out

    def _supersede_imported(self, source_id: str, new_event_id: str) -> None:
        """Un crítico nuevo reemplaza las acciones pendientes de los críticos importados anteriores.

        Solo se reemplaza lo que vino de la Carga_Historica: una alerta detectada
        en vivo nunca se oculta sola (Req. 30.5).
        """
        for e in self.repo.list_events_for_source(source_id):
            if e.event_id == new_event_id or e.event_type != "CRITICAL" or e.ingest_mode != "BACKFILL":
                continue
            for a in e.proposed_actions:
                if a.status == "PENDING_APPROVAL":
                    self.repo.transition_action(source_id, e.event_id, a.action_id, "SUPERSEDED", {})

    def _commit(
        self,
        source: WatchSource,
        expected_sha: str | None,
        sha: str,
        version: Version,
        extraction: Extraction,
        event: Event,
        deadline: Deadline,
        stages: _Stages,
        trace: Trace,
    ) -> CycleResult:
        """Orden de escritura del diseño: fuente condicionada → Evento → Versión → estado.

        El paso `save` del Recorrido mide la escritura condicionada; el Evento
        se guarda después con el Recorrido ya cerrado (Req. 40.4).
        """
        sid = source.source_id
        repo_l = _label(self.repo, "Base de datos")
        with trace.step("save", repo_l) as s:
            ok = self.repo.update_source_version(
                sid, expected_sha, sha, version.version_label, version.version_ts, None
            )
            if ok:
                s.detail = f"Escritura condicionada: {version.version_label} queda como versión base"
            else:
                s.set("failed", "Otro ciclo actualizó la fuente; no se creó el evento")
        event.latency_ms = deadline.elapsed_ms()
        event.trace = [TraceStep(**s) for s in trace.as_list()]
        if not ok:
            return self._finish(
                CycleResult(
                    sid,
                    Outcome.CONCURRENT_UPDATE.value,
                    event.stage_stopped,
                    token_reduction_pct=event.token_reduction_pct,
                    version_label=version.version_label,
                    message="Otro ciclo actualizó la fuente; no se creó el evento",
                ),
                deadline,
                stages,
                trace,
            )
        if self.notifier is not None and notice_rules.should_notify(event):
            event.notification = Notification(status="PENDING")  # mismo put_event (Req. 41.8)
        self.repo.put_event(event)
        if event.event_type == "NOISE":
            self.repo.update_version_outcome(sid, version.version_ts, "COSMETIC_DISCARDED")
            self.repo.incr_noise(sid)
            status = "NOISE_FILTERED"
            current = self.repo.get_source(sid)
            if current and current.latest_critical_event_id:
                crit = self.repo.get_event(sid, current.latest_critical_event_id)
                if crit and crit.has_pending_actions():
                    status = "CRITICAL_CHANGE"
            self.repo.set_source_fields(sid, {"current_status": status})
            outcome = Outcome.NOISE
        else:
            self.repo.update_version_outcome(sid, version.version_ts, "SUBSTANTIVE_CHANGE")
            self._supersede_imported(sid, event.event_id)
            self.repo.set_source_fields(
                sid, {"current_status": "CRITICAL_CHANGE", "latest_critical_event_id": event.event_id}
            )
            outcome = Outcome.CRITICAL
        result = self._finish(
            CycleResult(
                sid,
                outcome.value,
                event.stage_stopped,
                event_id=event.event_id,
                token_reduction_pct=event.token_reduction_pct,
                analysis_cached=event.analysis_cached,
                ocr_used=extraction.ocr_used,
                version_label=version.version_label,
            ),
            deadline,
            stages,
            trace,
        )
        # Fuera del Recorrido y con el ciclo ya cerrado: el Aviso no cambia trace ni latency_ms (Req. 41.15).
        if event.notification is not None:
            self.try_notice(event, source, deadline)
        return result

    # ------------------------------------------------------------------ Aviso
    def try_notice(
        self,
        event: Event,
        source: WatchSource | None = None,
        deadline: Deadline | None = None,
        now: datetime | None = None,
    ) -> Notification | None:
        """Intenta enviar el Aviso de un Evento; ninguna falla sale de aquí (Req. 41.9).

        Devuelve el Estado_del_Aviso que quedó escrito, o None si no hizo nada
        (sin presupuesto, ya enviado u otro proceso lo tomó).
        """
        try:
            return self._notice(event, source, deadline, now)
        except Exception as exc:  # noqa: BLE001 - el Aviso nunca cambia el resultado del ciclo
            self._log_notice("notice_error", event, error=type(exc).__name__)
            return None

    def _log_notice(self, msg: str, event: Event, **extra: Any) -> None:
        payload = {"msg": msg, "source_id": event.source_id, "event_id": event.event_id, **extra}
        level = logging.ERROR if msg in ("notice_failed", "notice_error") else logging.INFO
        log.log(level, json.dumps(payload, ensure_ascii=False))

    def _notice(
        self, event: Event, source: WatchSource | None, deadline: Deadline | None, now: datetime | None
    ) -> Notification | None:
        current = event.notification
        if self.notifier is None or current is None:
            return None
        if deadline is not None and event.ingest_mode == "LIVE" and deadline.remaining() < notice_rules.MIN_NOTICE_BUDGET_S:
            self._log_notice("notice_deferred", event)  # lo envía la vigilancia programada (Req. 41.13)
            return None
        now = now or utcnow()
        if not notice_rules.claimable(current, now):
            return None
        sid, eid = event.source_id, event.event_id
        claimed = notice_rules.next_notice_state(current, "claim", now)
        stale_claim = current.claimed_at if current.status == "SENDING" else None
        if not self.repo.set_event_notification(
            sid, eid, claimed.model_dump(mode="json"), current.status, current.attempts, stale_claim
        ):
            return None  # otro proceso lo tomó (Req. 41.8)
        event.notification = claimed

        def settle(outcome: str, **info: Any) -> Notification:
            new = notice_rules.next_notice_state(claimed, outcome, utcnow() if outcome == "sent" else now, **info)
            self.repo.set_event_notification(
                sid, eid, new.model_dump(mode="json"), "SENDING", claimed.attempts, claimed.claimed_at
            )
            event.notification = new
            return new

        source = source or self.repo.get_source(sid)
        recipient = source.team_profile.owner_email.strip() if source else ""
        if source is None or not recipient:
            return settle("skipped", reason=notice_rules.NO_RECIPIENT)
        if self.repo.incr_counter(f"notice_count#{now.date().isoformat()}") > self.notice_cap:
            return settle("skipped", recipient=recipient, reason=notice_rules.DAILY_CAP)
        notice = notice_rules.build_notice(event, source, self.app_url)
        ctx = {"source_id": sid, "event_id": eid, "source_name": source.name}
        try:
            sent = self.notifier.send_notice(notice.subject, notice.body, recipient, ctx)
        except Exception as exc:  # noqa: BLE001 - SES, permisos, red
            reason = (exc.args[0] if exc.args and isinstance(exc.args[0], str) else type(exc).__name__)
            new = settle("failed", recipient=recipient, reason=reason)
            self._log_notice("notice_failed", event, attempts=new.attempts, status=new.status, error=type(exc).__name__)
            return new
        new = settle(
            "sent", recipient=recipient, message_id=sent.get("external_id"), artifact_key=sent.get("artifact_key")
        )
        self._log_notice("notice_sent", event)
        return new

