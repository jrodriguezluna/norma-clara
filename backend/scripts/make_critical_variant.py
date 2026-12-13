"""Genera el v2 del caso 3 aplicando `replacements.json` sobre el PDF oficial v1.

Cada reemplazo identifica una línea completa del PDF (texto exacto de la línea,
sin espacios finales) en una página, la redacta con PyMuPDF y escribe la línea
nueva en la misma posición (Req. 17.6).

Uso:
    python backend/scripts/make_critical_variant.py [samples/case_3_critical_change]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASE = ROOT / "samples" / "case_3_critical_change"


def _find_line(page: "fitz.Page", target: str):
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text == target.strip():
                return line
    return None


def apply_replacements(src: Path, dst: Path, replacements: list[dict]) -> None:
    doc = fitz.open(src)
    try:
        pending: dict[int, list[tuple[dict, dict]]] = {}
        for rep in replacements:
            page = doc[rep["page"] - 1]
            line = _find_line(page, rep["find"])
            if line is None:
                raise SystemExit(f"No se encontró en la página {rep['page']}: {rep['find']!r}")
            pending.setdefault(rep["page"], []).append((rep, line))

        for page_no, items in pending.items():
            page = doc[page_no - 1]
            for _, line in items:
                page.add_redact_annot(fitz.Rect(line["bbox"]), fill=(1, 1, 1))
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
            for rep, line in items:
                span = line["spans"][0]
                rect = fitz.Rect(line["bbox"])
                size = float(span["size"])
                text = rep["replace"]
                while size > 6 and fitz.get_text_length(text, fontname="helv", fontsize=size) > rect.width + 40:
                    size -= 0.25
                page.insert_text(span["origin"], text, fontname="helv", fontsize=size, color=(0, 0, 0))
        doc.save(dst, garbage=3, deflate=True)
    finally:
        doc.close()


def main(case_dir: Path) -> None:
    spec = json.loads((case_dir / "replacements.json").read_text(encoding="utf-8"))
    src = case_dir / spec["source_pdf"]
    dst = case_dir / spec["output_pdf"]
    apply_replacements(src, dst, spec["replacements"])
    print(f"Generado {dst.relative_to(ROOT)} con {len(spec['replacements'])} reemplazos")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CASE)
