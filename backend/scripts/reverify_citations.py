"""Recalcula la verificación de las citas de los Eventos guardados (solo lectura).

Compara el guardrail anterior (solo la página citada) con el actual (página citada,
siguiente y concatenación, Req. 8.12) contra los PDFs ya extraídos en
`local_data/s3/parsed/`. No escribe nada: abre SQLite en modo de solo lectura, no
llama a Bedrock y no modifica Eventos ni caché.

Uso (desde la raíz):
  python backend/scripts/reverify_citations.py [--data-dir local_data] [--detail]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from norma.core import citation_guardrail as g  # noqa: E402
from norma.core.extractor import Extraction  # noqa: E402
from norma.core.normalizer import comparable_paragraphs, flatten, full_text, page_texts  # noqa: E402
from norma.models import Event  # noqa: E402


def legacy_verify(change: dict, v1_pages: dict, v2_pages: dict, v1_full: str, v2_full: str) -> g.Verification:
    """Guardrail anterior: solo la página citada."""
    before, after = change.get("verbatim_before") or "", change.get("verbatim_after") or ""
    delta = change.get("delta_type")
    if delta == "NEW_REQUIREMENT_ADDED" and not flatten(before):
        sb = g._empty_side_score(after, v1_full)
    else:
        sb = g.score(before, v1_pages.get(int(change.get("page_v1", 0))))
    if delta == "REQUIREMENT_REMOVED" and not flatten(after):
        sa = g._empty_side_score(before, v2_full)
    else:
        sa = g.score(after, v2_pages.get(int(change.get("page_v2", 0))))
    return g.Verification(sb.score >= g.THRESHOLD and sa.score >= g.THRESHOLD, sb.score, sa.score, False, False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(ROOT / "local_data"))
    ap.add_argument("--detail", action="store_true", help="listar las citas que cambian de resultado o siguen fallando")
    args = ap.parse_args(argv)
    data = Path(args.data_dir)
    con = sqlite3.connect(f"file:{data / 'state.db'}?mode=ro", uri=True)
    events = [Event.model_validate_json(r[0]) for r in con.execute("SELECT data FROM compliance_events")]
    con.close()
    cache: dict[str, tuple[dict, str]] = {}

    def pages(source_id: str, ts: str) -> tuple[dict, str]:
        key = f"{source_id}/{ts}"
        if key not in cache:
            ext = Extraction.from_json((data / "s3" / "parsed" / f"{key}.json").read_bytes())
            paras = comparable_paragraphs(ext.texts)
            cache[key] = (page_texts(paras, ext.page_count), full_text(paras))
        return cache[key]

    total = old_ok = new_ok = 0
    print(f"{'fuente':<22}{'vigencia':<12}{'cambios':>8}{'antes':>7}{'después':>9}")
    for e in sorted(events, key=lambda e: (e.source_id, e.published_at_v2 or "")):
        if not e.changes:
            continue
        (p1, f1), (p2, f2) = pages(e.source_id, e.v1_ts), pages(e.source_id, e.v2_ts)
        n_old = n_new = 0
        for ch in e.changes:
            d = {k: getattr(ch, k) for k in ("verbatim_before", "verbatim_after", "page_v1", "page_v2", "delta_type")}
            old, new = legacy_verify(d, p1, p2, f1, f2), g.verify(d, p1, p2, f1, f2)
            n_old += old.citation_verified
            n_new += new.citation_verified
            if args.detail and (new.citation_verified != old.citation_verified or not new.citation_verified):
                tag = "ahora verifica" if new.citation_verified else "sigue sin verificar"
                print(
                    f"    {ch.clause_ref[:50]!r} pág. {ch.page_v1}/{ch.page_v2}: {tag} "
                    f"(antes {old.score_before}/{old.score_after}, ahora {new.score_before}/{new.score_after}"
                    f"{', número distinto' if new.numeric_mismatch else ''})"
                )
        total += len(e.changes)
        old_ok += n_old
        new_ok += n_new
        print(f"{e.source_id:<22}{e.published_at_v2 or '':<12}{len(e.changes):>8}{n_old:>7}{n_new:>9}")
    pct = lambda n: f"{100 * n / total:.1f} %" if total else "n/a"  # noqa: E731
    print(f"\nTotal de cambios (citas de pares antes/después): {total}")
    print(f"Verificados antes:   {old_ok} ({pct(old_ok)})")
    print(f"Verificados después: {new_ok} ({pct(new_ok)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
