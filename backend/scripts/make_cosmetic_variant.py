"""Genera la variante cosmética del caso 2 (Req. 17.2).

Agrega en el pie de cada página una línea con la fecha de impresión y la página
("Documento impreso el ... — pág. N"), y actualiza la fecha de modificación en
los metadatos. No toca el cuerpo del documento, por lo que el Normalizador debe
descartar el cambio en la Etapa 1.

Uso:
    python backend/scripts/make_cosmetic_variant.py [entrada.pdf salida.pdf]
"""
from __future__ import annotations

import sys
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "samples" / "case_2_cosmetic_noise"
PRINT_STAMP = "13-12-2026 09:41"


def make_variant(src: Path, dst: Path, stamp: str = PRINT_STAMP) -> None:
    doc = fitz.open(src)
    try:
        for page in doc:
            r = page.rect
            text = f"Documento impreso el {stamp} desde www.aduana.cl - pág. {page.number + 1}"
            page.insert_text((36, r.height - 14), text, fontname="helv", fontsize=7, color=(0.4, 0.4, 0.4))
        meta = dict(doc.metadata or {})
        meta["modDate"] = "D:20261213094100-03'00'"
        doc.set_metadata({k: v for k, v in meta.items() if k not in ("format", "encryption")})
        doc.save(dst, garbage=3, deflate=True)
    finally:
        doc.close()


if __name__ == "__main__":
    if len(sys.argv) == 3:
        make_variant(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        make_variant(CASE / "v1_official.pdf", CASE / "v2_cosmetic_reupload.pdf")
        print("Generado samples/case_2_cosmetic_noise/v2_cosmetic_reupload.pdf")
