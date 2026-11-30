from __future__ import annotations

import json
from pathlib import Path

import pytest
from flywheel.console import index
from flywheel.console.index import methods
from flywheel.console.index.methods import Line, MethodsError, Note
from flywheel.console.paths import ConsolePaths

REPO = Path(__file__).resolve().parents[4]


def _note(text: str, quote: str, source: str = "docs/x.md", nid: str = "demo") -> Note:
    return Note(
        nid,
        {"vi": "Ghi chú", "en": "Note"},
        {"vi": ("ghi chú",), "en": ("note",)},
        (Line(text, source, (quote,)),),
    )


@pytest.fixture
def docs(fw: ConsolePaths) -> ConsolePaths:
    d = fw.repo / "docs"
    d.mkdir()
    (d / "x.md").write_text("# X\n\nMỗi vòng gồm 12 bước:\nChạy policy trên\n90 điều kiện.\n")
    return fw


def test_seed_quotes_all_occur_in_their_docs() -> None:
    paths = ConsolePaths(repo=REPO, fw_root=REPO / "fwdata")
    assert methods.verify(paths) == []
    notes = methods.load(paths)
    assert len(notes) >= 20
    assert {"levels", "psi0", "run-m-recipe", "scorer-versions", "deid", "pipeline-6",
            "agent-qa", "holdout-gate"} <= {n.id for n in notes}  # fmt: skip
    for n in notes:
        for ln in n.lines:
            assert ln.source.startswith("docs/") or ln.source == "CLAUDE.md"


def test_good_quote_passes_with_whitespace_normalised(docs: ConsolePaths) -> None:
    note = _note("Chạy policy trên 90 điều kiện.", "Chạy policy trên 90 điều kiện.")
    assert methods.check(docs, [note]) == []


def test_bad_quote_fails_with_entry_id(docs: ConsolePaths) -> None:
    note = _note("Mỗi vòng gồm 12 bước.", "Mỗi vòng gồm 13 bước:", nid="loop-steps")
    bad = methods.check(docs, [note])
    assert len(bad) == 2  # the quote, and 12 is then in no quote
    assert all(b.startswith("seed/methods.yaml: loop-steps: line 1:") for b in bad)
    assert "quote not in docs/x.md" in bad[0]


def test_number_must_come_from_the_quote(docs: ConsolePaths) -> None:
    bad = methods.check(docs, [_note("Mỗi vòng gồm 14 bước.", "Mỗi vòng gồm 12 bước:")])
    assert bad == ["seed/methods.yaml: demo: line 1: number not in its quotes: ['14']"]


@pytest.mark.parametrize(
    "text",
    ["Run N train trên cảnh đồ gá.", "Story DA-50 có số này.", "Cảnh tray-s1yaw.",
     "Thi lại của C70_R1.", "Thi lại của c70r1."],
)  # fmt: skip
def test_excluded_names_fail(docs: ConsolePaths, text: str) -> None:
    bad = methods.check(docs, [_note(text, "Mỗi vòng gồm 12 bước:")])
    assert any("names a" in b and b.startswith("seed/methods.yaml: demo:") for b in bad)


def test_dat_before_a_count_fails(docs: ConsolePaths) -> None:
    bad = methods.check(docs, [_note("Policy đạt 12 bước.", "Mỗi vòng gồm 12 bước:")])
    assert bad == ["seed/methods.yaml: demo: line 1: 'đạt' before a count"]


def test_source_outside_docs_fails(docs: ConsolePaths) -> None:
    (docs.repo / "configs").mkdir()
    (docs.repo / "configs" / "a.yaml").write_text("lr: 1e-4\n")
    bad = methods.check(docs, [_note("lr 1e-4", "lr: 1e-4", source="configs/a.yaml")])
    assert bad == [
        "seed/methods.yaml: demo: line 1: source configs/a.yaml is not under docs/ or CLAUDE.md"
    ]


def test_build_fails_naming_file_and_entry(
    docs: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = _note("Mỗi vòng gồm 12 bước.", "Mỗi vòng gồm 13 bước:", nid="loop-steps")
    monkeypatch.setattr(methods, "load", lambda paths: [bad])
    with pytest.raises(MethodsError, match=r"seed/methods\.yaml: loop-steps: line 1: quote not in"):
        index.build_all(docs)
    assert not docs.index.exists()  # the failed build left nothing behind


def test_build_writes_checked_notes(docs: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    good = _note("Mỗi vòng gồm 12 bước.", "Mỗi vòng gồm 12 bước:")
    monkeypatch.setattr(methods, "load", lambda paths: [good])
    counts = index.build_all(docs)
    assert counts["methods"] == {"notes": 1, "lines": 1}
    doc = json.loads((docs.index / "methods.json").read_text())
    assert doc["notes"][0]["lines"] == [{"text": "Mỗi vòng gồm 12 bước.", "source": "docs/x.md"}]
    assert "quote" not in json.dumps(doc["notes"])


def test_repo_without_docs_writes_no_notes(fw: ConsolePaths) -> None:
    index.build_all(fw)
    doc = json.loads((fw.index / "methods.json").read_text())
    assert doc["notes"] == [] and doc["skipped"]


def test_real_seed_builds(tmp_path: Path) -> None:
    paths = ConsolePaths(repo=REPO, fw_root=tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    counts = methods.build(paths, out)
    doc = json.loads((out / "methods.json").read_text())
    assert counts["notes"] == len(doc["notes"]) >= 20
    assert [n["id"] for n in doc["notes"] if n["needs_po_review"]] == ["team-roles"]
