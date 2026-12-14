"""Archivo_de_Fuentes: Fuentes_Vigiladas declaradas en YAML (Req. 24).

Formato:

    defaults:            # opcional
      team_profile: {...}
    sources:
      - source_id: ...
        name: ...
        ...

Se valida el archivo completo antes de devolver nada, de modo que un error
nunca deja una carga a medias.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .config import REPO_ROOT
from .models import WatchSource

DEFAULT_SOURCES_FILE = REPO_ROOT / "config" / "sources.demo.yaml"
DESCRIPTIVE_KEYS = {
    "source_id",
    "name",
    "agency",
    "domain",
    "source_url",
    "connector_type",
    "team_profile",
    "reference_url",
}


class SourcesFileError(ValueError):
    pass


def _format_validation(exc: ValidationError) -> str:
    first = exc.errors()[0]
    field = ".".join(str(p) for p in first.get("loc", ())) or "(entrada)"
    return f"campo '{field}': {first.get('msg')}"


def parse_sources(data: Any, owner_email: str | None = None) -> list[WatchSource]:
    if not isinstance(data, dict) or not isinstance(data.get("sources"), list) or not data["sources"]:
        raise SourcesFileError("El archivo debe tener una lista 'sources' con al menos una fuente")
    defaults = data.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise SourcesFileError("'defaults' debe ser un objeto")
    base_profile = defaults.get("team_profile") or {}
    if not isinstance(base_profile, dict):
        raise SourcesFileError("'defaults.team_profile' debe ser un objeto")
    fallback_email = owner_email or os.environ.get("OWNER_EMAIL") or None

    parsed: list[WatchSource] = []
    seen: set[str] = set()
    for idx, entry in enumerate(data["sources"], start=1):
        label = f"Entrada {idx}"
        if not isinstance(entry, dict):
            raise SourcesFileError(f"{label}: debe ser un objeto con los campos de la fuente")
        if entry.get("source_id"):
            label += f" (source_id={entry['source_id']})"
        unknown = set(entry) - DESCRIPTIVE_KEYS
        if unknown:
            raise SourcesFileError(f"{label}: campos no permitidos: {', '.join(sorted(unknown))}")
        own_profile = entry.get("team_profile") or {}
        if not isinstance(own_profile, dict):
            raise SourcesFileError(f"{label}: 'team_profile' debe ser un objeto")
        profile = {**base_profile, **own_profile}
        if not profile.get("owner_email"):
            if not fallback_email:
                raise SourcesFileError(
                    f"{label}: falta team_profile.owner_email (defínelo en el archivo, con --owner-email o OWNER_EMAIL)"
                )
            profile["owner_email"] = fallback_email
        try:
            source = WatchSource.model_validate({**entry, "team_profile": profile})
        except ValidationError as exc:
            raise SourcesFileError(f"{label}: {_format_validation(exc)}") from exc
        if source.source_id in seen:
            raise SourcesFileError(f"{label}: source_id repetido")
        seen.add(source.source_id)
        parsed.append(source)
    return parsed


def load_sources_file(path: str | Path = DEFAULT_SOURCES_FILE, owner_email: str | None = None) -> list[WatchSource]:
    import yaml  # solo lo necesita la carga inicial, no la Lambda

    path = Path(path)
    if not path.is_file():
        raise SourcesFileError(f"No existe el archivo de fuentes: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SourcesFileError(f"YAML inválido en {path}: {exc}") from exc
    return parse_sources(data, owner_email)
