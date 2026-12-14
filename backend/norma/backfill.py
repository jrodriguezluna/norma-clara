"""Carga_Historica: versiones reales anteriores procesadas en orden (Req. 30).

El script `backend/scripts/backfill.py` es la interfaz de línea de comandos; aquí
está la lógica, para probarla sin red.
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from .analysis.base import AnalysisRequest
from .config import REPO_ROOT
from .core.diff_engine import diff, drop_reflow, hunk_char_limit, truncate_hunks
from .core.extractor import extract
from .core.normalizer import comparable_paragraphs
from .models import Event, HumanReview
from .ports import FetchResult


log = logging.getLogger("norma.backfill")

DEFAULT_HISTORY_FILE = REPO_ROOT / "config" / "history.demo.yaml"
DEFAULT_CACHE_DIR = REPO_ROOT / "config" / "analysis_cache"
SOURCE_PREFIXES = ("raw", "parsed", "diffs", "outbox", "uploads")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")

# Claude Sonnet 4.6 en Bedrock: USD por millón de tokens (entrada, salida).
PRICE_IN, PRICE_OUT = 3.0, 15.0
CHARS_PER_TOKEN = 3.5
FIXED_IN_TOKENS, OUT_TOKENS = 2_000, 2_500


class HistoryError(ValueError):
    pass


@dataclass
class HistoryVersion:
    published_at: str
    sha256: str
    origin_url: str
    origin_note: str
    file: str | None = None
    url: str | None = None
    review: HumanReview | None = None  # decisión humana sobre el Evento que crea esta versión


@dataclass
class SourceReport:
    source_id: str
    status: str  # LOADED | SKIPPED | REFUSED
    detail: str = ""
    outcomes: list[str] = field(default_factory=list)
    superseded: int = 0


def load_history(path: str | Path = DEFAULT_HISTORY_FILE) -> dict[str, list[HistoryVersion]]:
    """Valida el Archivo_de_Historial completo antes de devolver nada."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("sources"), dict) or not data["sources"]:
        raise HistoryError("El archivo debe tener un objeto 'sources' con al menos una fuente")
    out: dict[str, list[HistoryVersion]] = {}
    for sid, versions in data["sources"].items():
        if not isinstance(versions, list) or not versions:
            raise HistoryError(f"{sid}: debe tener una lista de versiones")
        parsed: list[HistoryVersion] = []
        for i, v in enumerate(versions, start=1):
            label = f"{sid}, versión {i}"
            if not isinstance(v, dict):
                raise HistoryError(f"{label}: debe ser un objeto")
            if not _DATE_RE.match(str(v.get("published_at", ""))):
                raise HistoryError(f"{label}: published_at debe ser YYYY-MM-DD")
            if not _SHA_RE.match(str(v.get("sha256", ""))):
                raise HistoryError(f"{label}: sha256 inválido")
            if bool(v.get("file")) == bool(v.get("url")):
                raise HistoryError(f"{label}: indica 'file' o 'url' (solo uno)")
            if not v.get("origin_url") or not v.get("origin_note"):
                raise HistoryError(f"{label}: faltan origin_url u origin_note")
            review = _parse_review(v.get("review"), label)
            parsed.append(
                HistoryVersion(
                    published_at=str(v["published_at"]),
                    sha256=str(v["sha256"]),
                    origin_url=str(v["origin_url"]),
                    origin_note=str(v["origin_note"]),
                    file=v.get("file"),
                    url=v.get("url"),
                    review=review,
                )
            )
        dates = [p.published_at for p in parsed]
        if len(set(dates)) != len(dates):
            raise HistoryError(f"{sid}: published_at repetido")
        out[sid] = sorted(parsed, key=lambda p: p.published_at)
    return out


def _parse_review(raw: Any, label: str) -> HumanReview | None:
    """`review: {decision: NOISE, reason, reviewed_at}` declarado por una persona (Req. 30.10)."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"decision", "reason", "reviewed_at"}:
        raise HistoryError(f"{label}: review solo admite decision, reason y reviewed_at")
    if raw.get("decision") != "NOISE":
        raise HistoryError(f"{label}: review.decision debe ser NOISE")
    if not str(raw.get("reason", "")).strip():
        raise HistoryError(f"{label}: review.reason es obligatorio")
    if not _DATE_RE.match(str(raw.get("reviewed_at", ""))):
        raise HistoryError(f"{label}: review.reviewed_at debe ser YYYY-MM-DD")
    return HumanReview(decision="NOISE", reason=str(raw["reason"]).strip(), reviewed_at=str(raw["reviewed_at"]))


def resolve_reanalyze(
    history: dict[str, list[HistoryVersion]], specs: list[str]
) -> set[tuple[str, str, str]]:
    """`SOURCE_ID:YYYY-MM-DD` -> (source_id, sha_v1, sha_v2) del par que termina en esa fecha."""
    out: set[tuple[str, str, str]] = set()
    for spec in specs:
        sid, _, day = spec.partition(":")
        versions = history.get(sid)
        if versions is None or not _DATE_RE.match(day):
            raise HistoryError(f"--reanalyze {spec!r}: usa SOURCE_ID:YYYY-MM-DD de una fuente del historial")
        idx = next((i for i, v in enumerate(versions) if v.published_at == day), None)
        if idx is None:
            raise HistoryError(f"--reanalyze {spec!r}: {sid} no tiene una versión con esa fecha")
        if idx == 0:
            raise HistoryError(f"--reanalyze {spec!r}: es la primera versión, no hay par que analizar")
        out.add((sid, versions[idx - 1].sha256, versions[idx].sha256))
    return out


def read_version(v: HistoryVersion, download: Callable[[str], bytes], root: Path = REPO_ROOT) -> bytes:
    """Bytes de la versión con su SHA-256 verificado (Req. 30.2)."""
    data = (root / v.file).read_bytes() if v.file else download(v.url or "")
    got = hashlib.sha256(data).hexdigest()
    if got != v.sha256:
        raise HistoryError(f"SHA-256 no coincide para {v.published_at}: esperado {v.sha256[:12]}…, obtenido {got[:12]}…")
    return data


def supersede_plan(events: list[Event]) -> list[tuple[str, str]]:
    """(event_id, action_id) a pasar a SUPERSEDED: los críticos importados salvo el más reciente (Req. 30.5)."""
    critical = [e for e in events if e.event_type == "CRITICAL" and e.ingest_mode == "BACKFILL"]
    if len(critical) < 2:
        return []
    critical.sort(key=lambda e: (e.published_at_v2 or e.occurred_at or e.created_at, e.created_at))
    return [
        (e.event_id, a.action_id)
        for e in critical[:-1]
        for a in e.proposed_actions
        if a.status == "PENDING_APPROVAL"
    ]


def estimate_cost_usd(chars_sent: int) -> float:
    tokens_in = chars_sent / CHARS_PER_TOKEN + FIXED_IN_TOKENS
    return (tokens_in * PRICE_IN + OUT_TOKENS * PRICE_OUT) / 1_000_000


def seed_cache(store: Any, cache_dir: Path, source_id: str) -> int:
    """Copia la Cache_de_Analisis versionada del repositorio al ObjectStore (Req. 31.3)."""
    folder = cache_dir / source_id
    if not folder.is_dir():
        return 0
    n = 0
    for f in sorted(folder.glob("*.json")):
        key = f"analysis_cache/{source_id}/{f.name}"
        if not store.exists(key):
            store.put(key, f.read_bytes(), "application/json")
            n += 1
    return n


def backup_cache(
    cache_dir: Path, source_id: str, pairs: set[tuple[str, str, str]], backup_dir: Path
) -> list[Path]:
    """Copia los archivos de cache de los pares a rehacer antes de sobrescribirlos.

    No pisa una copia que ya existe: la primera es la original.
    """
    saved: list[Path] = []
    for sid, sha1, sha2 in sorted(pairs):
        if sid != source_id:
            continue
        for f in sorted((cache_dir / sid).glob(f"{sha1}_{sha2}_*.json")):
            target = backup_dir / "config" / sid / f.name
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(f.read_bytes())
            saved.append(target)
    return saved


def export_cache(store: Any, keys: list[str], cache_dir: Path) -> list[Path]:
    """Copia al repositorio las entradas que aún no están (o difieren), para versionarlas."""
    written: list[Path] = []
    for key in dict.fromkeys(keys):
        rel = key.removeprefix("analysis_cache/")
        target = cache_dir / rel
        data = store.get(key)
        if target.is_file() and target.read_bytes() == data:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(target)
    return written


def plan_bedrock_calls(container: Any, source_id: str, pdfs: list[bytes]) -> list[int]:
    """Caracteres enviados por cada par que necesitaría Bedrock (sin Cache_de_Analisis).

    Reproduce lo que hará el pipeline (mismas etiquetas, páginas y Hunks), de modo
    que la clave consultada es la misma que usará el ciclo.
    """
    source = container.repo.get_source(source_id)
    lookup = getattr(container.analyzer, "lookup", None)
    extractions = [extract(p) for p in pdfs]
    paras = [comparable_paragraphs(e.texts) for e in extractions]
    shas = [hashlib.sha256(p).hexdigest() for p in pdfs]
    needed: list[int] = []
    for i in range(1, len(pdfs)):
        hunks, _ = drop_reflow(diff(paras[i - 1], paras[i]))
        if not hunks:
            continue
        sent, _ = truncate_hunks(hunks, hunk_char_limit("backfill"))
        req = AnalysisRequest(
            source=source,
            v1_label=f"v{i}",
            v2_label=f"v{i + 1}",
            v1_page_count=extractions[i - 1].page_count,
            v2_page_count=extractions[i].page_count,
            hunks=sent,
            sha_v1=shas[i - 1],
            sha_v2=shas[i],
        )
        if lookup is not None and lookup(req) is not None:
            continue
        needed.append(sum(h.chars for h in sent))
    return needed


def clear_source(container: Any, source_id: str) -> None:
    """Borra versiones, eventos, checklist y artefactos de una fuente (`--replace`, Req. 30.7)."""
    container.repo.delete_source_data(source_id)
    for prefix in SOURCE_PREFIXES:
        container.store.delete_prefix(f"{prefix}/{source_id}/")
    container.repo.set_source_fields(
        source_id,
        {
            "last_sha256": None,
            "latest_version_label": None,
            "latest_version_ts": None,
            "latest_critical_event_id": None,
            "current_status": "OK",
            "noise_discarded_count": 0,
            "checklist": [],
            "last_checked_at": None,
        },
    )


def backfill_source(
    container: Any,
    source_id: str,
    versions: list[HistoryVersion],
    download: Callable[[str], bytes],
    replace: bool = False,
    root: Path = REPO_ROOT,
) -> SourceReport:
    if container.repo.get_source(source_id) is None:
        return SourceReport(source_id, "SKIPPED", "la fuente no está registrada (ejecuta seed.py primero)")
    if container.repo.list_versions(source_id) and not replace:
        return SourceReport(source_id, "REFUSED", "ya tiene versiones; usa --replace para recargarla")
    try:
        pdfs = [read_version(v, download, root) for v in versions]
    except (HistoryError, OSError, RuntimeError) as exc:
        return SourceReport(source_id, "SKIPPED", str(exc))
    if replace:
        clear_source(container, source_id)
    report = SourceReport(source_id, "LOADED")
    for v, pdf in zip(versions, pdfs):
        try:
            res = container.pipeline.run(
                source_id,
                mode="backfill",
                fetched=FetchResult(pdf, v.origin_url, v.published_at, v.origin_note),
                review=v.review,
            )
        except Exception as exc:  # un par que falla no detiene los siguientes
            log.exception("Carga_Historica: falló %s %s", source_id, v.published_at)
            report.outcomes.append(f"{v.published_at}: ERROR {exc.__class__.__name__}: {exc}")
            continue
        report.outcomes.append(f"{v.published_at}: {res.outcome}")
    for event_id, action_id in supersede_plan(container.repo.list_events_for_source(source_id)):
        if container.repo.transition_action(source_id, event_id, action_id, "SUPERSEDED", {}):
            report.superseded += 1
    return report
