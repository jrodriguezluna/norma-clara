"""Pipeline_de_Vigilancia: Embudo_Anti_Ruido de cuatro etapas (Req. 3, 6-10)."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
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
    Outcome,
    ProposedAction,
    Stage,
    ToolAnalysis,
    Version,
    WatchSource,
    compact_ts,
    iso_now,
    new_event_id,
    next_version_label,
    utcnow,
)
from ..ports import ConnectorError, ObjectStore, OcrProvider, Repository
from . import citation_guardrail as guardrail
from .deadline import MANUAL_BUDGET_S, SCHEDULED_BUDGET_S, Deadline
from .diff_engine import diff, diff_key, hunks_to_json, token_reduction_pct, truncate_hunks
from .extractor import Extraction, extract, parsed_key, raw_key
from .normalizer import comparable_paragraphs, full_text, page_texts

log = logging.getLogger("norma.pipeline")

STRUCTURAL_NOISE_REASON = (
    "Solo cambiaron elementos estructurales (encabezados, pies de página, paginación o metadatos); "
    "el texto comparable es idéntico."
)
STAGE_KEYS = ("hash", "diff", "semantic", "guardrail")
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
        extractor: Callable[..., Extraction] = extract,
        today: Callable[[], date] = lambda: utcnow().date(),
    ) -> None:
        self.repo = repo
        self.store = store
        self.connectors = connectors
        self.analyzer = analyzer
        self.ocr = ocr
        self.manual_budget_s = manual_budget_s
        self.scheduled_budget_s = scheduled_budget_s
        self.extractor = extractor
        self.today = today

    # ----------------------------------------------------------------- helpers
    def _unique_ts(self, source_id: str) -> str:
        dt = utcnow()
        while True:
            ts = compact_ts(dt)
            if self.repo.get_version(source_id, ts) is None and not self.store.exists(raw_key(source_id, ts)):
                return ts
            dt += timedelta(seconds=1)

    def _store_version(
        self, source: WatchSource, pdf: bytes, sha: str, label: str, outcome: str
    ) -> tuple[Version, Extraction]:
        ts = self._unique_ts(source.source_id)
        rkey, pkey = raw_key(source.source_id, ts), parsed_key(source.source_id, ts)
        self.store.put(rkey, pdf, "application/pdf")
        extraction = self.extractor(pdf, self.ocr)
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
        )
        self.repo.put_version(version)
        return version, extraction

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

    def _finish(self, result: CycleResult, deadline: Deadline, stages: _Stages) -> CycleResult:
        result.latency_ms = deadline.elapsed_ms()
        result.stages = stages.as_list()
        self._log(result)
        return result

    # --------------------------------------------------------------------- run
    def run(self, source_id: str, mode: str = "manual", advance: bool = True) -> CycleResult:
        budget = self.manual_budget_s if mode == "manual" else self.scheduled_budget_s
        deadline = Deadline(budget)
        stages = _Stages()
        source = self.repo.get_source(source_id)
        if source is None:
            raise SourceNotFound(source_id)
        expected_sha = source.last_sha256

        # Etapa 0: obtener bytes y comparar hash ---------------------------------
        try:
            pdf, _origin = self.connectors.for_source(source).fetch(source, advance=advance)
        except ConnectorError as exc:
            stages.set("hash", "failed", f"No se pudo obtener el PDF: {exc}")
            return self._finish(
                CycleResult(source_id, Outcome.FETCH_FAILED.value, None, message=str(exc)), deadline, stages
            )
        sha = hashlib.sha256(pdf).hexdigest()

        if sha == expected_sha:
            self.repo.set_source_fields(source_id, {"last_checked_at": iso_now()})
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
            )

        base = self.repo.get_version(source_id, source.latest_version_ts) if source.latest_version_ts else None
        if expected_sha is None or base is None:
            return self._initial_snapshot(source, pdf, sha, expected_sha, deadline, stages)

        stages.set("hash", "passed", "SHA-256 distinto: se compara contra la versión base")
        pending = self.repo.find_pending_version(source_id, sha)
        if pending is not None:
            version, extraction = pending, self._load_extraction(pending)
        else:
            version, extraction = self._store_version(
                source, pdf, sha, next_version_label(base.version_label), "ANALYSIS_FAILED"
            )
        base_extraction = self._load_extraction(base)

        # Etapa 1: diff determinístico -------------------------------------------
        p1 = comparable_paragraphs(base_extraction.texts)
        p2 = comparable_paragraphs(extraction.texts)
        hunks = diff(p1, p2)
        sent, truncated = truncate_hunks(hunks)
        total_chars = sum(len(p.text) for p in p2)
        reduction = token_reduction_pct(sum(h.chars for h in sent), total_chars)
        dkey = diff_key(source_id, base.version_ts, version.version_ts)
        self.store.put(dkey, hunks_to_json(hunks, truncated, reduction), "application/json")

        common = dict(
            source_id=source_id,
            v1_ts=base.version_ts,
            v2_ts=version.version_ts,
            v1_label=base.version_label,
            v2_label=version.version_label,
            s3_diff_key=dkey,
            token_reduction_pct=reduction,
            hunks_truncated=truncated,
        )

        if not hunks:
            stages.set("diff", "stopped", "Cosmético descartado — 0 alertas")
            event = Event(
                event_id=new_event_id(),
                event_type="NOISE",
                is_substantive_change=False,
                noise_reason=STRUCTURAL_NOISE_REASON,
                severity="NONE",
                summary_title="Cambio estructural descartado",
                stage_stopped=Stage.STAGE_1_DIFF.value,
                **common,
            )
            return self._commit(source, expected_sha, sha, version, extraction, event, deadline, stages)

        stages.set("diff", "passed", f"{len(hunks)} bloque(s) modificado(s)")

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
        )
        try:
            result = self.analyzer.analyze(req, deadline)
        except AnalysisError as exc:
            log.warning("Análisis fallido para %s: %s", source_id, exc)
            self.repo.update_version_outcome(source_id, version.version_ts, "ANALYSIS_FAILED")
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
            return self._commit(source, expected_sha, sha, version, extraction, event, deadline, stages)

        stages.set("semantic", "passed", f"{reduction}% menos tokens")

        # Etapa 3: guardrail de citas -----------------------------------------------
        v1_pages = page_texts(p1, base.page_count)
        v2_pages = page_texts(p2, version.page_count)
        ctx = (v1_pages, v2_pages, full_text(p1), full_text(p2))
        changes, failures = self._verify(analysis, *ctx)
        if failures and not result.cached and deadline.remaining() >= MIN_RETRY_BUDGET_S:
            try:
                retried = self.analyzer.retry(req, result, failures, deadline)
                if retried.analysis.is_substantive_change:
                    result, analysis = retried, retried.analysis
                    changes, failures = self._verify(analysis, *ctx)
            except AnalysisError as exc:
                log.warning("Reintento de citas fallido para %s: %s", source_id, exc)

        verified = sum(1 for c in changes if c.citation_verified)
        stages.set(
            "guardrail",
            "passed" if not failures else "warning",
            f"{verified}/{len(changes)} citas verificadas",
        )
        event = Event(
            event_id=new_event_id(),
            event_type="CRITICAL",
            is_substantive_change=True,
            severity=analysis.severity,
            risk_category=analysis.risk_category,
            summary_title=analysis.summary_title[:200],
            business_impact=analysis.business_impact,
            changes=changes,
            proposed_actions=self._actions(analysis),
            stage_stopped=Stage.STAGE_3_CRITICAL.value,
            analysis_cached=result.cached,
            **common,
        )
        return self._commit(source, expected_sha, sha, version, extraction, event, deadline, stages)

    # --------------------------------------------------------------- sub-pasos
    def _initial_snapshot(
        self,
        source: WatchSource,
        pdf: bytes,
        sha: str,
        expected_sha: str | None,
        deadline: Deadline,
        stages: _Stages,
    ) -> CycleResult:
        version, extraction = self._store_version(source, pdf, sha, "v1", "INITIAL_SNAPSHOT")
        stages.set("hash", "stopped", "Primera versión registrada como base")
        ok = self.repo.update_source_version(
            source.source_id, expected_sha, sha, version.version_label, version.version_ts, "OK"
        )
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
    ) -> CycleResult:
        """Orden de escritura del diseño: fuente condicionada → Evento → Versión → estado."""
        sid = source.source_id
        event.latency_ms = deadline.elapsed_ms()
        ok = self.repo.update_source_version(sid, expected_sha, sha, version.version_label, version.version_ts, None)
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
            )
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
            self.repo.set_source_fields(
                sid, {"current_status": "CRITICAL_CHANGE", "latest_critical_event_id": event.event_id}
            )
            outcome = Outcome.CRITICAL
        return self._finish(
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
        )

