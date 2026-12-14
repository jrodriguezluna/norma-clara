"""Utilidades compartidas por las pruebas."""
from __future__ import annotations

from pathlib import Path

import fitz

from norma.models import TeamProfile, WatchSource
from norma.ports import FetchResult

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
SAMPLE_SOURCES = Path(__file__).resolve().parent / "fixtures" / "sources.samples.yaml"


def make_pdf(pages: list[list[str]], footer: str | None = None) -> bytes:
    """PDF sintético: cada párrafo es una línea separada por un espacio vertical."""
    doc = fitz.open()
    for i, paras in enumerate(pages, start=1):
        page = doc.new_page(width=595, height=842)
        y = 60
        for p in paras:
            page.insert_text((50, y), p, fontname="helv", fontsize=10)
            y += 28
        if footer:
            page.insert_text((50, 820), footer.format(n=i, total=len(pages)), fontname="helv", fontsize=7)
    data = doc.tobytes()
    doc.close()
    return data


def simple_source(source_id: str = "src-test", connector_type: str = "MANUAL", url: str = "upload://x") -> WatchSource:
    return WatchSource(
        source_id=source_id,
        name="Fuente de prueba",
        agency="Organismo",
        domain="LICITACION",
        source_url=url,
        connector_type=connector_type,  # type: ignore[arg-type]
        team_profile=TeamProfile(owner_email="owner@example.com"),
    )


class QueueConnector:
    """Conector falso que entrega bytes en orden y repite el último."""

    def __init__(self, items: list[bytes], on_fetch=None) -> None:
        self.items = list(items)
        self.calls = 0
        self.on_fetch = on_fetch

    def fetch(self, source, advance: bool = True):
        idx = min(self.calls, len(self.items) - 1)
        self.calls += 1
        if self.on_fetch:
            self.on_fetch(source)
        return FetchResult(self.items[idx], f"fake://{idx}")


class FixedRegistry:
    def __init__(self, connector) -> None:
        self.connector = connector

    def for_source(self, source):
        return self.connector


class SpyExtractor:
    def __init__(self) -> None:
        from norma.core.extractor import extract

        self._extract = extract
        self.calls = 0

    def __call__(self, pdf, ocr=None):
        self.calls += 1
        return self._extract(pdf, ocr)


class FailingAnalyzer:
    cacheable = False

    def __init__(self) -> None:
        self.calls = 0

    def analyze(self, req, deadline):
        from norma.analysis.base import AnalysisError

        self.calls += 1
        raise AnalysisError("Bedrock no disponible")

    def retry(self, req, previous, failures, deadline):
        from norma.analysis.base import AnalysisError

        raise AnalysisError("Bedrock no disponible")
