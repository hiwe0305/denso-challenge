"""Chat test of 28/11/2026 (59 scenarios on master efae32d7): eleven answers that were wrong or
short, each fixed where the cause was (routing, a lookup missing data the index has, datasets)."""
# ruff: noqa: E501  (questions, rows and cards stay on one line each)

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm, registry, tools_round
from flywheel.console.paths import ConsolePaths
from test_analysis import _body, _hosted, _two_rounds

M_CARD = """schema: dataset-card/1
id: da48.M
alias: tray.cut.jig2.l12.p8.20261125
status: current
superseded_by: []
task: tray
kind: cut
scene: {jig: jig2}
counts: {episodes: 1037, frames: 948639, hours: 5.27}
quality:
  qa_decisions: {kept: 1037, dropped: 143}   # place error <= 3 cm
  known_issues: []
lineage:
  parents: [tray_s1_bfbdcbcf719e, tray_s1_hidden000000]
  parts: [{release: tray_s1_bfbdcbcf719e, n: 356}, {release: tray_s1_8631ace9b1b3, n: 142}, {release: tray_s1place_a1797e480160, n: 377}, {release: tray_s1place_56e6d006d8d1, n: 162}]
  story: DA-48
"""


def _rows(idx: ConsolePaths, *extra: dict[str, Any]) -> None:
    p = idx.index / "catalog.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    c["rows"] += list(extra)
    p.write_text(json.dumps(c), encoding="utf-8")


def _card(idx: ConsolePaths, name: str, text: str) -> str:
    path = idx.fw_root / "datasets" / "_cards" / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return f"fwdata/datasets/_cards/{name}.yaml"


def _set_m(idx: ConsolePaths) -> None:
    parts = [("tray_s1_bfbdcbcf719e", 420), ("tray_s1_8631ace9b1b3", 175), ("tray_s1place_a1797e480160", 431), ("tray_s1place_56e6d006d8d1", 181)]
    _rows(idx, {"id": "M", "name": "M", "title": "Tray S1 cut M", "data_type": "synthetic S1", "task": "tray", "episodes": 1037, "status": "current",
                "aliases": ["M", "da48.M"], "parents": [p for p, _ in parts], "children": [], "qa": "1037 kept, 143 dropped", "card": _card(idx, "da48.M", M_CARD)},
          *({"id": p, "name": p, "title": p, "data_type": "synthetic S1", "task": "tray", "episodes": n, "status": "current", "aliases": [], "parents": [], "children": ["M"]} for p, n in parts))  # fmt: skip


def _turn(q: str, rnd: str, route: str, monkeypatch: pytest.MonkeyPatch, mode: str = "ask") -> list[tuple[str, Any]]:
    _hosted(monkeypatch)

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        yield "end", ("Trả lời.", [], 1, 1)

    monkeypatch.setattr(llm, "generate", gen)
    body = _body(q, rnd, mode=mode)
    body["context"]["route"] = route
    return list(llm.events(body))


# ------------------------------------------------------------------ group 1: the lookup chosen
def test_m2_shorthand_and_a_lower_case_run_read_as_the_result_of_run_m(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    assert tools_round.normalize_question("kq run m sao r") == "kết quả run M sao r"
    assert registry.forced_tools(tools_round.normalize_question("kq run m sao r"), "#/home") == ["round_report"]
    # a lone "m" is another word; a hidden run stays as written (case-sensitive ids, never upper-cased)
    assert tools_round.normalize_question("m có ổn ko") == "m có ổn không"
    assert tools_round.normalize_question("lượt m và bản m") == "lượt M và bản M"
    assert tools_round.normalize_question("run n thì sao") == "run n thì sao"
    evs = _turn("kq run m sao r", "r1", "#/home", monkeypatch)
    start = next(d for e, d in evs if e == "trace_start")
    assert start["tools_forced"] == ["round_report"] and start["round"] == "jig-r1"
    assert [d["name"] for e, d in evs if e == "tool_result"] == ["round_report"]


@pytest.mark.parametrize(
    ("route", "q", "tool"),
    [
        ("#/cost", "Trang này đang cho tôi thấy gì?", "ledger_query"),
        ("#/data/M", "Giải thích bộ dữ liệu này cho tôi", "dataset_stats"),
        ("#/data", "Trang này đang hiển thị những gì?", "catalog_search"),
        ("#/runs", "Trang này nói gì?", "train_progress"),
        ("#/diagnose", "Màn hình này cho thấy gì?", "round_diagnosis"),
        ("#/loop", "What does this page show?", "round_diagnosis"),
        ("#/eval", "Trang này cho thấy gì?", "round_report"),
        ("#/home", "Trang này cho thấy gì?", "round_report"),
    ],
)
def test_k1_k2_a_question_about_the_page_reads_that_page(idx: ConsolePaths, route: str, q: str, tool: str) -> None:
    _two_rounds(idx)
    assert registry.forced_tools(q, route) == [tool]


def test_k1_without_a_route_or_on_a_page_without_its_own_lookup_nothing_changes(idx: ConsolePaths) -> None:
    _two_rounds(idx)
    assert registry.forced_tools("Trang này đang cho tôi thấy gì?") == registry.forced_tools("Trang này đang cho tôi thấy gì?", None)
    assert registry.page_tool("#/qa") is None and registry.page_tool("#/sim") is None
    # a held run still gets its one fixed answer first, on any page
    assert registry.forced_tools("Trang này nói gì về C70_R1?", "#/cost") == ["round_report"]


def test_k2_an_open_dataset_reads_its_own_card(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    _set_m(idx)
    t = registry.call("dataset_stats", {}, {"route": "#/data/M", "lang": "vi"})["model"]
    assert "CARD | dataset=M | card=da48.M | alias=tray.cut.jig2.l12.p8.20261125 | status=current | kind=cut | story=DA-48 | episodes=1037" in t
    assert [ln for ln in t.splitlines() if ln.startswith("PART")] == [
        "PART | dataset=M | release=tray_s1_bfbdcbcf719e | episodes=356", "PART | dataset=M | release=tray_s1_8631ace9b1b3 | episodes=142",
        "PART | dataset=M | release=tray_s1place_a1797e480160 | episodes=377", "PART | dataset=M | release=tray_s1place_56e6d006d8d1 | episodes=162"]
    assert "QA_DECISIONS | dataset=M | kept=1037 | dropped=143" in t and "TRAINED_ON | dataset=M | run=M | round=jig-r1" in t
    # a parent that is not a presented catalog row is never named
    assert "tray_s1_hidden000000" not in t
    evs = _turn("Giải thích bộ dữ liệu này cho tôi", "jig-r1", "#/data/M", monkeypatch)
    assert [d["name"] for e, d in evs if e == "tool_result"] == ["dataset_stats"]
    assert evs[-1][0] == "done" and evs[-1][1]["unverified"] == []
