from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Einstellungen nie ins echte %APPDATA% schreiben."""
    monkeypatch.setenv("BLATT_CONFIG_DIR", str(tmp_path / "config"))
