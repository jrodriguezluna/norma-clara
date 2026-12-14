"""Arma el historial real de una norma de Ley Chile (BCN) para la Carga_Historica.

Descarga la exportación PDF de cada vigencia desde `--since`, valida cada PDF
(cabecera, %%EOF, páginas y texto), guarda una copia en `history/{source_id}/`
y escribe en la salida estándar las entradas YAML del Archivo_de_Historial.

La exportación de BCN incluye la fecha de generación, así que sus bytes cambian
de un día a otro: la copia guardada es la que fija el SHA-256 del historial.

Uso:
  python backend/scripts/bcn_history.py --id-norma 238919 --source-id ordenanza-aduanas \
      --since 2023-07-01 [--cache-dir /tmp/fuentes/bcn --cache-prefix ordenanza]
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import fitz  # noqa: E402
import httpx  # noqa: E402

from norma.connectors.bcn import export_url, metadata_url, origin_note, vigencias  # noqa: E402
from norma.connectors.http_connector import USER_AGENT  # noqa: E402

fitz.TOOLS.mupdf_display_errors(False)


def check_pdf(data: bytes) -> tuple[int, int]:
    """(páginas, caracteres). Lanza ValueError si el PDF no sirve."""
    if data[:4] != b"%PDF":
        raise ValueError("no empieza con %PDF")
    if b"%%EOF" not in data[-2048:]:
        raise ValueError("sin %%EOF: archivo truncado")
    doc = fitz.open(stream=data, filetype="pdf")
    chars = sum(len(p.get_text().strip()) for p in doc)
    if chars == 0:
        raise ValueError(f"{doc.page_count} página(s) sin texto")
    return doc.page_count, chars


def download(client: httpx.Client, url: str, attempts: int = 3) -> bytes:
    last: Exception | None = None
    for i in range(attempts):
        if i:
            time.sleep(5 * i)
        try:
            resp = client.get(url)
            resp.raise_for_status()
            check_pdf(resp.content)
            return resp.content
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
    raise RuntimeError(f"No se obtuvo un PDF válido: {last}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id-norma", required=True)
    ap.add_argument("--source-id", required=True)
    ap.add_argument("--since", required=True, help="primera vigencia a incluir (YYYY-MM-DD)")
    ap.add_argument("--out-dir", default=str(ROOT / "history"))
    ap.add_argument("--cache-dir", help="carpeta con exportaciones ya descargadas hoy ({prefix}_{fecha}.pdf)")
    ap.add_argument("--cache-prefix", default="")
    args = ap.parse_args()

    out = Path(args.out_dir) / args.source_id
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=120, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        dates = [d for d in vigencias(client.get(metadata_url(args.id_norma)).json()) if d >= args.since]
        print(f"# {args.source_id}: {len(dates)} vigencias desde {args.since}", file=sys.stderr)
        print(f"{args.source_id}:")
        for d in dates:
            target = out / f"{d}.pdf"
            cached = Path(args.cache_dir) / f"{args.cache_prefix}_{d}.pdf" if args.cache_dir else None
            try:
                if target.exists():
                    data = target.read_bytes()
                elif cached and cached.exists():
                    check_pdf(cached.read_bytes())
                    shutil.copyfile(cached, target)
                    data = target.read_bytes()
                else:
                    data = download(client, export_url(args.id_norma, d))
                    target.write_bytes(data)
                pages, chars = check_pdf(data)
            except (RuntimeError, ValueError) as exc:
                target.unlink(missing_ok=True)
                print(f"  # OMITIDA {d}: {exc}")
                print(f"# {d}: omitida ({exc})", file=sys.stderr)
                continue
            rel = target.relative_to(ROOT)
            print(f"  - published_at: \"{d}\"")
            print(f"    file: {rel}")
            print(f"    origin_url: \"{export_url(args.id_norma, d)}\"")
            print(f"    origin_note: \"{origin_note(d)}\"")
            print(f"    sha256: {hashlib.sha256(data).hexdigest()}")
            print(f"    pages: {pages}")
            print(f"# {d}: {pages} págs, {chars} caracteres", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
