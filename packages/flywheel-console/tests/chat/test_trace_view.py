# ruff: noqa: E501  (expected view lines stay on one line each)
"""The readable content of each step of "Quá trình suy luận" (chat/trace_view.py, Hiếu 29/11/2026):
sentences built from the trace, never raw rows, JSON, section names or key=value, and through the
answer's guards: a held result rewritten, a hidden run's line gone, a model name masked."""

from __future__ import annotations

import re
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import held_guard, tools_round, trace_view
from flywheel.console.paths import ConsolePaths
from test_critique import HEAD, ONE_ISSUE, RANK_1, REVISED, WRONG_RUN, _run

W5 = tools_round.WITHHELD[0]
KNOWN = ["C_ALL", "C_70", "B_ALL", "B_70", "M"]
COMPARE60 = "\n".join([
    "COMPARE60 | n=60 | runs=C_ALL,C_70,B_ALL,B_70,M | standard_cm=5 | relaxed_cm=7,5,10,15,20 | comparable=no",
    "RULE | relaxed=thành công, hoặc Đặt lệch với khoảng cách ≤ ngưỡng",
    *[f"RUN | run={r} | round={'tray-jig-r1' if r == 'M' else 'tray-r1'}" for r in KNOWN],
    *[f"MEASURE | measure={m} | C_ALL=5/60 | C_70=10/60 | B_ALL=6/60 | B_70=7/60 | M=47/60"
      for m in ("Thành công (chuẩn 5 cm)", "Nới ≤ 7,5 cm", "Nới ≤ 10 cm", "Nới ≤ 15 cm", "Nới ≤ 20 cm", "Tới bàn B")],
    *[f"ORDER | round=tray-r1 | cm={c} | order=C_70 > B_70 > B_ALL > C_ALL" for c in ("5", "7,5", "10", "15", "20")],
    *[f"DEVIATION | run={r} | dist_p50_cm=2,08" for r in KNOWN],
])  # fmt: skip
REPORT = "\n".join([
    "ROUND | id=tray-jig-r1 | title=Bê khay | run=M | n=180",
    "RESULT | run=M | scope=cả task | successes=136 | n=180 | rate=75,6 % | ci=70,0–81,1",
    "LEVEL | run=M | level=1 | successes=77 | n=90", "LEVEL | run=M | level=2 | successes=59 | n=90",
    "PLACE_STEP | run=M | passed=161 | n=180",
])  # fmt: skip


def _guard(**kw: Any) -> trace_view.Guard:
    return trace_view.Guard(held_fix=lambda s: held_guard.fix(s, ["C70_R1"], W5), hidden=lambda s: bool(re.search(r"\bjig-n\b|\brun N\b", s)),
                            names={"MEASURE", "RESULT", "ORDER", "COMPARE60"}, **kw)  # fmt: skip


def _flat(view: dict[str, Any]) -> str:
    return "\n".join([*view.get("lines", []), *(f"{p['before']} {p['after']} {p['why']}" for p in view.get("pairs", [])), view.get("text", "")])


def _raw(text: str) -> list[str]:
    """What the box must never show: key=value, an UPPER_CASE section name, a JSON brace."""
    return re.findall(r"\b\w+=\S+|\b(?:MEASURE|RESULT|ORDER|COMPARE60|DEVIATION|ROUND|LEVEL)\b|[{}]", text)


# ------------------------------------------------------------------ the builders
def test_understanding_is_sentences_with_the_lookups_planned() -> None:
    u = {"question": "M đặt khay thế nào so với vòng 1?", "sub_questions": ["M thành công bao nhiêu lượt?", "Nới ngưỡng thì sao?"],
         "objects": {"runs": ["M", "C_70"], "levels": [], "seeds": [], "rounds": ["tray-jig-r1"]}, "data_needed": ["bảng 60 lượt"]}  # fmt: skip
    v = trace_view.understand_view(u, ["Báo cáo vòng", "So sánh 60 lượt"], _guard())
    assert v["lines"] == [
        "Câu hỏi: M đặt khay thế nào so với vòng 1?",
        "Gồm các ý: M thành công bao nhiêu lượt; Nới ngưỡng thì sao.",
        "Đối tượng: run M, run C_70, vòng tray-jig-r1.",
        "Cần dữ liệu: bảng 60 lượt.",
        "Định tra: Báo cáo vòng, So sánh 60 lượt.",
    ]
    assert _raw(_flat(v)) == []


def test_a_lookup_is_one_readable_line() -> None:
    g = _guard()
    assert trace_view.tool_gist("compare_runs_60", COMPARE60, KNOWN, g) == "bảng 60 lượt: 5 run × 6 chỉ số, độ lệch, thứ tự trong vòng ở 5 ngưỡng"
    assert trace_view.tool_gist("round_report", REPORT, KNOWN, g) == "vòng tray-jig-r1 · 1 run (M): kết quả theo mức, kết quả, bước đặt"
    missing = "MISSING | round=tray-r1 | missing=per-rollout rows | index_has=chỉ vòng tray-jig-r1"
    assert trace_view.tool_gist("rollouts", missing, KNOWN, g) == "vòng tray-r1 không có dữ liệu từng lượt"
    assert trace_view.tool_gist("x", "", KNOWN, g) == "không có dòng nào"
    en = trace_view.tool_gist("compare_runs_60", COMPARE60, KNOWN, g, "en")
    assert en == "60-rollout table: 5 runs × 6 measures, deviation, order in the round at 5 thresholds"
    # one of a thing is singular in English (live EN turn on 4197, 29/11: "1 runs", "cut 1 lines")
    assert trace_view.tool_gist("round_report", REPORT, KNOWN, g, "en").startswith("round tray-jig-r1 · 1 run (M): ")
    assert trace_view.tool_gist("x", "ROW | a=1", KNOWN, g, "en") == "1 row"
    assert trace_view._en(1, "line", "lines") == "1 line" and trace_view._en(2, "line", "lines") == "2 lines"
    for gist in (trace_view.tool_gist("compare_runs_60", COMPARE60, KNOWN, g), trace_view.tool_gist("round_report", REPORT, KNOWN, g)):
        assert _raw(gist) == [], gist


def test_a_lookup_never_names_a_run_the_seed_does_not_show() -> None:
    rows = "RESULT | run=C_70 | successes=10 | n=60\nRESULT | run=C70_R1 | successes=12 | n=60\nRESULT | run=N | successes=50 | n=60"
    gist = trace_view.tool_gist("round_report", rows, KNOWN, _guard())
    assert gist == "1 run (C_70): kết quả" and "C70_R1" not in gist and "12" not in gist


def test_the_draft_shows_collapsed_through_the_guards() -> None:
    draft = "\n".join([
        "**Kết luận:** M có 47/60 lượt thành công theo dòng MEASURE.",
        "- C70_R1 đạt 12/60 khi thi lại.",
        "- Run N có 50/60 trên jig-n.",
        "- Câu trả lời do Nemotron viết.",
        "- C_70 có 10/60.",
    ])  # fmt: skip
    v = trace_view.draft_view(draft, 4, _guard())
    assert v["lines"] == ["Bản nháp có 4 số, chưa gửi."]
    text = v["text"]
    assert "Kết luận: M có 47/60 lượt thành công theo dòng." in text and "- C_70 có 10/60." in text  # the answer's own scrub
    assert "12/60" not in text and W5 in text  # the re-test count never shows: the W5 sentence stands there
    assert "50/60" not in text and "jig-n" not in text and "Nemotron" not in text and "MEASURE" not in text


def test_a_review_point_is_claim_problem_fix_with_its_source() -> None:
    issues = [{"claim": "M: 50/60 lượt mang khay tới bàn B", "problem": "50/60 là số của C_70.", "fix": "Ghi 58/60 của M.", "source": "code"},
              {"claim": "M đứng đầu", "problem": "Xếp hạng giữa hai vòng.", "fix": "Bỏ câu.", "source": "review"},
              {"claim": "C70_R1 có 12/60", "problem": "Số thi lại.", "fix": "Bỏ.", "source": "review"}]  # fmt: skip
    v = trace_view.critique_view(issues, _guard())
    assert v["lines"][:3] == [
        "3 điểm cần sửa.",
        "“M: 50/60 lượt mang khay tới bàn B” → 50/60 là số của C_70. → Sửa: Ghi 58/60 của M. (kiểm bằng mã)",
        "“M đứng đầu” → Xếp hạng giữa hai vòng. → Sửa: Bỏ câu. (người soát)",
    ]
    assert "12/60" not in _flat(v)
    assert trace_view.critique_view([], _guard(), review=False)["lines"] == [
        "Không thấy điểm nào sai.", "Người soát không trả lời kịp; chỉ có phần kiểm bằng mã."]


def test_each_cut_line_is_before_after_with_its_reason() -> None:
    revised = "**Kết luận:** M có 47/60.\n- M vẫn đứng đầu ở mọi ngưỡng; C_70 có 10/60.\n- M: 50/60 lượt mang khay tới bàn B.\n- C_70 có 10/60."
    final = "**Kết luận:** M có 47/60.\n- C_70 có 10/60.\n- C_70 có 10/60."
    issues = [{"line": "- M vẫn đứng đầu ở mọi ngưỡng; C_70 có 10/60.", "problem": "Xếp hạng giữa hai vòng."},
              {"line": "- M: 50/60 lượt mang khay tới bàn B.", "problem": "50/60 là số của C_70."}]  # fmt: skip
    v = trace_view.revise_view(["M: 50/60 lượt mang khay tới bàn B"], revised, final, issues, _guard())
    assert v["lines"] == ["Đã viết lại theo 1 điểm phản biện.", "Mã kiểm lại bản đã sửa và cắt 2 dòng:"]
    assert v["pairs"] == [
        {"before": "- M vẫn đứng đầu ở mọi ngưỡng; C_70 có 10/60.", "after": "- C_70 có 10/60.", "why": "Xếp hạng giữa hai vòng."},
        {"before": "- M: 50/60 lượt mang khay tới bàn B.", "after": "(bỏ cả dòng)", "why": "50/60 là số của C_70."},
    ]
    assert "pairs" not in trace_view.revise_view([], final, final, [], _guard())


def test_a_quick_answer_shows_its_number_checks() -> None:
    nums = [{"text": "136/180", "grounded": True}, {"text": "75,6 %", "grounded": True}, {"text": "95 %", "grounded": False}]
    found = [{"claim": "M cao nhất", "problem": "Xếp hạng giữa hai vòng.", "source": "code"}]
    v = trace_view.checks_view(nums, ["95 %"], found, _guard())
    assert v["lines"] == ["Đối chiếu 3 số với dữ liệu tra cứu: 2 khớp.", "Chưa kiểm được: 95 %.", "“M cao nhất” → Xếp hạng giữa hai vòng. (kiểm bằng mã)"]
    assert trace_view.checks_view(nums[:2], [], [], _guard(), "en")["lines"] == ["Checked 2 numbers against the lookups: 2 match.", "No banned wording."]


def test_the_fix_pass_view_says_what_was_rewritten_and_dropped() -> None:
    assert trace_view.fix_view(["24"], [], 0, None, _guard())["lines"] == [
        "Số chưa kiểm chứng ở bản đầu: 24.", "Viết lại các câu chứa các số đó từ dữ liệu tra cứu.", "Mọi số đã khớp dữ liệu tra cứu."]
    assert trace_view.fix_view(["24", "8"], ["24"], 1, None, _guard(), "en")["lines"] == [
        "Unverified in the first answer: 24, 8.", "Rewrote the sentences holding them from the lookups.", "Still unverified: 24.",
        "Dropped 1 sentence with an unverified number."]
    failed = trace_view.fix_view(["24"], ["24"], 2, "timeout", _guard())["lines"]
    assert failed[1] == "Không viết lại được; bản đầu chỉ được kiểm bằng mã." and failed[-1] == "Bỏ 2 câu chứa số chưa kiểm chứng."


# ------------------------------------------------------------------ on the turn's events
def test_a_deep_turn_sends_a_readable_view_on_every_step(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, _, _ = _run(idx, monkeypatch, review=ONE_ISSUE)
    steps = {d["kind"]: d["view"] for e, d in evs if e == "step"}
    assert list(steps) == ["understand", "draft", "critique", "revise"]
    assert "Định tra: " in steps["understand"]["lines"][-1] and not any("run N" in x for x in steps["understand"]["lines"])
    assert steps["draft"]["text"] and RANK_1 in steps["draft"]["text"] and WRONG_RUN in steps["draft"]["text"]
    crit = steps["critique"]["lines"]
    assert crit[0].endswith(" điểm cần sửa.") and any(x.endswith("(kiểm bằng mã)") for x in crit) and crit[-1].endswith("(người soát)")
    gists = [d["gist"] for e, d in evs if e == "tool_result"]
    assert gists and all(isinstance(x, str) and x for x in gists)
    for kind, v in steps.items():  # the draft is the model's own text, shown as it was written
        assert kind == "draft" or _raw(_flat(v)) == [], v
    assert all(_raw(x) == [] for x in gists), gists


def test_a_quick_turn_sends_lookups_and_checks(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, _, _ = _run(idx, monkeypatch, mode="ask", draft=f"{HEAD}\n{WRONG_RUN}")
    [checks] = [d for e, d in evs if e == "step" and d["kind"] == "checks"]
    assert checks["view"]["lines"][0].startswith("Đối chiếu ")
    # the number on the wrong run goes to the fix pass (1/12/2026): its view names it, and the
    # checks of the corrected answer come after it
    [fix] = [d for e, d in evs if e == "step" and d["kind"] == "fix"]
    assert fix["view"]["lines"][0].startswith("Số chưa kiểm chứng ở bản đầu: ") and "50" in fix["view"]["lines"][0]
    assert fix["view"]["lines"][-1] == "Bỏ 1 câu chứa số chưa kiểm chứng."
    assert _raw(_flat(fix["view"])) == [] and _raw(_flat(checks["view"])) == []
    assert [d["gist"] for e, d in evs if e == "tool_result"]


def test_the_revised_view_comes_from_the_trace(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, _, rec = _run(idx, monkeypatch, review=ONE_ISSUE, revise=REVISED.replace("58/60", "50/60"))
    [rv] = [d for e, d in evs if e == "step" and d["kind"] == "revise"]
    assert rv["dropped"] == rec["revise"]["dropped"]  # the record is as it was
    pairs = rv["view"].get("pairs", [])
    assert [p["before"] for p in pairs] == rec["revise"]["dropped"] + rec["revise"].get("cut", [])
    assert all(p["after"] == "(bỏ cả dòng)" for p in pairs if p["before"] in rec["revise"]["dropped"])
