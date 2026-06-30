from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from agent_notes.config import Settings
from agent_notes.notes import NoteStore


@pytest.fixture
def tmp_settings(tmp_path: Path) -> Settings:
    s = Settings(
        data_dir=tmp_path,
        jwt_secret="test-secret",
        jwt_expires_min=60,
        llm_provider="mock",
        llm_model="claude-sonnet-4-6",
        maintain_interval=0,
        cors_origins="",
    )
    s.ensure_dirs()
    return s


@pytest.fixture
def store(tmp_settings: Settings) -> NoteStore:
    return NoteStore(
        db_path=tmp_settings.db_path,
        files_dir=tmp_settings.files_dir,
    )
