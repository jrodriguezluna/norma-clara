"""Núcleo sobre versiones reales de BCN guardadas en history/ (Req. 39.1)."""
from __future__ import annotations

import hashlib
import re
import uuid

import pytest
import yaml

from norma.analysis.mock_client import MockAnalyzer
from norma.config import REPO_ROOT, Settings
from norma.container import build_container
from norma.core.diff_engine import diff, drop_reflow, hunk_char_limit, truncate_hunks
from norma.core.extractor import extract
from norma.core.normalizer import comparable_paragraphs
from norma.ports import FetchResult

from .helpers import FixedRegistry, QueueConnector, make_pdf, simple_source

HISTORY = REPO_ROOT / "history"
HISTORY_FILE = REPO_ROOT / "config" / "history.demo.yaml"


def _paras(path):
    return comparable_paragraphs(extract(path.read_bytes()).texts)


def _hunks(a: str, b: str):
    return drop_reflow(diff(_paras(HISTORY / a), _paras(HISTORY / b)))


def _squash(t: str) -> str:
    return re.sub(r"\s+", " ", t)


def test_history_files_match_declared_sha():
    data = yaml.safe_load(HISTORY_FILE.read_text(encoding="utf-8"))
    files = [v for versions in data["sources"].values() for v in versions if "file" in v]
    assert files
    for v in files:
        assert hashlib.sha256((REPO_ROOT / v["file"]).read_bytes()).hexdigest() == v["sha256"], v["file"]


def test_ordenanza_art_186_change_survives_reflow_filter():
    kept, dropped = _hunks("ordenanza-aduanas/2023-11-23.pdf", "ordenanza-aduanas/2024-10-24.pdf")
    sent, truncated = truncate_hunks(kept, hunk_char_limit("manual"))
    assert not truncated
    removed = " ".join(_squash(h.removed_text) for h in sent)
    added = " ".join(_squash(h.added_text) for h in sent)
    # Ley 21.713: la multa mínima del art. 186 pasa de "inferior al 10%" a "20%".
    assert "Artículo 186" in added and "20%" in added and "10%" in removed


def test_ordenanza_repagination_is_dropped():
    kept, dropped = _hunks("ordenanza-aduanas/2024-11-01.pdf", "ordenanza-aduanas/2025-01-01.pdf")
    assert dropped >= 40 and len(kept) <= 6


@pytest.mark.parametrize(
    "a,b",
    [
        ("ley-pago-30-dias/2019-05-17.pdf", "ley-pago-30-dias/2019-12-12.pdf"),
        ("ley-pago-30-dias/2019-12-12.pdf", "ley-pago-30-dias/2020-01-21.pdf"),
        ("ley-compras-publicas/2025-07-11.pdf", "ley-compras-publicas/2026-02-05.pdf"),
    ],
)
def test_short_real_changes_fit_manual_limit(a, b):
    kept, _ = _hunks(a, b)
    assert 1 <= len(kept) <= 3
    assert not truncate_hunks(kept, hunk_char_limit("manual"))[1]


def test_empty_export_is_rejected_against_real_base(tmp_path):
    """Una exportación vacía (como la de la Ley 19.886 del 17-10-2026) no se lee como derogación."""
    base = (HISTORY / "ley-compras-publicas" / "2026-02-05.pdf").read_bytes()
    empty = make_pdf([[]])
    cfg = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / uuid.uuid4().hex))
    c = build_container(cfg, connectors=FixedRegistry(QueueConnector([empty])), analyzer=MockAnalyzer())
    c.repo.put_source(simple_source("ley", "MANUAL"))
    assert c.pipeline.run("ley", fetched=FetchResult(base, "x", "2026-02-05")).outcome == "INITIAL_SNAPSHOT"
    assert c.pipeline.run("ley").outcome == "DOCUMENT_REJECTED"
    assert c.repo.get_source("ley").latest_version_label == "v1"
