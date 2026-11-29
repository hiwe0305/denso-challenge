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
    # today's lookup, then run M's own card (its focus, design §4)
    assert start["tools_forced"] == ["round_report", "run_card"] and start["round"] == "jig-r1"
    assert [d["name"] for e, d in evs if e == "tool_result"] == ["round_report", "run_card"]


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
    # the row's own line speaks of rule-layer counts only, so it never reads as "no QA decisions"
    assert "QA decisions=" not in t and "rule-layer QA counts=" in t
    # a parent that is not a presented catalog row is never named
    assert "tray_s1_hidden000000" not in t
    evs = _turn("Giải thích bộ dữ liệu này cho tôi", "jig-r1", "#/data/M", monkeypatch)
    # the dataset's own card, then the data_card skill's catalog lookup (design §5)
    assert [d["name"] for e, d in evs if e == "tool_result"] == ["dataset_stats", "catalog_search"]
    assert evs[-1][0] == "done" and evs[-1][1]["unverified"] == []


# ------------------------------------------------------------------ group 3: data the index has
def _story(idx: ConsolePaths, **keys: Any) -> dict[str, Any]:
    p = idx.index / "story.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    for k, v in keys.items():
        if k.startswith("jig_"):
            s["jig"][k[4:]] = v
        else:
            s[k] = v
    p.write_text(json.dumps(s), encoding="utf-8")
    return s


REPEATS = [{"repeat": 0, "n": 60, "successes": 47, "levels": {"1": {"n": 30, "successes": 26}, "2": {"n": 30, "successes": 21}}},
           {"repeat": 1, "n": 60, "successes": 47, "levels": {"1": {"n": 30, "successes": 28}, "2": {"n": 30, "successes": 19}}},
           {"repeat": 2, "n": 60, "successes": 42, "levels": {"1": {"n": 30, "successes": 23}, "2": {"n": 30, "successes": 19}}}]  # fmt: skip


def test_a7_a_question_about_the_repeats_gets_each_repeat_and_the_spread(idx: ConsolePaths) -> None:
    _two_rounds(idx)
    _story(idx, jig_outcomes=[{"run": "M", "relaxed": {"5.0": 136}, "repeats": REPEATS, "repeat_dist": {"1": [18, 11, 1, 0], "2": [10, 9, 11, 0]}}])
    q = "Kết quả của M có ổn định giữa 3 lượt lặp không?"
    assert tools_round.focus_of(q) == "repeats" and registry.forced_tools(q, "#/eval") == ["round_report"]
    t = registry.call("round_report", {}, {"task": "tray", "round": "jig-r1", "lang": "vi", "question": q})["model"]
    assert "REPEAT | run=M | repeat=2 | successes=42 | n=60 | rate=70,0 %" in t
    assert "REPEAT_LEVEL | run=M | repeat=0 | level=1 | successes=26 | n=30" in t and "REPEAT_LEVEL | run=M | repeat=2 | level=1 | successes=23 | n=30" in t
    assert "REPEAT_RANGE | run=M | repeats=3 | lowest=42 | highest=47 | difference=5" in t
    # repeat_dist index 0 is 3 of 3 (index/jig.py: bucket[3 - k_ok])
    assert "CONDITION_SPREAD | run=M | level=1 | conditions=30 | repeats=3 | succeeded_in_all=18 | succeeded_in_two=11 | succeeded_in_one=1 | succeeded_in_none=0" in t
    assert "RESULT | run=M | scope=cả task | successes=136" in t
    answer = "Ba lượt lặp: 47/60, 47/60 và 42/60 (chênh 5); mức 1: 18/30 điều kiện thành công cả 3 lượt."
    assert all(n["grounded"] for n in llm.ground(answer, t.splitlines()))


def test_f4_the_other_row_has_one_fixed_meaning_and_no_names(idx: ConsolePaths) -> None:
    _two_rounds(idx)
    _story(idx, ledger=[{"story": "DA-48", "label": "Train", "est_cu": None, "mea_cu": 56.15, "est_usd": None, "mea_usd": 5.61},
                        {"story": "other", "label": "Thí nghiệm khác (không trình bày)", "est_cu": 52.0, "mea_cu": 63.16, "est_usd": 5.19, "mea_usd": 6.31}])  # fmt: skip
    q = "Dòng 'Thí nghiệm khác (không trình bày)' trong chi phí là gì?"
    assert registry.forced_tools(q, "#/cost") == ["ledger_query"]
    t = registry.call("ledger_query", {}, {"lang": "vi"})["model"]
    assert "OTHER | label=Thí nghiệm khác (không trình bày) | meaning=chi phí của các thí nghiệm không trình bày ở bản demo, gộp thành một dòng | names=none given | breakdown=none given" in t
    assert "DA-50" not in t and "run N" not in t
    # a grouping the raw ledger cannot give falls back to the ledger by story, which holds the row
    k = registry.call("ledger_query", {"group_by": "kind"}, {"lang": "vi"})["model"]
    assert k.startswith("no raw ledger rows to group by kind; by story instead.") and "OTHER | label=" in k


def test_g3_a_planned_run_reads_the_next_step_that_names_it(idx: ConsolePaths) -> None:
    _two_rounds(idx)
    assert set(tools_round.planned_runs()) == {"K"}
    q = "Run K là gì, đã chạy chưa?"
    assert tools_round.names_planned(q) == ["K"] and registry.forced_tools(q, "#/home") == ["project_status"]
    t = registry.call("project_status", {}, {"task": "tray", "lang": "vi", "question": q})["model"]
    lines = t.splitlines()
    assert lines[1].startswith("NEXT | round=jig-r1 | text=Train run đối chứng K: 498 episode")
    assert "PLANNED_RUN | run=K | trained=no | in_a_round=no | step=Train run đối chứng K: 498 episode đầy đủ" in t
    # "k" in lower case, or K inside another word, is not the run
    assert registry.forced_tools("k thấy kết quả", "#/home") != ["project_status"] and tools_round.names_planned("K1 là gì") == []


def test_c4_a_deep_analysis_reads_the_documented_next_step(idx: ConsolePaths) -> None:
    _two_rounds(idx)
    q = "Phân tích chuyên sâu các lỗi của run M và hướng tiếp theo"
    deep = registry.call("round_report", {}, {"task": "tray", "round": "jig-r1", "lang": "vi", "question": q, "deep": True})["model"]
    assert "OPTION | text=Train run đối chứng K: 498 episode đầy đủ trên cùng cảnh, không có bản cắt." in deep
    assert "WEAK | run=M | level=2" in deep and "LIMITS | control_run=" in deep
    # a deep analysis of round 1 never offers a ticket closed or handled elsewhere (DA-38, DA-37 by DA-42)
    q1 = "Phân tích chuyên sâu các lỗi của vòng này và hướng tiếp theo"  # names no run: the round in the top bar
    r1 = registry.call("round_report", {}, {"task": "tray", "round": "r1", "lang": "vi", "question": q1, "deep": True})["model"]
    assert not [ln for ln in r1.splitlines() if ln.startswith("OPTION | text=") and "DA-3" in ln]


def test_d3_the_training_row_names_the_gpu_of_its_session(idx: ConsolePaths) -> None:
    _two_rounds(idx)
    _story(idx, jig_runs=[{"branch": "M", "job": "da48-ft-m-s0", "ckpt_step": 100000, "max_steps": 100000, "step": 99999}],
           colab_sessions=[{"session": "da48-m", "gpu": "L4", "state": "stopped", "cap": 30.0, "beat": "2026-11-26T04:21:35Z"},
                           {"session": "da34-c-70", "gpu": "A100", "state": "stopped", "beat": "2026-11-11T14:45:00Z"}])  # fmt: skip
    q = "Run M train bao nhiêu bước, trên GPU gì và tốn bao nhiêu?"
    assert registry.forced_tools(q, "#/runs") == ["train_progress"]
    t = registry.call("train_progress", {}, {"task": "tray", "round": "jig-r1", "lang": "vi", "question": q})["model"]
    assert "RUN | round=jig-r1 | run=M | role=bản gốc | steps=100000/100000 | state=xong | machine=Colab | gpu=L4" in t


SESSIONS = [{"session": "da48-m", "gpu": "L4", "state": "stopped", "cap": 30.0, "beat": "2026-11-26T04:21:35Z"},
            {"session": "da34-b-all", "gpu": "A100", "state": "stale", "cap": 82.0, "beat": "2026-11-12T02:00:20Z"},
            {"session": "da34-c70r1", "gpu": "A100", "state": "stopped", "cap": 100.0, "beat": "2026-11-12T17:18:08Z"},
            {"session": "da50-ft-n-s0", "gpu": "L4", "state": "stopped", "beat": "2026-11-28T01:00:00Z"}]  # fmt: skip


def test_i2_running_jobs_read_the_colab_sessions_with_their_last_heartbeat(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    _story(idx, colab_sessions=SESSIONS, jig_active_sessions=[])
    q = "Hiện có job hay phiên Colab nào đang chạy không?"
    assert registry.forced_tools(q, "#/jobs") == ["colab_sessions"] and registry.page_tool("#/jobs") == "colab_sessions"
    t = registry.call("colab_sessions", {}, {"lang": "vi"})["model"]
    head = t.splitlines()[0]
    assert head.startswith("SESSIONS | listed=2 | any_running=no | stale=1 | stopped=1 | latest_beat=2026-11-26T04:21:35Z | active_sessions_in_index=0 | index_built=")
    assert "SESSION | name=da48-m | gpu=L4 | state=stopped | last_beat=2026-11-26T04:21:35Z | cap_cu=30.0" in t
    assert "STATE_NOTE | stale=không còn nhịp từ mốc last_beat, không tính là đang chạy" in t
    # a held run's session and a hidden run's session are never named
    assert "c70r1" not in t and "da50" not in t
    # the tool reads the index only: a hosted model may use it
    assert registry.usable("colab_sessions")
    evs = _turn(q, "jig-r1", "#/jobs", monkeypatch)
    assert [d["name"] for e, d in evs if e == "tool_result"] == ["colab_sessions"]
    assert next(d for e, d in evs if e == "tool_result")["label"] == "Phiên Colab"


# ------------------------------------------------------------------ group 4: datasets
S70_CARD = """schema: dataset-card/1
id: round-c70.S70
alias: tray.cut.zone1.l12.p5.20261112
status: superseded
superseded_by: [tray_s1_bfbdcbcf719e]
kind: cut
counts: {episodes: 425, frames: 603915, hours: 3.36}
quality:
  qa_decisions: {kept: 425}
  known_issues: [Stats copied from ALL, not recomputed]
lineage:
  parents: [cut-all-zone1.ALL]
  parts: [{release: tray_s1_41899efb4b27, n: 301}, {release: tray_s1_4a8f4a8c6a8d, n: 124}]
  story: DA-34
"""


def test_e5_the_lineage_of_a_set_gives_its_own_card(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    from flywheel.console.chat import tools_data

    row = {"data_type": "synthetic S1", "task": "tray", "status": "superseded", "children": []}
    p = idx.index / "catalog.json"  # the fixture's own S70 and ALL rows have no card
    c = json.loads(p.read_text(encoding="utf-8"))
    c["rows"] = [r for r in c["rows"] if r["id"] not in ("S70", "ALL")]
    p.write_text(json.dumps(c), encoding="utf-8")
    _rows(idx, {**row, "id": "ALL", "name": "ALL", "title": "ALL", "episodes": 606, "aliases": ["ALL", "cut-all-zone1.ALL"], "parents": []},
          {**row, "id": "S70", "name": "S70", "title": "S70", "episodes": 425, "aliases": ["S70", "round-c70.S70"], "parents": ["ALL"],
           "card": _card(idx, "round-c70.S70", S70_CARD)},
          *({**row, "id": p, "name": p, "title": p, "episodes": 1, "aliases": [], "parents": []}
            for p in ("tray_s1_41899efb4b27", "tray_s1_4a8f4a8c6a8d", "tray_s1_bfbdcbcf719e")))  # fmt: skip
    runs = [{"id": "C_70", "train_set": "S70"}, {"id": "B_70", "train_set": "S70"}, {"id": "C70_R1", "train_set": "S70"}]
    monkeypatch.setattr(tools_round, "manifest", lambda: {"rounds": [{"id": "tray-r1", "runs": runs}]})
    monkeypatch.setattr(tools_round, "held_runs", lambda: ["C70_R1"])
    text = tools_data.lineage({"dataset_id": "S70", "direction": "up"}, {"lang": "vi"})["model"]
    lines = text.splitlines()
    assert lines[0].startswith("lineage of S70 (up):")
    assert any(x.startswith("CARD | dataset=S70 | card=round-c70.S70") and "episodes=425" in x for x in lines)
    assert "PART | dataset=S70 | release=tray_s1_41899efb4b27 | episodes=301" in lines
    parent = next(x for x in lines if x.startswith("PARENT"))
    assert "parent=ALL" in parent and "parent_episodes=606" in parent and "share_of_parent=70,1 %" in parent
    trained = [x for x in lines if x.startswith("TRAINED_ON")]
    assert trained == ["TRAINED_ON | dataset=S70 | run=C_70 | round=tray-r1", "TRAINED_ON | dataset=S70 | run=B_70 | round=tray-r1"]
    assert "C70_R1" not in text


def test_e4_eval_condition_sets_are_counted_apart_from_the_datasets(idx: ConsolePaths) -> None:
    from flywheel.console.chat import tools_data

    row = {"data_type": "synthetic S1x", "task": "tray", "status": "current", "aliases": [], "parents": [], "children": []}
    _rows(idx, {**row, "id": "M", "name": "M", "title": "M", "episodes": 1037, "group": "s1", "story": "DA-48"},
          {**row, "id": "tray_s1_8631ace9b1b3", "name": "a", "title": "a", "episodes": 175, "group": "s1", "story": "DA-41"},
          {**row, "id": "evalset-rp_a04c", "name": "e", "title": "e", "episodes": 270, "group": "eval", "kind": "eval conditions"})  # fmt: skip
    args = {"data_type": "s1x", "status": "current", "limit": 100}
    text = tools_data.catalog_search(args, {"lang": "vi"})["model"]
    head, *body = text.splitlines()
    assert head == "2 datasets match; showing the first 2."
    assert [x.split(" | ")[0] for x in body if x.startswith("id=")] == ["id=M", "id=tray_s1_8631ace9b1b3"]
    assert "story=DA-41" in text
    assert body[-1].startswith("EVAL_SETS | count=1 | ids=evalset-rp_a04c")
    # a question about eval sets lists them as the rows themselves
    asked = tools_data.catalog_search({**args, "q": "evalset"}, {"lang": "vi"})["model"]
    assert asked.startswith("1 datasets match") and "id=evalset-rp_a04c" in asked and "EVAL_SETS" not in asked
