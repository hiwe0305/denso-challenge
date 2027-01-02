"""Fixtures of the Console tests; the builders are in `helpers_console`."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from flywheel.console.paths import ConsolePaths
from helpers_console import make_lerobot, make_work, write_mp4


@pytest.fixture
def fw(tmp_path: Path) -> ConsolePaths:
    root = tmp_path / "fwdata"
    root.mkdir()
    return ConsolePaths(repo=tmp_path, fw_root=root)


@pytest.fixture
def lerobot(fw: ConsolePaths) -> Path:
    return make_lerobot(fw.fw_root / "cut" / "S70")


@pytest.fixture
def work(fw: ConsolePaths) -> Path:
    base = fw.fw_root / "vid"
    deid = write_mp4(base / "a.deid.mp4")
    raw = write_mp4(base / "b.mp4")
    return make_work(fw.fw_root / "pipeline" / "src_test", deid, raw)


@pytest.fixture
def lerobot_rows() -> Callable[[str], list[dict[str, Any]]]:
    return lambda rel: [{"id": "S70", "lerobot": rel}]
