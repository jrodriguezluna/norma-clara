from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("APP_MODE", "local")
os.environ.setdefault("BEDROCK_MODE", "mock")

from norma.config import Settings  # noqa: E402
from norma.container import build_container  # noqa: E402
from norma.demo import upsert_sources  # noqa: E402
from norma.sources_file import load_sources_file  # noqa: E402

from .helpers import SAMPLE_SOURCES, SAMPLES  # noqa: E402


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_mode="local",
        bedrock_mode="mock",
        local_data_dir=str(tmp_path / "local_data"),
        samples_dir=str(SAMPLES),
        demo_reset_cooldown_s=60,
        manual_check_cooldown_s=0,
    )


@pytest.fixture
def container(settings: Settings):
    return build_container(settings)


@pytest.fixture
def seeded(container):
    upsert_sources(container.repo, load_sources_file(SAMPLE_SOURCES, owner_email="owner@example.com"))
    return container
