"""scripts/repo/check_links.py on a throwaway folder of Markdown files."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "repo"))

import check_links  # noqa: E402


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "there.md").write_text("here", encoding="utf-8")
    monkeypatch.setattr(check_links, "ROOT", tmp_path)
    return tmp_path / "page.md"


def test_a_placeholder_in_a_template_is_not_a_link(
    page: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page.write_text("copy it as [left](<video_left>) · [ok](there.md)", encoding="utf-8")
    assert check_links.main() == 0
    assert capsys.readouterr().out == "0 broken link(s)\n"


@pytest.mark.parametrize("target", ["gone.md", "<gone.md>", "<docs/gone>", "gone"])
def test_a_missing_file_is_still_reported(
    target: str, page: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page.write_text(f"see [it]({target})", encoding="utf-8")
    assert check_links.main() == 1
    assert f"BROKEN page.md: {target}" in capsys.readouterr().out


def test_a_bracketed_path_that_exists_is_fine(page: Path) -> None:
    page.write_text("see [it](<there.md>)", encoding="utf-8")
    assert check_links.main() == 0
