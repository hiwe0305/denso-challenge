from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test's datasets sit under tmp_path, which is the store root ($FW_ROOT)."""
    monkeypatch.setenv("FW_ROOT", str(tmp_path))
    return tmp_path
