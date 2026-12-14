"""Conector demo: entrega en orden las versiones de un caso de `samples/` (Req. 2.3, 2.4, 11.2)."""
from __future__ import annotations

import re
from pathlib import Path

from ..models import WatchSource
from ..ports import ConnectorError, FetchResult, Repository

DEMO_SCHEME = "demo://"
_VERSION_FILE = re.compile(r"^v(\d+)_.*\.pdf$", re.IGNORECASE)


def case_versions(case_dir: Path) -> list[Path]:
    files = [p for p in case_dir.iterdir() if p.is_file() and _VERSION_FILE.match(p.name)]
    return sorted(files, key=lambda p: (int(_VERSION_FILE.match(p.name).group(1)), p.name))


def version_index(cursor: int, n: int, advance: bool) -> int:
    """Índice (0-based) que se entrega según el cursor.

    `cursor` cuenta cuántas versiones se han entregado avanzando. Con
    `advance=True` se entrega `min(cursor, n-1)`; con `advance=False` se
    re-entrega la última entregada.
    """
    if n <= 0:
        raise ValueError("caso sin versiones")
    if advance:
        return min(cursor, n - 1)
    return min(max(cursor - 1, 0), n - 1)


class DemoConnector:
    service_label = "Carpeta samples/"  # Recorrido (Req. 40.3)
    def __init__(self, samples_dir: str | Path, repo: Repository) -> None:
        self.samples_dir = Path(samples_dir)
        self.repo = repo

    def _case_dir(self, source: WatchSource) -> Path:
        url = source.source_url
        name = url[len(DEMO_SCHEME):] if url.startswith(DEMO_SCHEME) else url
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ConnectorError(f"Caso demo inválido: {url}")
        path = self.samples_dir / name
        if not path.is_dir():
            raise ConnectorError(f"Caso demo no encontrado: {name}")
        return path

    def fetch(self, source: WatchSource, advance: bool = True) -> FetchResult:
        case_dir = self._case_dir(source)
        versions = case_versions(case_dir)
        if not versions:
            raise ConnectorError(f"El caso {case_dir.name} no tiene versiones")
        idx = version_index(source.demo_cursor, len(versions), advance)
        data = versions[idx].read_bytes()
        if advance:
            new_cursor = min(source.demo_cursor + 1, len(versions))
            self.repo.set_source_fields(source.source_id, {"demo_cursor": new_cursor})
            source.demo_cursor = new_cursor
        return FetchResult(data, f"{DEMO_SCHEME}{case_dir.name}/{versions[idx].name}", origin_note="Caso de prueba")
