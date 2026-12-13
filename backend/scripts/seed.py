"""Carga inicial idempotente de Fuentes_Vigiladas desde un Archivo_de_Fuentes (Req. 1.3, 1.4, 24).

Funciona en ambos modos según APP_MODE:
    APP_MODE=local python backend/scripts/seed.py [--sources config/sources.demo.yaml] [--reset]
    APP_MODE=aws BUCKET_NAME=... python backend/scripts/seed.py --sources config/sources.miempresa.yaml

--reset deja la demo en su estado inicial (v1 procesado y caso 2 como ruido).
Solo tiene sentido con fuentes DEMO y con DEPLOYMENT_PROFILE=demo.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from norma.config import Settings, build_container  # noqa: E402
from norma.demo import reset_demo, upsert_sources  # noqa: E402
from norma.sources_file import DEFAULT_SOURCES_FILE, SourcesFileError, load_sources_file  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sources", default=str(DEFAULT_SOURCES_FILE), help="Archivo YAML de fuentes")
    parser.add_argument("--owner-email", default=None, help="owner_email para fuentes que no lo declaran")
    parser.add_argument("--reset", action="store_true", help="Reiniciar la demo tras registrar las fuentes")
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
    if args.reset:
        if not settings.is_demo:
            print("ERROR: --reset solo está disponible con DEPLOYMENT_PROFILE=demo", file=sys.stderr)
            return 1
        print(json.dumps(reset_demo(container, cooldown_s=0), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
