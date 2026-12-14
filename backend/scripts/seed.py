"""Carga inicial idempotente de Fuentes_Vigiladas desde un Archivo_de_Fuentes (Req. 1.3, 1.4, 24).

Funciona en ambos modos según APP_MODE:
    APP_MODE=local python backend/scripts/seed.py [--sources config/sources.demo.yaml] [--reset]
    APP_MODE=aws BUCKET_NAME=... python backend/scripts/seed.py --sources config/sources.miempresa.yaml
    APP_MODE=aws ... python backend/scripts/seed.py --sources config/sources.demo.yaml --prune

ADVERTENCIA: --reset solo aplica a fuentes DEMO de prueba (versiones generadas por script)
y no debe usarse en la demo pública, que muestra solo documentos oficiales reales.
Con fuentes reales solo reabre las acciones decididas del último crítico.

--prune borra las fuentes de la base que ya no figuran en el archivo (registro, versiones,
eventos, checklist y objetos raw/, parsed/, diffs/, outbox/ y uploads/). Lista lo que
borrará y pide escribir "s". No borra `analysis_cache/` ni ninguna fuente del archivo.
En S3 versionado quedan marcadores de borrado; las versiones antiguas no se purgan.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from norma.config import Settings, build_container  # noqa: E402
from norma.demo import delete_source_completely, find_orphan_sources, reset_demo, upsert_sources  # noqa: E402
from norma.sources_file import DEFAULT_SOURCES_FILE, SourcesFileError, load_sources_file  # noqa: E402


def prune_sources(container, keep_ids: list[str], assume_yes: bool, input_fn: Callable[[str], str] = input) -> int:
    """Borra las fuentes de la base que no están en `keep_ids`. Devuelve 0 si terminó bien, 1 si se canceló."""
    orphans = find_orphan_sources(container.repo, keep_ids)
    if not orphans:
        print("--prune: no hay fuentes que borrar; la base coincide con el archivo.")
        return 0
    print("--prune: estas fuentes no figuran en el archivo y se borrarán:")
    for o in orphans:
        print(f"  - {o['source_id']}  {o['name']}  ({o['versions']} versiones, {o['events']} eventos)")
    if not assume_yes:
        try:
            answer = input_fn('Escribe "s" para borrarlas: ').strip().lower()
        except EOFError:
            answer = ""
        if answer != "s":
            print("Cancelado: no se borró nada.")
            return 1
    for o in orphans:
        objects = delete_source_completely(container, o["source_id"], keep_ids)
        print(f"  borrada {o['source_id']} ({objects} objetos)")
    return 0


def main(argv: list[str] | None = None, input_fn: Callable[[str], str] = input) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sources", default=str(DEFAULT_SOURCES_FILE), help="Archivo YAML de fuentes")
    parser.add_argument("--owner-email", default=None, help="owner_email para fuentes que no lo declaran")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reiniciar fuentes DEMO de prueba tras registrar las fuentes. No usar en la demo pública",
    )
    parser.add_argument(
        "--prune", action="store_true", help="Borrar las fuentes de la base que no figuran en el archivo (pide confirmación)"
    )
    parser.add_argument("--yes", action="store_true", help="Con --prune, no pedir confirmación")
    args = parser.parse_args(argv)

    # Se valida el archivo completo antes de conectarse a cualquier almacenamiento.
    try:
        sources = load_sources_file(args.sources, args.owner_email)
    except SourcesFileError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    settings = Settings.from_env()
    container = build_container(settings)
    ids = upsert_sources(container.repo, sources)
    print(f"[{settings.app_mode}/{settings.deployment_profile}] Fuentes registradas: {', '.join(ids)}")
    if args.prune:
        code = prune_sources(container, ids, args.yes, input_fn)
        if code:
            return code
    if args.reset:
        if not settings.is_demo:
            print("ERROR: --reset solo está disponible con DEPLOYMENT_PROFILE=demo", file=sys.stderr)
            return 1
        print(json.dumps(reset_demo(container, cooldown_s=0), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
