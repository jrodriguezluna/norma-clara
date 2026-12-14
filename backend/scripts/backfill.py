"""Carga_Historica: procesa las versiones reales del Archivo_de_Historial (Req. 30).

Uso (registrar antes las fuentes con seed.py):
  APP_MODE=local BEDROCK_MODE=mock python backend/scripts/backfill.py
  APP_MODE=local BEDROCK_MODE=aws  python backend/scripts/backfill.py --source ordenanza-aduanas
  APP_MODE=aws ... python backend/scripts/backfill.py --replace --yes

- Verifica el SHA-256 de cada versión; si una no coincide, omite esa fuente.
- Consulta primero la Cache_de_Analisis versionada en config/analysis_cache/.
- `--reanalyze SOURCE_ID:YYYY-MM-DD` (repetible) ignora la cache de ese par (el que termina en esa
  fecha), lo manda a Bedrock y sobrescribe su archivo en config/analysis_cache/. Solo con BEDROCK_MODE=aws.
  Guarda antes una copia del archivo anterior en local_data/cache_backup/ si no existe.
- Las versiones con `review:` en el Archivo_de_Historial quedan como ruido por decisión humana.
- Muestra cuántos pares necesitan Amazon Bedrock y su costo estimado, y pide
  confirmación (salvo --yes). Al terminar exporta las entradas nuevas de la cache.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402

from norma.backfill import (  # noqa: E402
    DEFAULT_CACHE_DIR,
    DEFAULT_HISTORY_FILE,
    HistoryError,
    backfill_source,
    backup_cache,
    estimate_cost_usd,
    export_cache,
    load_history,
    plan_bedrock_calls,
    read_version,
    resolve_reanalyze,
    seed_cache,
)
from norma.connectors.http_connector import USER_AGENT  # noqa: E402
from norma.container import build_container  # noqa: E402


BACKUP_DIR = ROOT / "local_data" / "cache_backup"


def make_downloader():
    client = httpx.Client(timeout=180, follow_redirects=True, headers={"User-Agent": USER_AGENT})

    def download(url: str) -> bytes:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.content

    return download


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--history", default=str(DEFAULT_HISTORY_FILE))
    ap.add_argument("--source", action="append", help="limitar a esta fuente (se puede repetir)")
    ap.add_argument("--replace", action="store_true", help="borrar y recargar fuentes que ya tienen versiones")
    ap.add_argument("--yes", action="store_true", help="no pedir confirmación")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    ap.add_argument(
        "--reanalyze",
        action="append",
        default=[],
        metavar="SOURCE_ID:YYYY-MM-DD",
        help="rehacer con Bedrock el análisis del par que termina en esa fecha (se puede repetir)",
    )
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("norma.bedrock").setLevel(logging.INFO)

    try:
        history = load_history(args.history)
    except (HistoryError, OSError) as exc:
        print(f"Archivo_de_Historial inválido: {exc}", file=sys.stderr)
        return 1
    try:
        reanalyze = resolve_reanalyze(history, args.reanalyze)
    except HistoryError as exc:
        print(f"Archivo_de_Historial inválido: {exc}", file=sys.stderr)
        return 1
    if args.source:
        unknown = set(args.source) - set(history)
        if unknown:
            print(f"Fuentes sin historial: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 1
        history = {k: v for k, v in history.items() if k in args.source}

    if reanalyze and not {sid for sid, _, _ in reanalyze} <= set(history):
        print("--reanalyze apunta a una fuente que --source dejó fuera", file=sys.stderr)
        return 1
    c = build_container()
    if reanalyze:
        if c.settings.bedrock_mode != "aws":
            print("--reanalyze exige BEDROCK_MODE=aws: con mock el par recibiría el análisis falso.", file=sys.stderr)
            return 1
        c.analyzer.bypass = reanalyze
    cache_dir = Path(args.cache_dir)
    download = make_downloader()
    print(f"[{c.settings.app_mode}/{c.settings.bedrock_mode}] Carga histórica de {len(history)} fuente(s)")

    # Estimación antes de tocar datos.
    total_pairs, total_cost = 0, 0.0
    for sid, versions in history.items():
        seeded = seed_cache(c.store, cache_dir, sid)
        if reanalyze:
            backup_cache(cache_dir, sid, reanalyze, BACKUP_DIR)
        if c.repo.get_source(sid) is None:
            continue
        try:
            pdfs = [read_version(v, download) for v in versions]
        except (HistoryError, OSError, httpx.HTTPError) as exc:
            print(f"  {sid}: se omitirá ({exc})")
            continue
        needed = plan_bedrock_calls(c, sid, pdfs) if c.settings.bedrock_mode == "aws" else []
        cost = sum(estimate_cost_usd(n) for n in needed)
        total_pairs += len(needed)
        total_cost += cost
        print(f"  {sid}: {len(versions)} versiones, {seeded} análisis en cache, {len(needed)} par(es) con Bedrock")
    if c.settings.bedrock_mode == "aws":
        print(f"Bedrock: {total_pairs} llamada(s), costo estimado ≈ {total_cost:.2f} USD (hasta {total_cost * 2:.2f} con reintentos)")
    if not args.yes and input("¿Continuar? [s/N] ").strip().lower() not in {"s", "si", "sí", "y", "yes"}:
        print("Cancelado.")
        return 1

    status = 0
    for sid, versions in history.items():
        report = backfill_source(c, sid, versions, download, replace=args.replace)
        print(f"- {sid}: {report.status} {report.detail}")
        for line in report.outcomes:
            print(f"    {line}")
        if report.superseded:
            print(f"    {report.superseded} acción(es) de críticos anteriores marcadas como reemplazadas")
        if report.status != "LOADED":
            status = 1

    written = export_cache(
        c.store, [*getattr(c.analyzer, "written", []), *getattr(c.analyzer, "hits", [])], cache_dir
    )
    if written:
        print(f"Cache exportada: {len(written)} archivo(s) nuevos en {cache_dir.relative_to(ROOT)}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
