"""Self-critique of a deep answer (design 29/11/2026 §6, §6.1): A understand, C draft (not sent),
D critique (code checks and a reviewer), E revise (the only text streamed); the code checks on a
quick answer. The model is a fake that answers by the system prompt of each call."""
# ruff: noqa: E501  (answers, rows and questions stay on one line each)

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import critique, held_guard, llm, tools_round
from flywheel.console.paths import ConsolePaths
from test_analysis import _body, _hosted, _two_rounds
from test_compare60 import _with_ladder

R2 = "Kết quả so sánh 60 lượt cho thấy gì về chất lượng đặt khay của M so với các run vòng 1, và khi nới ngưỡng thì thứ hạng có đổi không?"
RANK_1 = "- M vẫn giữ vị trí cao nhất ở mọi ngưỡng."
RANK_2 = "- M vẫn đứng đầu ở mọi ngưỡng … thứ hạng không đổi."  # a real R2 answer
WRONG_RUN = "- M: 50/60 lượt mang khay tới bàn B."  # 50/60 is C_70's
HEAD = "**Kết luận:** Trên 60 lượt, M: 47/60 lượt thành công (78,3 %); C_70: 10/60 (16,7 %)."
TABLE = "| Chỉ số | C_70 | M |\n|---|---|---|\n| Thành công (chuẩn 5 cm) | 10/60 (16,7 %) | 47/60 (78,3 %) |"
TAIL = "**Giới hạn**\n- M khác cảnh và bộ chấm, chỉ đặt cạnh nhau."
GOOD = "- C_70: 10/60 lượt thành công (16,7 %)."  # a right line: the part never empties when the wrong ones go
DRAFT = f"{HEAD}\n\n**Bằng chứng**\n\n{TABLE}\n\n**Diễn giải**\n{GOOD}\n{RANK_1}\n{RANK_2}\n{WRONG_RUN}\n\n{TAIL}"
REVISED = f"{HEAD}\n\n**Bằng chứng**\n\n{TABLE}\n\n**Diễn giải**\n- M: 58/60 lượt mang khay tới bàn B.\n\n{TAIL}"
UNDERSTOOD = json.dumps({"question": "M đặt khay thế nào so với các run vòng 1 trên 60 lượt?",
                         "sub_questions": ["M thành công bao nhiêu lượt?", "Nới ngưỡng thì sao?"],
                         "objects": {"runs": ["M", "C_70", "N"], "levels": [], "seeds": [], "rounds": ["jig-r1"]},
                         "data_needed": ["bảng 60 lượt"]}, ensure_ascii=False)  # fmt: skip
NO_ISSUES = '{"issues": []}'
ONE_ISSUE = json.dumps({"issues": [{"q": 1, "claim": "M: 50/60 lượt mang khay tới bàn B", "problem": "50/60 là số của C_70.",
                                    "fix": "Ghi 58/60 của M."}]}, ensure_ascii=False)  # fmt: skip
W5_VI = tools_round.WITHHELD[0]


def _kind(msgs: Any) -> str:
    head = str(msgs[0].get("content") or "")
    if head == llm.UNDERSTAND:
        return "understand"
    if head.startswith(llm.REVIEW[:60]):
        return "review"
    if str(msgs[-1].get("content") or "").startswith(llm.REVISE[:30]):
        return "revise"
    if str(msgs[-1].get("content") or "").startswith(llm.FIX_NUMBERS[:40]):
        return "fix"  # the correction pass of a quick answer (1/12/2026)
    return "draft"


def _fake(monkeypatch: pytest.MonkeyPatch, **texts: Any) -> list[tuple[str, Any]]:
    """``generate`` answering each call by its kind: understand, draft, review, revise, fix (by
    default no change: {"fixes": []}). A text that is an exception is raised instead."""
    texts = {"understand": UNDERSTOOD, "draft": DRAFT, "review": NO_ISSUES, "revise": REVISED, **texts}
    texts.setdefault("fix", '{"fixes": []}')
    calls: list[tuple[str, Any]] = []

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        kind = _kind(msgs)
        calls.append((kind, json.loads(json.dumps(msgs, ensure_ascii=False))))
        text = texts[kind]
        if isinstance(text, BaseException):
            raise text
        for i in range(0, len(text), 7):
            yield "tok", text[i : i + 7]
        yield "end", (text, [], 3, 2)

    monkeypatch.setattr(llm, "generate", gen)
    return calls


def _run(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, q: str = R2, rnd: str = "jig-r1", mode: str = "investigate",
         ladder: bool = True, **texts: Any) -> tuple[list[tuple[str, Any]], list[tuple[str, Any]], dict[str, Any]]:  # fmt: skip
    if ladder:
        _with_ladder(idx)
    else:
        _two_rounds(idx)
    _hosted(monkeypatch)
    calls = _fake(monkeypatch, **texts)
    evs = list(llm.events(_body(q, rnd, mode=mode)))
    assert evs[-1][0] == "done", evs[-1]
    rec = [json.loads(ln) for f in sorted(idx.chat.glob("2*.jsonl")) for ln in f.read_text(encoding="utf-8").splitlines()][-1]
    return evs, calls, rec


def _screen(evs: list[tuple[str, Any]]) -> str:
    screen = ""
    for e, d in evs:
        if e == "retract":
            screen = ""
        elif e == "token":
            screen += d.get("text", "")
    return screen


def _steps(evs: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    """The step events without their readable ``view`` (tests/chat/test_trace_view.py reads it)."""
    return [{k: v for k, v in d.items() if k != "view"} for e, d in evs if e == "step"]


# ------------------------------------------------------------------ 1. the path A to E
def test_a_deep_turn_goes_understand_draft_critique_revise(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, calls, rec = _run(idx, monkeypatch, review=ONE_ISSUE)
    assert [c[0] for c in calls] == ["understand", "draft", "review", "revise"]
    steps = _steps(evs)
    assert [s["kind"] for s in steps] == ["understand", "draft", "critique", "revise"]
    names = [d["name"] for e, d in evs if e == "tool_result"]
    assert "compare_runs_60" in names
    # tokens only after the critique: the draft is never on screen
    kinds = [e for e, _ in evs]
    crit = next(i for i, (e, d) in enumerate(evs) if e == "step" and d["kind"] == "critique")
    assert kinds.index("token") > crit
    assert _screen(evs) == REVISED == rec["answer"]
    # A: the objects the code and the model name; never a hidden run, though the model gave "N"
    a = steps[0]
    assert a["objects"]["runs"][:2] == ["M", "C_70"] and "N" not in a["objects"]["runs"] and a["objects"]["rounds"][0] == "jig-r1"
    assert a["sub_questions"] == ["M thành công bao nhiêu lượt?", "Nới ngưỡng thì sao?"] and a["data_needed"] == ["bảng 60 lượt"]
    draft_msgs = calls[1][1]
    assert "[Reading of the question: cover these sub-questions: M thành công bao nhiêu lượt?" in draft_msgs[1]["content"]
    assert steps[1]["numbers"] == len(critique.numbers_any(DRAFT))
    # D: the code issues (two rankings, the number on the wrong run) and the reviewer's one
    issues = steps[2]["issues"]
    assert {i["source"] for i in issues} == {"code", "review"} and all({"claim", "problem", "fix"} <= set(i) for i in issues)
    assert steps[3]["changed"] is True and steps[3]["dropped"] == [] and steps[3]["fixed"]
    # E: the revise sees the draft and the points, as the user
    rv = calls[3][1]
    assert rv[-2] == {"role": "assistant", "content": DRAFT} and "50/60 là số của C_70." in rv[-1]["content"]
    # the record
    assert {"understand", "critique", "revise", "steps"} <= set(rec)
    assert set(rec["steps"]) == {"understand", "draft", "critique", "revise"}
    assert {n["type"] for n in rec["nodes"]} >= {"understand", "critique", "revise"}
    assert rec["critique"]["issues"] == issues and rec["revise"]["changed"] is True


def test_no_issue_streams_the_draft_and_says_so(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    clean = f"{HEAD}\n\n**Bằng chứng**\n\n{TABLE}\n\n{TAIL}"
    evs, calls, rec = _run(idx, monkeypatch, draft=clean)
    assert [c[0] for c in calls] == ["understand", "draft", "review"]  # no revise call
    assert _steps(evs)[-1] == {"kind": "revise", "changed": False}
    assert _screen(evs) == clean == rec["answer"]
    assert len([e for e, _ in evs if e == "token"]) > 1  # sent in chunks


# ------------------------------------------------------------------ 2. a ranking across rounds (R2)
def test_a_ranking_across_rounds_is_flagged_and_never_shown(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    both = REVISED.replace("- M: 58/60 lượt mang khay tới bàn B.", f"{GOOD}\n- M: 58/60 lượt mang khay tới bàn B.")
    kept = both.replace(GOOD, f"{GOOD}\n{RANK_1}\n{RANK_2}")  # a part with runs of two rounds
    evs, _, rec = _run(idx, monkeypatch, revise=kept)  # the revise keeps both lines
    crit = next(s for s in _steps(evs) if s["kind"] == "critique")
    code = [i["claim"] for i in crit["issues"] if i["source"] == "code"]
    assert RANK_1 in code and RANK_2 in code
    final = _screen(evs)
    assert "vị trí cao nhất" not in final and "đứng đầu" not in final and "thứ hạng" not in final
    assert final == rec["answer"] == both
    rev = _steps(evs)[-1]
    assert rev["kind"] == "revise" and rev["dropped"] == [RANK_1, RANK_2]
    assert ("retract", {"reason": "checks"}) in evs


def test_the_r2_ranking_sentence_is_caught_by_the_code() -> None:
    """A ranking word counts in a part of the answer that touches two rounds: runs of two rounds,
    or a run and a round ("vòng 1", "tray-r1") it does not belong to."""
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    real = "M vẫn đứng đầu ở mọi ngưỡng … thứ hạng không đổi"
    for line in (real, "Khi nới ngưỡng, thứ hạng không đổi.", "M vẫn giữ vị trí cao nhất"):
        hit = critique.banned(f"**Diễn giải**\n{GOOD}\n- M: 47/60.\n{line}", rows)
        assert len(hit) == 1 and hit[0]["kind"] == "ranking" and hit[0]["source"] == "code" and hit[0]["line"] == line, line
    assert critique.banned(f"{GOOD}\n{real}", rows)[0]["phrase"] == "đứng đầu"
    for line in ("M vẫn cao nhất so với các run vòng 1.", "M vẫn cao nhất so với tray-r1."):
        assert [i["kind"] for i in critique.banned(line, rows)] == ["ranking"], line
    # one round only: ranking the rollouts of one run is the question itself, whatever the rows hold
    assert critique.banned(real, rows) == []
    one = "**Lượt tệ nhất của M là lượt mức 2, seed 1000107.** Tiêu chí xếp hạng là khoảng cách tới đích."
    assert critique.banned(one, rows) == []
    # the rounds are those of the whole answer, not of the part: R2's conclusion names only M, and
    # its other parts name the runs of round 1
    concl = "**Kết luận:** Run M (vòng tray-jig-r1) đặt đúng 47/60 lượt (78,3 %), tỉ lệ cao nhất trong bảng."
    hit = critique.banned(f"{concl}\n\n**Bằng chứng**\n- C_70: 10/60; C_ALL: 5/60.", rows)
    assert [(i["kind"], i["line"]) for i in hit] == [("ranking", concl)]
    assert critique.banned(concl, rows) == []


# ------------------------------------------------------------------ 3. a cause without a control run
def test_a_cause_without_a_control_run_is_flagged(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = "**Kết luận:** M hỏng chủ yếu ở bước đặt.\n\n**Diễn giải**\n- Đây không phải do thiếu dữ liệu.\n\n**Giới hạn**\n- Một seed."
    evs, _, _ = _run(idx, monkeypatch, q="Phân tích sâu vì sao M hỏng ở bước đặt", ladder=False, draft=draft,
                     revise="**Kết luận:** M hỏng chủ yếu ở bước đặt.\n\n**Giới hạn**\n- Một seed; chưa có run đối chứng.")  # fmt: skip
    crit = next(s for s in _steps(evs) if s["kind"] == "critique")
    assert any(i["claim"] == "- Đây không phải do thiếu dữ liệu." and i["source"] == "code" for i in crit["issues"])
    assert "thiếu dữ liệu" not in _screen(evs)


def test_a_paired_comparison_is_a_control() -> None:
    line = "Đây không phải do thiếu dữ liệu."
    assert critique.banned(line, ["RESULT | run=M | successes=136"])[0]["kind"] == "causation"
    pair = "COMPARISON | tag=g | variant=C_70 | baseline=C_ALL | variant_successes=10 | baseline_successes=5 | n=60"
    assert critique.banned(line, [pair]) == []
    for phrase in critique.CAUSATION:
        assert critique.banned(f"Vậy {phrase} đó.", []), phrase


# ------------------------------------------------------------------ 4. a number on the wrong run
def test_a_number_on_the_wrong_run_is_caught_and_dropped(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = f"{HEAD}\n\n**Diễn giải**\n{GOOD}\n{WRONG_RUN}\n\n{TAIL}"
    evs, _, rec = _run(idx, monkeypatch, draft=draft, revise=draft)  # the revise keeps it
    crit = next(s for s in _steps(evs) if s["kind"] == "critique")
    hit = [i for i in crit["issues"] if i["claim"] == WRONG_RUN]
    assert hit and hit[0]["source"] == "code" and "run M" in hit[0]["problem"] and "50" in hit[0]["problem"]
    assert "run C_70" in hit[0]["problem"]  # whose number it is
    final = _screen(evs)
    assert "50/60" not in final and final == rec["answer"] == f"{HEAD}\n\n**Diễn giải**\n{GOOD}\n\n{TAIL}"
    done = evs[-1][1]
    assert "50" in done["unverified"] and "60" in done["unverified"]
    assert rec["revise"]["dropped"] == [WRONG_RUN]


# ------------------------------------------------------------------ 5. timeouts
def test_a_reviewer_timeout_sends_the_draft_checked_by_code(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, calls, rec = _run(idx, monkeypatch, review=TimeoutError("cap"))
    assert [c[0] for c in calls] == ["understand", "draft", "review"]
    steps = _steps(evs)
    assert [s["kind"] for s in steps] == ["understand", "draft", "critique", "fallback"]
    assert steps[-1] == {"kind": "fallback", "at": "critique", "reason": "timeout"}
    assert steps[2]["review"] is False and steps[2]["issues"]  # the code issues are still shown
    final = _screen(evs)
    assert final == rec["answer"] and HEAD in final and TAIL in final
    for line in (RANK_1, RANK_2, WRONG_RUN):
        assert line not in final
    assert "50" in evs[-1][1]["unverified"] and rec["fallback"]["at"] == "critique"


def test_a_revise_failure_falls_back_too(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, calls, rec = _run(idx, monkeypatch, review=ONE_ISSUE, revise=RuntimeError("gateway"))
    assert [c[0] for c in calls] == ["understand", "draft", "review", "revise"]
    fb = _steps(evs)[-1]
    assert fb["kind"] == "fallback" and fb["at"] == "revise" and fb["reason"].startswith("error")
    assert WRONG_RUN not in _screen(evs) and _screen(evs) == rec["answer"]


def test_an_understand_failure_does_not_stop_the_turn(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, calls, rec = _run(idx, monkeypatch, understand="not json at all", review=ONE_ISSUE)
    a = _steps(evs)[0]
    assert a["kind"] == "understand" and a["ok"] is False and a["objects"]["runs"] == ["M"]
    assert _screen(evs) == REVISED and rec["steps"]["understand"]["reason"] == "unparsed"


def test_a_draft_timeout_keeps_the_timeout_path(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_ladder(idx)
    _hosted(monkeypatch)

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        if _kind(msgs) == "understand":
            yield "end", (UNDERSTOOD, [], 1, 1)
            return
        yield "tok", "M: 47/60"
        raise TimeoutError("turn cap reached")

    monkeypatch.setattr(llm, "generate", gen)
    evs = list(llm.events(_body(R2, "jig-r1", mode="investigate")))
    assert evs[-1][0] == "error" and evs[-1][1]["code"] == "timeout" and evs[-1][1]["partial"] == "M: 47/60"
    assert "token" not in [e for e, _ in evs]


# ------------------------------------------------------------------ 6. a quick answer
def test_a_quick_answer_is_checked_and_only_its_numbers_fixed(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """A quick answer gets no understand, review or revise call. Since 1/12/2026 (Hiếu) a number
    on the wrong object gets one correction pass; here the pass changes nothing, so its line goes.
    Banned wording is still only recorded: the ranking line stays."""
    answer = f"{HEAD}\n{RANK_2}\n{WRONG_RUN}"
    evs, calls, rec = _run(idx, monkeypatch, mode="ask", draft=answer)
    assert [c[0] for c in calls] == ["draft", "fix"]  # no understand, review or revise call
    assert _screen(evs) == f"{HEAD}\n{RANK_2}" == rec["answer"]
    assert ("retract", {"reason": "fix_numbers"}) in evs
    kinds = [e if e != "step" else d["kind"] for e, d in evs]
    assert kinds.index("understand") < kinds.index("token") < kinds.index("fix") < kinds.index("checks")
    # the quick turn's code-only "Hiểu câu hỏi" step (its focus) comes first, then the fix pass and the checks
    assert _steps(evs) == [{"kind": "understand", "code_only": True}, {"kind": "fix"}, {"kind": "checks", "issues": len(rec["code_checks"])}]
    assert "50" in rec["fix_unverified"]["before"] and "50" in rec["fix_unverified"]["after"]
    assert rec["fix_unverified"]["dropped_sentences"] == 1
    assert evs[-1][1]["unverified"] == [] == rec["unverified"]
    kinds = {(i["check"], i.get("kind")) for i in rec["code_checks"]}
    assert ("banned", "ranking") in kinds and ("number_object", None) not in kinds
    assert "understand" not in rec and "critique" not in rec and "revise" not in rec


def test_a_clean_quick_answer_shows_its_checks(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """A clean quick answer still shows what the code checked (Hiếu 29/11: the trace box says how
    the answer was reached); the record keeps no code_checks, as before."""
    evs, _, rec = _run(idx, monkeypatch, mode="ask", draft=HEAD)
    assert _steps(evs) == [{"kind": "understand", "code_only": True}, {"kind": "checks", "issues": 0}] and "code_checks" not in rec and evs[-1][1]["unverified"] == []
    [view] = [d["view"] for e, d in evs if e == "step" and d["kind"] == "checks"]
    assert view["lines"][0].startswith("Đối chiếu ") and view["lines"][-1] == "Không có cách nói bị cấm."


# ------------------------------------------------------------------ 7. the record, and no held result
def test_a_held_result_never_reaches_the_reviewer_the_record_or_the_answer(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    held = "- C70_R1 sau vòng: 7/60 lượt thành công (11,7 %)."
    draft = f"**Kết luận:** Ở vòng 1, C_70: 10/60 lượt thành công.\n\n**Diễn giải**\n{held}\n- C_ALL: 5/60 lượt thành công."
    review = json.dumps({"issues": [{"q": 6, "claim": "C70_R1 sau vòng: 7/60 lượt thành công", "problem": "C70_R1 có 7/60 lượt thành công, kết quả bị giữ.",
                                     "fix": "Bỏ."}]}, ensure_ascii=False)  # fmt: skip
    evs, calls, rec = _run(idx, monkeypatch, q="Tóm tắt sâu vòng 1", rnd="r1", ladder=False, draft=draft, review=review, revise=draft)
    assert [c[0] for c in calls] == ["understand", "draft", "review", "revise"]

    def leaks(text: str) -> bool:
        rx = held_guard._rx(["C70_R1", "C70R1", "R181"])
        return any(rx and rx.search(ln) and held_guard.has_result(ln) for ln in text.splitlines())

    def strings(v: Any) -> list[str]:
        if isinstance(v, str):
            return [v]
        if isinstance(v, dict):
            return [s for x in v.values() for s in strings(x)]
        if isinstance(v, list):
            return [s for x in v for s in strings(x)]
        return []

    for kind, msgs in calls:
        if kind in ("review", "revise"):
            assert not any(leaks(str(m.get("content") or "")) for m in msgs), kind
    assert not any(leaks(s) for s in strings(rec)), [s for s in strings(rec) if leaks(s)]
    assert not any(leaks(s) for e, d in evs if e != "done" for s in strings(d))
    final = _screen(evs)
    assert W5_VI in final and not leaks(final) and final == rec["answer"]
    assert rec["held_rewrite"] is True and {"understand", "critique", "revise"} <= set(rec)


# ------------------------------------------------------------------ critique.py on its own
RUNS = ["C_ALL", "C_70", "B_ALL", "B_70", "M", "N"]


class _HideN:
    @staticmethod
    def run(x: Any) -> bool:
        return x == "N"


def test_objects_in_names_runs_levels_and_seeds_never_a_hidden_run(idx: ConsolePaths) -> None:
    got = critique.objects_in("run M và N, C_70 ở mức 2 (level 1), seed 1000103; Mức 2 lần nữa", RUNS, _HideN())
    assert got == {"runs": ["M", "C_70"], "levels": ["2", "1"], "seeds": ["1000103"]}
    # the seed says which runs are hidden when no list is given; the known runs leave held ones out
    assert critique.objects_in("run N, run M", RUNS) == {"runs": ["M"], "levels": [], "seeds": []}
    assert critique.known_runs() == ["C_ALL", "C_70", "B_ALL", "B_70", "M"]
    assert critique.objects_in("Mỗi lượt", RUNS, _HideN())["runs"] == []  # "M" only as a whole word


def test_a_run_cell_gives_its_numbers_to_that_run() -> None:
    rows = ["MEASURE | measure=Tới bàn B | C_70=50/60 (83,3 %) | M=58/60 (96,7 %)"]
    bad = critique.check_numbers("M: 50/60 lượt tới bàn B.", rows, RUNS, hide=_HideN())
    assert [(i["number"], i["object"]) for i in bad] == [("50", "run M")] and bad[0]["check"] == "number_object"
    assert critique.check_numbers("C_70: 50/60 (83,3 %) tới bàn B.", rows, RUNS, hide=_HideN()) == []
    # a table column of a run is checked against that run
    table = "| | C_70 | M |\n|---|---|---|\n| Tới bàn B | 50/60 | 50/60 |"
    assert [i["number"] for i in critique.check_numbers(table, rows, RUNS, hide=_HideN())] == ["50"]
    # a line naming no object is left to ground()
    assert critique.check_numbers("Có 50/60 lượt tới bàn B.", rows, RUNS, hide=_HideN()) == []


def test_run_level_and_seed_rows() -> None:
    rows = ["RESULT | run=M | successes=136 | n=180 | rate=75,6 % | mark=50 %",
            "LEVEL | run=M | level=2 | successes=59 | n=90",
            "LEVEL | run=M | level=1 | successes=77 | n=90",
            "FAILURES | run=M | scope=mức 2 | failed=31 | n=90 | Đặt lệch=20",
            "ROLLOUT | ep=M/l2-s1000103-r1 | seed=1000103 | level=2 | dist_cm=15,85",
            "ROLLOUT | run=M | level=1 | seed=1000118 | dist_cm=9,50"]  # fmt: skip
    ok = "M: 136/180 lượt thành công (75,6 %); ở mức 2, 59/90; seed 1000103 lệch 15,85 cm."
    assert critique.check_numbers(ok, rows, RUNS, hide=_HideN()) == []
    # a number no row gives is ground's (unverified), not a wrong object: "mark=50 %" is no 50/180,
    # and 28/31 is derived from the rows
    assert critique.check_numbers("M: 50/180 lượt.", rows, RUNS, hide=_HideN()) == []
    assert critique.check_numbers("Mức 2: 20/31 lượt hỏng là đặt lệch.", rows, RUNS, hide=_HideN()) == []
    # the level digit and the seed are ids, not numbers to check; a level gets its rows' numbers,
    # "scope=mức 2" rows too; another level's count is caught
    assert critique.check_numbers("Mức 2: 59/90 lượt; 31/90 lượt hỏng.", rows, RUNS, hide=_HideN()) == []
    bad = critique.check_numbers("Mức 2: 77/90 lượt.", rows, RUNS, hide=_HideN())
    assert [(i["number"], i["other"]) for i in bad] == [("77", "mức 1")]
    bad = critique.check_numbers("Seed 1000103 lệch 9,50 cm.", rows, RUNS, hide=_HideN())
    assert [(i["number"], i["other"]) for i in bad] == [("9,50", "seed 1000118")]
    # a plain integer tells no object: it sits in the rows of every one
    assert critique.check_numbers("Mức 2: 77 lượt.", rows, RUNS, hide=_HideN()) == []
    # run ids with digits are not numbers
    assert critique.check_numbers("C_70 và B_70.", rows, RUNS, hide=_HideN()) == []


def test_count_verb_and_video_wording() -> None:
    assert critique.banned("M đạt 47/60 lượt thành công.", [])[0]["kind"] == "count_verb"
    # "ở" / "tại" between the verb and the count, and a table cell (N4, third run)
    for line in ("- Bước đặt đạt ở 161/180 lượt.", "| Bước đặt | đạt ở 161/180 lượt (89,4 %) |", "Bước đặt đạt tại 161/180."):
        assert [i["kind"] for i in critique.banned(line, [])] == ["count_verb"], line
    for line in ("Mức 1 đạt mốc 70 %.", "| Mức 1 | đạt | 77/90 |", "M đạt ở mức 2 là 59/90.", "M chưa đạt ở 3/5 mốc."):
        assert critique.banned(line, []) == [], line
    assert critique.banned("M chưa đạt mốc 80 %, mức 1 đạt mốc 70 %.", []) == []
    assert critique.banned("M chưa đạt 3/5 mốc.", []) == []
    assert critique.banned("Video cho thấy khay bị nghiêng.", [])[0]["kind"] == "video"
    assert critique.banned("The videos show a tilted tray.", [])[0]["kind"] == "video"
    two = critique.banned("M đạt 47/60.\nVideo cho thấy khay nghiêng.", [])
    assert [i["kind"] for i in two] == ["count_verb", "video"] and two[1]["line"] == "Video cho thấy khay nghiêng."


def test_the_band_sum_hook() -> None:
    bands = [{"label": "Khay nghiêng", "total": 13, "parts": [5, 8]}]
    assert critique.band_sums("Khay nghiêng: 13 lượt (5 ở mức 1, 8 ở mức 2).", bands) == []
    bad = critique.band_sums("Khay nghiêng: 12 lượt.", bands)
    assert len(bad) == 1 and "13" in bad[0]["problem"] and bad[0]["check"] == "band_sums"
    wrong = critique.band_sums("", [{"label": "Khay nghiêng", "total": 13, "parts": [5, 7]}])
    assert len(wrong) == 1 and "5 + 7" in wrong[0]["problem"]
    assert critique.band_sums("x", [{"label": "", "total": 1}, "junk", {"label": "a", "total": "x"}]) == []


@pytest.mark.parametrize("text", ["", "no json", "{bad", "[1, 2]", '{"answer": 1}', None, '{"question": '])
def test_the_parsers_never_raise_on_malformed_output(text: Any) -> None:
    assert critique.parse_understand(text) is None
    assert critique.parse_issues(text) is None


def test_the_parsers_read_the_first_json_block() -> None:
    u = critique.parse_understand('Here: ```json\n{"question": "q", "sub_questions": "one", "objects": {"run": "M", "level": [2]}, "data_needed": [1, {"x": 1}]}\n```')
    assert u == {"question": "q", "sub_questions": ["one"], "objects": {"runs": ["M"], "levels": ["2"], "seeds": [], "rounds": []}, "data_needed": ["1"]}
    got = critique.parse_issues('{"issues": [{"q": 9, "claim": "c", "problem": "p", "fix": "f"}, {"q": "2", "problem": "p2"}, "junk", {"fix": "only"}]}')
    assert got == [{"q": None, "claim": "c", "problem": "p", "fix": "f", "source": "review"},
                   {"q": 2, "claim": "", "problem": "p2", "fix": "", "source": "review"}]  # fmt: skip
    assert critique.parse_issues('{"issues": []}') == []


def _num(line: str, n: str) -> dict[str, Any]:
    return {"check": "number_object", "line": line, "number": n}


def _rank(line: str, phrase: str) -> dict[str, Any]:
    return {"check": "banned", "kind": "ranking", "line": line, "phrase": phrase}


def test_plan_drops_never_empties_a_part() -> None:
    text = "**Kết luận**\nM: 50/60 lượt.\n\n**Diễn giải**\n- M: 47/60.\n- M: 50/60.\n\nB."
    plan = critique.plan_drops(text, [_num("- M: 50/60.", "50")])
    assert plan["text"] == "**Kết luận**\nM: 50/60 lượt.\n\n**Diễn giải**\n- M: 47/60.\n\nB." and plan["dropped"] == ["- M: 50/60."]
    assert plan["unverified"] == ["50", "60"] and plan["kept"] == []
    # the only line under a heading stays; its flagged number is unverified
    plan = critique.plan_drops(text, [_num("M: 50/60 lượt.", "50")])
    assert plan["text"] == text and plan["kept"] == ["M: 50/60 lượt."] and plan["unverified"] == ["50"]
    # a "**Kết luận:** ..." line is heading and text in one: it stays
    one = "**Kết luận:** M: 50/60 lượt.\n\n**Giới hạn**\n- Một seed."
    assert critique.plan_drops(one, [_num("**Kết luận:** M: 50/60 lượt.", "50")])["text"] == one
    # every body row of a table wrong: the rows stay
    table = "| Chỉ số | M |\n|---|---|\n| Tới bàn B | 50/60 |"
    plan = critique.plan_drops(f"**Bằng chứng**\n{table}\n- M: 47/60.", [_num("| Tới bàn B | 50/60 |", "50")])
    assert table in plan["text"] and plan["kept"] == ["| Tới bàn B | 50/60 |"]
    # "đạt k/n" is the wording's, never dropped here; nothing flagged leaves the text as it is
    assert critique.plan_drops(text, [{"check": "banned", "kind": "count_verb", "line": "- M: 47/60."}])["text"] == text
    assert critique.plan_drops(text, [])["text"] == text


def test_plan_drops_cuts_a_banned_sentence_where_the_line_must_stay() -> None:
    concl = "**Kết luận:** M vẫn đứng đầu ở mọi ngưỡng. M: 47/60 lượt (78,3 %), C_ALL 5/60."
    plan = critique.plan_drops(f"{concl}\n\n**Giới hạn**\n- Một seed.", [_rank(concl, "đứng đầu")])
    assert plan["text"].startswith("**Kết luận:** M: 47/60 lượt (78,3 %), C_ALL 5/60.\n") and plan["cut"] == [concl]
    # a ranking line with something else beside it goes whole
    text = "**Diễn giải**\n- M: 47/60.\n- M vẫn giữ vị trí cao nhất ở mọi ngưỡng."
    plan = critique.plan_drops(text, [_rank("- M vẫn giữ vị trí cao nhất ở mọi ngưỡng.", "vị trí cao nhất")])
    assert plan["text"] == "**Diễn giải**\n- M: 47/60." and plan["cut"] == []
    assert critique.numbers_of(["- M: 50/60.", "x 50"]) == ["50", "60"]


# ------------------------------------------------------------------ 8. the deep-25 run of #279 (29/11/2026)
_FX = json.loads((Path(__file__).parent / "fixtures" / "deep25_dropped.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("turn", _FX["turns"], ids=[t["case"] for t in _FX["turns"]])
def test_the_right_lines_the_deep25_run_dropped_survive(turn: dict[str, Any]) -> None:
    """26 lines of 10 turns went to the code checks though each was right against the rows (derived
    counts, a level keyed "scope=mức 2", "100 000/100 000", "vòng 62,95 CU", a ranking word after
    a negation). With the same rows and answer, every one stays."""
    runs = critique.known_runs()
    issues = critique.check_numbers(turn["answer"], turn["rows"], runs) + critique.banned(turn["answer"], turn["rows"])
    plan = critique.plan_drops(turn["answer"], issues)
    lines = plan["text"].split("\n")
    assert [ln for ln in turn["survive"] if ln not in lines] == []
    assert plan["dropped"] == [] and plan["cut"] == []


def test_a_real_misattribution_is_still_caught() -> None:
    """R2's own rows: 10/60 is C_70's (SIDE_BY_SIDE, COMPARISON), 47/60 is M's."""
    rows = next(t for t in _FX["turns"] if t["case"] == "R2.0")["rows"]
    runs = critique.known_runs()
    bad = critique.check_numbers("- M: 10/60 lượt thành công ở dung sai 5 cm.", rows, runs)
    assert [(i["number"], i["object"], i["other"]) for i in bad] == [("10", "run M", "run C_70")]
    assert "là số của run C_70" in bad[0]["problem"]
    for ok in ("- M: 47/60 lượt (78,3 %), C_ALL 5/60.", "- C_70 so với C_ALL: +8,3 điểm (−1,7 → +18,3).", "- Ở ngưỡng 10 cm M có 51/60."):
        assert critique.check_numbers(ok, rows, runs) == [], ok
    text = "**Diễn giải**\n- M: 47/60 lượt (78,3 %).\n- M: 10/60 lượt thành công ở dung sai 5 cm."
    plan = critique.plan_drops(text, critique.check_numbers(text, rows, runs))
    assert plan["text"] == "**Diễn giải**\n- M: 47/60 lượt (78,3 %)." and "10" in plan["unverified"]


def test_numbers_keep_their_thousands_and_a_round_never_eats_a_figure() -> None:
    from flywheel.console.chat.numbers import numbers_any

    assert numbers_any("100 000/100 000 bước") == ["100 000", "100 000"]
    assert numbers_any("1 037 episode, 948 639 frame") == ["1 037", "948 639"]
    assert numbers_any(critique._clean("cả vòng 62,95 CU; vòng 1, mức 2", None)) == ["62,95"]
    assert critique.objects_in("mức 2,5 cm", ["M"])["levels"] == []
    rows = ["TRAIN | steps=100000/100000 | cost_cu=62,95"]
    assert critique.check_numbers("| Train | M: 100 000/100 000 bước; cả vòng 62,95 CU |", rows, ["M"], hide=_HideN()) == []


def test_a_ranking_word_after_a_negation_is_no_ranking() -> None:
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    for line in ("- Các số chỉ đặt cạnh nhau, không phải xếp hạng, và không có kiểm định để khẳng định thứ hạng đổi hay giữ nguyên.",
                 "Khi nới ngưỡng, các con số chỉ đặt cạnh nhau: chưa có kiểm định thứ hạng theo từng ngưỡng."):
        assert critique.banned(line, rows) == [], line
    for line in ("- M vẫn cao nhất ở mọi ngưỡng.", "M dẫn đầu ở mọi ngưỡng, không đổi.", "Không có kiểm định, nhưng M vẫn đứng đầu."):
        assert [i["kind"] for i in critique.banned(f"{GOOD}\n{line}", rows)] == ["ranking"], line


def test_the_reviewer_lets_a_threshold_verdict_stand() -> None:
    assert "'đạt mốc 70 %'" in llm.REVIEW and "is fine" in llm.REVIEW


def test_the_reviewer_checks_the_measure_and_the_revise_names_no_row() -> None:
    """N4 (second run): 161/180 is the place step, not reaching table B (178/180)."""
    assert "the right measure (success, a step's pass, reaching table B, a threshold band)" in llm.REVIEW
    assert "Never name a tool row's section or key (UPPER_CASE names such as LOSS_SUMMARY, key=value, None)" in llm.REVISE
    assert "say in words what the row measures" in llm.REVISE


@pytest.mark.parametrize("item", _FX["catch"], ids=[x["case"] for x in _FX["catch"]])
def test_a_real_ranking_of_two_rounds_is_caught(item: dict[str, Any]) -> None:
    hit = [i for i in critique.banned(item["answer"], item["rows"]) if i["kind"] == "ranking"]
    assert [i["line"] for i in hit] == [item["line"]]


@pytest.mark.parametrize("item", _FX["count_verb"], ids=[x["case"] for x in _FX["count_verb"]])
def test_a_real_count_verb_with_o_is_caught(item: dict[str, Any]) -> None:
    hit = [i["line"] for i in critique.banned(item["answer"], item["rows"]) if i["kind"] == "count_verb"]
    assert hit == item["lines"]
    # the count verb is the wording's: never dropped by the checks
    assert critique.plan_drops(item["answer"], critique.banned(item["answer"], item["rows"]))["dropped"] == []


@pytest.mark.parametrize("item", _FX["internal"], ids=[x["case"] for x in _FX["internal"]])
def test_the_rows_own_names_never_reach_the_answer(item: dict[str, Any]) -> None:
    """O3 and S1.1 (second run): the revise copied "LOSS_SUMMARY", "step=None",
    "flat_from_step=54000", "(theo TRIAL_FAILURES)" from the reviewer's points."""
    issues = critique.banned(item["answer"], item["rows"])
    assert any(i["kind"] == "internal" for i in issues)
    plan = critique.plan_drops(item["answer"], critique.check_numbers(item["answer"], item["rows"], critique.known_runs()) + issues)
    for name in item["gone"]:
        assert name not in plan["text"], name
    assert plan["dropped"] == [] and "**Kết luận:**" in plan["text"] if item["case"] == "O3c" else True
    before = [ln for ln in item["answer"].split("\n") if ln.startswith("|")]
    after = [ln for ln in plan["text"].split("\n") if ln.startswith("|")]
    assert [ln.count("|") for ln in after] == [ln.count("|") for ln in before]  # every table keeps its shape


def test_internal_names_and_what_is_not_one() -> None:
    rows = ["LOSS_SUMMARY | run=M | loss_last=0,27", "TRIAL_FAILURES | run=M | level=2 | conditions=17"]
    assert critique.sections(rows) == {"LOSS_SUMMARY", "TRIAL_FAILURES"}
    for line in ("Theo LOSS_SUMMARY, loss cuối 0,27.", "loss_last=0,27", "bản ghi step=None", "giá trị None"):
        assert [i["kind"] for i in critique.banned(line, rows)] == ["internal"], line
    for line in ("C_70 ở vòng tray-r1 (n=60): 10/60.", "Trang: #/follow?round=tray-jig-r1&level=2&seed=1000107.",
                 "[trái](/evalmedia/M/47/left)", "GPU L4, 56,15 CU (5,61 USD).", "Mức 2 có 17 điều kiện lỗi."):
        assert critique.banned(line, rows) == [], line
    plan = critique.plan_drops("**Kết luận:** Theo LOSS_SUMMARY, loss cuối của M là 0,27.\n\n**Giới hạn**\n- Một seed.",
                               critique.banned("**Kết luận:** Theo LOSS_SUMMARY, loss cuối của M là 0,27.", rows))
    assert plan["text"].startswith("**Kết luận:** Loss cuối của M là 0,27.\n") and plan["dropped"] == []


# ------------------------------------------------------------------ 9. a bold heading's line never goes (live R2, 29/11/2026)
@pytest.mark.parametrize("item", _FX["keep_conclusion"], ids=[x["case"] for x in _FX["keep_conclusion"]])
def test_the_conclusion_keeps_its_line_and_loses_its_ranking_clauses(item: dict[str, Any]) -> None:
    """After #280 a live R2 lost its whole one-line conclusion: a ranking hit dropped the line."""
    runs = critique.known_runs()
    issues = critique.check_numbers(item["answer"], item["rows"], runs) + critique.banned(item["answer"], item["rows"])
    plan = critique.plan_drops(item["answer"], issues)
    assert plan["dropped"] == [] and plan["text"].startswith(item["conclusion"] + "\n")
    for phrase in item["gone"]:
        assert phrase not in plan["text"], phrase
    for line in item["stays"]:
        assert line in plan["text"], line


def test_a_bold_heading_line_is_never_dropped_whatever_the_issue() -> None:
    rank = "**Kết luận:** M vẫn đứng đầu ở mọi ngưỡng."
    tail = "\n\n**Diễn giải**\n- M: 47/60."
    for issue in (_rank(rank, "đứng đầu"), {"check": "banned", "kind": "causation", "line": rank, "phrase": "x"},
                  {"check": "banned", "kind": "video", "line": rank, "phrase": "x"}, _num(rank, "50")):
        plan = critique.plan_drops(rank + tail, [issue])
        assert plan["text"].startswith("**Kết luận:**") and plan["dropped"] == [], issue
    # nothing left once the clause goes: the line stays as it was, shown as kept
    assert critique.plan_drops(rank + tail, [_rank(rank, "đứng đầu")])["kept"] == [rank]
    internal = "**Kết luận:** LOSS_SUMMARY."
    plan = critique.plan_drops(internal + tail, [{"check": "banned", "kind": "internal", "line": internal, "phrases": ["LOSS_SUMMARY"]}])
    assert plan["text"].startswith("**Kết luận:**")
    # an ordinary line still goes when nothing is left of it
    plan = critique.plan_drops("**Diễn giải**\n- M: 47/60.\n- M vẫn đứng đầu.", [_rank("- M vẫn đứng đầu.", "đứng đầu")])
    assert plan["text"] == "**Diễn giải**\n- M: 47/60." and plan["dropped"] == ["- M vẫn đứng đầu."]


def test_an_order_said_to_hold_is_a_ranking_and_one_round_is_fine() -> None:
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    two = "| Chỉ số | C_70 | M |\n|---|---|---|\n| 5 cm | 10/60 | 47/60 |\n"
    for line in ("- Khi nới ngưỡng, thứ tự trong bảng không đổi.", "- Thứ tự các run giữ nguyên ở mọi ngưỡng.",
                 "- The order is unchanged at every threshold."):
        assert [i["kind"] for i in critique.banned(two + line, rows)] == ["ranking"], line
    for line in ("- Chưa thể nói thứ tự không đổi khi chưa có kiểm định.", "- Trong nhóm vòng 1, C_70 có tỉ lệ cao nhất ở mọi ngưỡng.",
                 "- Within round 1, C_70 has the highest rate at every threshold.", "- Giữa các run tray-r1, C_70 dẫn đầu."):
        assert critique.banned(two + line, rows) == [], line
    # a run of another round in a line kept to round 1 is a ranking across rounds
    assert [i["kind"] for i in critique.banned(two + "- Trong nhóm vòng 1, M có tỉ lệ cao nhất ở mọi ngưỡng.", rows)] == ["ranking"]


def test_a_cut_clause_leaves_no_dangling_word() -> None:
    line = "- M có số cao nhất trong bảng ở mọi ngưỡng, nhưng bảng không phải một thứ hạng vì các run khác cảnh."
    text = f"**Diễn giải**\n- C_70: 10/60.\n{line}"
    plan = critique.plan_drops(text, [_rank(line, "cao nhất trong")])
    assert plan["text"].endswith("\n- Bảng không phải một thứ hạng vì các run khác cảnh.")
    row = "| Bước hoàn thành | 100000/100000, exit_code=0 |"
    plan = critique.plan_drops(f"**Bằng chứng**\n| A | B |\n|---|---|\n{row}\n| x | y |",
                               [{"check": "banned", "kind": "internal", "line": row, "phrases": ["exit_code=0"]}])
    assert "| Bước hoàn thành | 100000/100000 |" in plan["text"]


@pytest.mark.parametrize("item", _FX["sentence_scope"], ids=[x["case"] for x in _FX["sentence_scope"]])
def test_a_sentence_kept_to_one_round_stays_whole(item: dict[str, Any]) -> None:
    """After #281 a live R2 kept its conclusion, but its second sentence (ranking only round-1 runs)
    was judged with the whole line, which names M, and the cut left "Trong nhóm run vòng 1, rồi B_70,
    B_ALL, C_ALL."."""
    runs = critique.known_runs()
    issues = critique.check_numbers(item["answer"], item["rows"], runs) + critique.banned(item["answer"], item["rows"])
    plan = critique.plan_drops(item["answer"], issues)
    assert plan["dropped"] == [] and plan["cut"] == [] and plan["text"].startswith(item["conclusion"] + "\n")
    for s in item["stays"]:
        assert s in plan["text"], s


def test_the_one_round_test_is_per_sentence() -> None:
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    two = "| Chỉ số | C_70 | M |\n|---|---|---|\n| 5 cm | 10/60 | 47/60 |\n"
    line = "**Kết luận:** M có 47/60. Trong nhóm run vòng 1, thứ tự giữ nguyên: C_70 cao nhất, rồi B_70, B_ALL, C_ALL."
    assert critique.banned(two + line, rows) == []
    bad = "**Kết luận:** M có 47/60. Thứ tự giữ nguyên khi nới ngưỡng: M cao nhất, rồi C_70."
    [it] = critique.banned(two + bad, rows)
    assert it["kind"] == "ranking" and it["sentences"] == ["Thứ tự giữ nguyên khi nới ngưỡng: M cao nhất, rồi C_70."]


def test_a_flagged_sentence_goes_whole_when_the_line_has_others() -> None:
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    head = "| Chỉ số | C_70 | M |\n|---|---|---|\n| 5 cm | 10/60 | 47/60 |\n\n"
    line = ("**Kết luận:** M đặt khay đúng 47/60 lượt, nhưng các số chỉ đặt cạnh nhau. "
            "Khi nới ngưỡng, thứ tự giữ nguyên: M cao nhất, rồi C_70, B_70.")
    plan = critique.plan_drops(head + line, critique.banned(head + line, rows))
    assert plan["text"].endswith("\n**Kết luận:** M đặt khay đúng 47/60 lượt, nhưng các số chỉ đặt cạnh nhau.")
    assert plan["cut"] == [line] and plan["dropped"] == []


def test_a_clause_cut_never_leaves_a_fragment() -> None:
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    head = "| Chỉ số | C_70 | M |\n|---|---|---|\n| 5 cm | 10/60 | 47/60 |\n\n"
    # one sentence: cutting its ranking clause would leave "Trong bảng, rồi C_70, B_70."
    lone = "**Kết luận:** Trong bảng, thứ tự giữ nguyên khi nới tới 20 cm: M cao nhất, rồi C_70, B_70."
    plan = critique.plan_drops(head + lone, critique.banned(head + lone, rows))
    assert lone in plan["text"] and plan["kept"] == [lone] and plan["cut"] == []
    assert "20" in plan["unverified"] and "47/60" not in plan["unverified"]  # the line's own numbers only
    # an ordinary line with no clean cut goes, as before
    bullet = "- Trong bảng, thứ tự giữ nguyên: M cao nhất, rồi C_70, B_70."
    text = head + "**Diễn giải**\n- C_70: 10/60.\n" + bullet
    plan = critique.plan_drops(text, critique.banned(text, rows))
    assert plan["dropped"] == [bullet]
    # the clause test itself
    assert critique._drop_clauses("Trong nhóm, thứ tự giữ nguyên: M cao nhất, rồi B_70, C_ALL.", lambda x: "cao nhất" in x)[1]
    assert critique._drop_clauses("M có 47/60, cao nhất trong bảng, và C_70 có 10/60.", lambda x: "cao nhất" in x)[1]
    assert critique._drop_clauses("M có 47/60, cao nhất trong bảng; nhưng các số chỉ đặt cạnh nhau.",
                                  lambda x: "cao nhất" in x) == ("M có 47/60; nhưng các số chỉ đặt cạnh nhau.", False)


def test_sentences_split_on_end_marks_only() -> None:
    assert critique._sentences("M có 47/60. C_70 có 10/60.") == ["M có 47/60. ", "C_70 có 10/60."]
    for one in ("M vs. C_70 có 10/60.", "Tỉ lệ 78,3 % … không xếp hạng.", "Lệch 2,08 cm. và thêm"):
        assert critique._sentences(one) == [one], one


def test_a_name_in_a_table_cell_takes_its_theo_along() -> None:
    row = "| Tốc độ | 1,44 bước/s theo TRAIN_LOG; 1,32 it/s ở cuối log |"
    plan = critique.plan_drops(f"**Bằng chứng**\n| A | B |\n|---|---|\n{row}\n| x | y |",
                               [{"check": "banned", "kind": "internal", "line": row, "phrases": ["TRAIN_LOG"]}])
    assert "| Tốc độ | 1,44 bước/s; 1,32 it/s ở cuối log |" in plan["text"]


def test_a_hedged_comparative_across_rounds_is_allowed() -> None:
    """Hiếu (29/11): "cao hơn" across rounds with a hedge in the same sentence is fine; ranking
    words stay banned across rounds."""
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    two = "| Chỉ số | C_70 | M |\n|---|---|---|\n| 5 cm | 10/60 | 47/60 |\n"
    ok = ("**Kết luận:** Trên 60 lượt, M có tỉ lệ thành công cao hơn các run vòng 1 ở mọi ngưỡng, nhưng vì khác cảnh, "
          "tập eval và bộ chấm nên các số chỉ đặt cạnh nhau, không xếp hạng chung.")
    assert critique.banned(two + ok, rows) == []
    assert critique.plan_drops(two + ok, critique.banned(two + ok, rows))["text"] == two.strip() + "\n" + ok
    for bad in ("- M có tỉ lệ cao nhất ở mọi ngưỡng, nhưng các số chỉ đặt cạnh nhau.",
                "- M đứng đầu, nhưng các số chỉ đặt cạnh nhau.", "- Thứ tự không đổi khi nới ngưỡng: M rồi C_70."):
        assert [i["kind"] for i in critique.banned(two + bad, rows)] == ["ranking"], bad


@pytest.mark.parametrize("item", _FX["cut_unverified"], ids=[x["case"] for x in _FX["cut_unverified"]])
def test_a_cut_for_wording_leaves_no_number_unverified(item: dict[str, Any]) -> None:
    """R2 live on 4178 (29/11, master 16a03791): the cut of a cross-round ranking sentence put M's
    correct 47/60, 78,3 % and 50/53/60 in unverified, so the web marked right numbers as unchecked."""
    runs = critique.known_runs()
    issues = critique.check_numbers(item["answer"], item["rows"], runs) + critique.banned(item["answer"], item["rows"])
    plan = critique.plan_drops(item["answer"], issues)
    assert plan["text"] == item["final"] and len(plan["cut"]) == 1 and plan["dropped"] == []
    assert plan["unverified"] == []


def test_only_a_wrong_number_or_an_uncut_line_makes_numbers_unverified() -> None:
    def plan(text: str, *its: dict[str, Any]) -> dict[str, Any]:
        return critique.plan_drops(text, [{"check": "banned" if "kind" in i else "number_object", **i} for i in its])

    head = "**Kết luận:** M đặt đúng 47/60 lượt."
    rank = "- M đặt đúng 47/60 lượt. M có tỉ lệ cao nhất trong bảng với 78,3 %."
    p = plan(f"{head}\n{rank}\n- C_70 đặt đúng 10/60.", {"kind": "ranking", "line": rank, "phrase": "cao nhất trong", "sentences": ["M có tỉ lệ cao nhất trong bảng với 78,3 %."]})
    assert p["cut"] == [rank] and "78,3" not in p["text"] and p["unverified"] == []  # cut sentence
    cause = "- Vì đồ gá nên M đặt đúng 47/60."
    p = plan(f"{head}\n{cause}\n- C_70 đặt đúng 10/60.", {"kind": "causation", "line": cause, "phrase": "Vì đồ gá nên"})
    assert p["unverified"] == []  # cut or dropped for wording: no number made unverified
    named = "- M đặt đúng 47/60 theo COMPARE60."
    p = plan(f"{head}\n{named}", {"kind": "internal", "line": named, "phrase": "COMPARE60", "phrases": ["COMPARE60"]})
    assert "COMPARE60" not in p["text"] and p["unverified"] == []  # a scrubbed name
    wrong = "- C_70 đặt đúng 12/60."
    p = plan(f"{head}\n{wrong}\n- B_70 đặt đúng 7/60.", {"line": wrong, "number": "12/60"})
    assert p["dropped"] == [wrong] and p["unverified"] == critique.numbers_of([wrong])  # a number on the wrong object
    lone = "**Kết luận:** Vì đồ gá nên M đặt đúng 47/60."
    p = plan(lone, {"kind": "causation", "line": lone, "phrase": "Vì đồ gá nên"})
    # no clean cut, the line stays as it was: its numbers stay unverified
    assert p["kept"] == [lone] and p["text"] == lone and p["unverified"] == critique.numbers_of([lone])


@pytest.mark.parametrize("item", _FX["cut_clause"], ids=[x["case"] for x in _FX["cut_clause"]])
def test_a_cut_ranking_unit_takes_its_hanging_lead_along(item: dict[str, Any]) -> None:
    """R2 live on 4178 (29/11, master bd0c2250, turn t-20261129-174539-aac6): the cut of "M vẫn giữ vị
    trí cao nhất trong bảng" left "…với vòng 1; khi nới ngưỡng." A ";" unit goes whole, with its
    "; ", when its clause cut would leave only "khi nới ngưỡng"."""
    runs = critique.known_runs()
    issues = critique.check_numbers(item["answer"], item["rows"], runs) + critique.banned(item["answer"], item["rows"])
    plan = critique.plan_drops(item["answer"], issues)
    first = plan["text"].split("\n")[0]
    assert first == item["conclusion"] and first.endswith("với vòng 1.")
    assert plan["dropped"] == [] and plan["unverified"] == []


def test_a_unit_never_ends_on_a_subordinate_lead() -> None:
    sentence, clause = critique._kind_hit({"ranking"})

    def cut(text: str) -> str | None:
        return critique._cut_text(text, sentence, clause, whole=True)

    # the unit after ";" goes whole; the one before stands alone
    assert cut("M khác cảnh nên không so ngang được; khi nới ngưỡng, M cao nhất trong bảng.") == "M khác cảnh nên không so ngang được."
    assert cut("M khác cảnh; if the bar is relaxed, M is the best in the table.") == "M khác cảnh."
    # a clause cut inside a unit that leaves a whole clause stays a clause cut (#281)
    assert cut("M đạt 47/60, tỉ lệ cao nhất trong bảng; nhưng khác cảnh nên không xếp hạng.") == "M đạt 47/60; nhưng khác cảnh nên không xếp hạng."
    # the first unit goes: no "nhưng" left in front
    assert cut("Khi nới ngưỡng, M cao nhất trong bảng; nhưng M khác cảnh.") == "M khác cảnh."
    # a lone unit whose only kept piece is a subordinate lead leaves nothing clean
    assert cut("Khi nới ngưỡng, M cao nhất trong bảng.") is None
    # a lead with its own main clause ("thì") is not hanging
    assert cut("Khi nới ngưỡng thì M vẫn đạt 51/60, cao nhất trong bảng.") == "Khi nới ngưỡng thì M vẫn đạt 51/60."
    for t in ("nới ngưỡng; khi", "M tốt, nếu"):
        assert not critique._DANGLING_RX.sub("", t).rstrip().endswith(("khi", "nếu")), t


def test_a_name_that_holds_the_end_mark_is_found_in_the_last_unit() -> None:
    # O1 of the p3 run: the name is "exit_code=0." with the sentence's period
    ln = "- Không có chuỗi thời gian tốc độ để đánh giá tốc độ trong suốt run; run kết thúc đủ 100000 bước với exit_code=0."
    plan = critique.plan_drops(ln, [{"check": "banned", "kind": "internal", "line": ln, "phrase": "exit_code=0.", "phrases": ["exit_code=0."]}])
    assert plan["text"] == "- Không có chuỗi thời gian tốc độ để đánh giá tốc độ trong suốt run."


@pytest.mark.parametrize(("text", "kept"), [
    ("M khác cảnh, đó là lý do, M cao nhất trong bảng.", "M khác cảnh, đó là lý do."),
    ("Bộ dữ liệu tự do, M cao nhất trong bảng.", "Bộ dữ liệu tự do."),
    ("M đôi khi lệch; khi nới ngưỡng, M cao nhất trong bảng.", "M đôi khi lệch."),
    ("Such runs serve as a reference, M is the best in the table.", "Such runs serve as a reference."),
])  # fmt: skip
def test_a_cut_keeps_an_ordinary_word_that_ends_in_a_subordinator(text: str, kept: str) -> None:
    """#287 review: "lý do", "tự do", "đôi khi" end in a subordinator but are no hanging lead."""
    sentence, clause = critique._kind_hit({"ranking"})
    assert critique._cut_text(text, sentence, clause, whole=True) == kept


# ------------------------------------------------------------------ 9. the order of round 1 (R2 ed4a, 29/11/2026)
_ED4A = _FX["order_check"][0]
_ORDER = "Thứ tự giữa các run vòng 1 có đổi"
_SUBJECTLESS = ("- M có số lượt thành công cao nhất ở cả năm ngưỡng; chênh so với C_70 là 37/60 lượt ở chuẩn 5 cm và 30/60 "
                "lượt ở ngưỡng 20 cm, chỉ là đặt cạnh nhau.")  # fmt: skip


def _checked(answer: str, rows: list[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows = _ED4A["rows"] if rows is None else rows
    issues = critique.check_numbers(answer, rows, critique.known_runs()) + critique.banned(answer, rows)
    return issues, critique.plan_drops(answer, issues)


def test_the_ed4a_answer_loses_its_wrong_order_and_its_cross_round_ranking() -> None:
    """R2 live on 4178 (master f98e3c7c, turn t-20261129-183135-ed4a): the draft had round 1's order
    right; the reviewer invented "C_ALL (12/60) vượt B_ALL (10/60)" and the revise said the order
    changes, gave B_ALL 10/60 at 10 cm (its 7,5 cm count) and ranked M first at every threshold."""
    issues, plan = _checked(_ED4A["answer"])
    assert plan["text"] == _ED4A["final"] and plan["dropped"] == _ED4A["dropped"]
    [wrong] = [ln for ln in _ED4A["answer"].split("\n") if ln.startswith("- " + _ORDER)]
    [rank] = [ln for ln in _ED4A["answer"].split("\n") if ln == _SUBJECTLESS]
    assert plan["dropped"] == [rank, wrong] and "có đổi" not in plan["text"] and "cao nhất" not in plan["text"]
    assert "Chênh so với C_70" not in plan["text"]
    assert plan["text"].startswith("**Kết luận:** Trong phép đặt cạnh nhau trên 60 lượt, M có tỉ lệ đặt khay trong dung sai cao hơn "
                                   "các run vòng 1 ở mọi ngưỡng, nhưng M khác cảnh và bộ chấm nên chưa so ngang được.\n")  # fmt: skip
    # the count on the wrong threshold, with the right one in the fix
    [th] = [i for i in issues if i["check"] == "number_threshold"]
    assert (th["line"], th["number"]) == (wrong, "10") and "B_ALL có 15/60" in th["problem"] and "Ghi 15/60 cho B_ALL" in th["fix"]
    # the order claim, twice, with the order the tool computed
    order = [i for i in issues if i.get("kind") == "order"]
    assert [i["line"][:14] for i in order] == ["**Kết luận:** ", "- " + _ORDER[:12]]
    assert order[0]["fix"] == "Ghi thứ tự đã tính: C_70 > B_70 > B_ALL > C_ALL ở mọi ngưỡng; chỉ hoà ở 10 cm (B_70 = B_ALL)."
    assert [i["phrase"] for i in issues if i.get("kind") == "ranking"] == ["cao nhất"]
    assert "- M mang khay tới bàn B 59/60 lượt" in plan["text"]


@pytest.mark.parametrize("line", [
    "- Thứ tự vòng 1 không đổi, chỉ hoà ở 10 cm.",
    "- Thứ tự giữa các run vòng 1 không đổi khi nới ngưỡng; ở 10 cm B_70 (15/60) hoà B_ALL (15/60).",
    "- C_70 đứng trên B_70 ở mọi ngưỡng.",
    "- C_70 cao nhất, rồi B_70, B_ALL, C_ALL ở mọi ngưỡng.",
    "- C_70 vượt C_ALL ở mọi ngưỡng; ở 20 cm B_70 vượt C_ALL (20/60 so với 17/60).",
    "- Ở vòng 1, C_70 có 10/60 lượt thành công (16,7 %), cao nhất nhưng khoảng tin cậy chồng nhau.",
    "- Ở ngưỡng 10 cm, B_ALL có 15/60 và C_ALL 12/60; C_70 tới bàn B 50/60.",
    "- Chênh của M so với C_70 là 37/60 lượt ở chuẩn 5 cm.",
])  # fmt: skip
def test_a_right_order_and_an_in_round_ranking_pass(line: str) -> None:
    answer = _ED4A["final"] + "\n" + line
    issues, plan = _checked(answer)
    assert issues == [] and plan["text"] == answer, line


def test_a_count_must_be_its_runs_count_at_the_threshold_its_clause_names() -> None:
    for bad, num in (("- Từ 10 cm, C_ALL (12/60) thấp hơn B_ALL (10/60).", "10"), ("- Ở ngưỡng 20 cm, B_70 có 19/60.", "19"),
                     ("- Nới ≤ 7,5 cm: C_70 có 19/60.", "19"), ("- At 10 cm, B_ALL has 10/60.", "10")):  # fmt: skip
        [it] = critique.check_numbers(bad, _ED4A["rows"], critique.known_runs(), lang="en" if bad[2] == "A" else "vi")
        assert (it["check"], it["number"]) == ("number_threshold", num), bad
    # no threshold in the clause: as before (10/60 is B_ALL's own count, at 7,5 cm)
    assert critique.check_numbers("- B_ALL có 10/60.", _ED4A["rows"], critique.known_runs()) == []
    assert critique.thresholds_in("ở chuẩn 5 cm, ngưỡng 20 cm, ≤ 7,5 cm, từ 10 cm, p90 7,91 cm, 5 cm standard") == [5.0, 20.0, 7.5, 10.0, 5.0]


def test_the_order_check_is_narrow() -> None:
    rows = _ED4A["rows"]

    def kinds(line: str, rs: list[str] = rows) -> list[str]:
        return [str(i.get("kind")) for i in critique.banned(_ED4A["final"] + "\n" + line, rs)]

    assert kinds("- Ở 10 cm, C_ALL vượt B_ALL.") == ["order"]
    assert kinds("- The order of the round 1 runs changes when the threshold is relaxed.") == ["order"]
    assert kinds("- B_ALL và C_ALL đổi chỗ khi nới ngưỡng.") == ["order"]
    for ok in ("- Tỉ lệ của M có đổi khi nới ngưỡng: 47/60 ở 5 cm, 53/60 ở 20 cm.", "- Thứ tự vòng 1 không có thay đổi.",
               "- B_ALL không vượt B_70 ở ngưỡng nào."):  # fmt: skip
        assert kinds(ok) == [], ok
    # a round whose order does change, or rows with no ORDER: no order check
    changed = [rows[0], rows[1].replace("changes=no", "changes=yes")]
    assert kinds("- Ở 10 cm, C_ALL vượt B_ALL.", changed) == [] and kinds("- Ở 10 cm, C_ALL vượt B_ALL.", [rows[0]]) == []
    # the cut takes the ";" unit of the claim and keeps the rest of the line
    line = "- Thứ tự vòng 1 có đổi khi nới ngưỡng; C_70 đứng trên B_70 ở mọi ngưỡng."
    _, plan = _checked(_ED4A["final"] + "\n" + line)
    assert plan["text"].endswith("\n- C_70 đứng trên B_70 ở mọi ngưỡng.") and plan["unverified"] == []


@pytest.mark.parametrize("line", ["- M có số lượt thành công cao nhất ở cả năm ngưỡng.", "- M đứng đầu ở cả năm ngưỡng."])
def test_a_cross_round_ranking_is_found_from_the_rows_rounds(line: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Website (29/11) found no flag for these on the stored answer: the rows' round= fields say
    M is of tray-jig-r1 and C_70 of tray-r1, whatever the seed gives."""
    monkeypatch.setattr(critique, "run_rounds", lambda: ({}, {}))
    answer = _ED4A["final"] + "\n" + line
    assert [i["kind"] for i in critique.banned(answer, _ED4A["rows"])] == ["ranking"]
    assert critique.row_rounds(_ED4A["rows"])["M"] == "tray-jig-r1" and critique.row_rounds(_ED4A["rows"])["C_70"] == "tray-r1"
    # a weak "cao nhất" of no run, or of the top run of a round, ranks no run
    for ok in ("- S1-04 có số ước tính cao nhất (848,6 CU).", "- Khoảng cách giữa M và run vòng 1 cao nhất là 37 lượt."):
        assert critique.banned(_ED4A["final"] + "\n" + ok, _ED4A["rows"]) == [], ok


def test_a_unit_cut_that_takes_the_only_run_takes_the_sentence() -> None:
    """Website's #288 review (29/11): cutting "M có … cao nhất …" off this line left "- Chênh so với
    C_70 là 37/60 lượt …", and nobody can tell whose difference that is. The whole bullet goes."""
    answer = _ED4A["final"] + "\n" + _SUBJECTLESS
    issues, plan = _checked(answer)
    assert [i["kind"] for i in issues] == ["ranking"] and plan["dropped"] == [_SUBJECTLESS]
    assert plan["text"] == _ED4A["final"] and plan["unverified"] == []
    # the rest still says whose numbers they are: only the ranking unit goes
    for line, kept in (
        ("- M có số lượt thành công cao nhất ở cả năm ngưỡng; chênh của M so với C_70 là 37/60 lượt.",
         "- Chênh của M so với C_70 là 37/60 lượt."),
        ("- M có số lượt thành công cao nhất ở cả năm ngưỡng; C_70 có 10/60 lượt ở chuẩn 5 cm.",
         "- C_70 có 10/60 lượt ở chuẩn 5 cm."),
        ("- Ở chuẩn 5 cm M có 47/60 lượt; M đứng đầu ở cả năm ngưỡng.", "- Ở chuẩn 5 cm M có 47/60 lượt."),
    ):  # fmt: skip
        _, plan = _checked(_ED4A["final"] + "\n" + line)
        assert plan["text"] == _ED4A["final"] + "\n" + kept, line
    # a bold heading's line never goes: no clean cut, so it stays as it was
    bold = "**Kết luận:** M có số lượt thành công cao nhất ở cả năm ngưỡng; chênh so với C_70 là 37/60 lượt."
    _, plan = _checked(bold + "\n" + _ED4A["final"].split("\n", 1)[1])
    assert plan["text"].startswith(bold + "\n") and plan["kept"] == [bold]


@pytest.mark.parametrize(("line", "kept"), [
    ("Trong bảng đặt cạnh nhau 60 lượt, M có số lượt đặt trong ngưỡng cao nhất ở cả ngưỡng chuẩn lẫn các ngưỡng nới; "
     "**thứ tự giữa các run vòng 1 không đổi khi nới ngưỡng**, chỉ có B_70 và B_ALL đồng hạng ở ngưỡng 10 cm.",
     "**Thứ tự giữa các run vòng 1 không đổi khi nới ngưỡng**, chỉ có B_70 và B_ALL đồng hạng ở ngưỡng 10 cm."),
    ("- Ở cả năm ngưỡng, M có số lượt trong ngưỡng cao nhất trong bảng; thứ tự vòng 1 luôn bắt đầu C_70, tiếp theo B_70, "
     "rồi B_ALL/C_ALL, và tại 10 cm B_70 cùng B_ALL đồng hạng.",
     "- Thứ tự vòng 1 luôn bắt đầu C_70, tiếp theo B_70, rồi B_ALL/C_ALL, và tại 10 cm B_70 cùng B_ALL đồng hạng."),
])  # fmt: skip
def test_a_cut_keeps_an_in_round_order_and_leaves_no_hanging_lead(line: str, kept: str) -> None:
    """R2 live 29/11 (turn 64f4): the cut of a cross-round "cao nhất" took the correct in-round
    "thứ tự giữa các run vòng 1 không đổi" with it, and left "Trong bảng đặt cạnh nhau 60 lượt;" and
    "Ở cả năm ngưỡng;" hanging."""
    issues, plan = _checked(_ED4A["final"] + "\n" + line)
    assert [i["kind"] for i in issues] == ["ranking"]
    assert plan["text"] == _ED4A["final"] + "\n" + kept and plan["unverified"] == []


def test_a_lead_phrase_hangs_only_when_short_and_naming_no_run() -> None:
    assert critique._hangs("Trong bảng đặt cạnh nhau 60 lượt") and critique._hangs("ở cả năm ngưỡng")
    assert not critique._hangs("Ở vòng 1 C_70 có 10/60") and not critique._hangs("Trong vòng 1 thì C_70 có 10/60 lượt thành công cao")
    assert not critique._hangs("M có 47/60") and critique._hangs("khi nới ngưỡng")
    assert critique._cap("**thứ tự không đổi") == "**Thứ tự không đổi" and critique._cap("chỉ có") == "Chỉ có"


_2CFE = ("**Kết luận:** Trong bảng đặt cạnh nhau trên 60 lượt, M có 47/60 lượt (78,3 %) ở lần lặp 0 và 136/180 lượt (75,6 %) cho cả task; "
         "khi nới ngưỡng từ 7,5 đến 20 cm, thứ hạng trong vòng 1 giữ nguyên, còn số của M chỉ được đọc cạnh nhau vì khác cảnh và bộ chấm.")  # fmt: skip


def test_a_ranking_scoped_in_its_own_clause_to_one_round_is_in_round() -> None:
    """R2 live 29/11 (turn 2cfe, master 08a8ac95): the conclusion is right, but its sentence names M
    and says "thứ hạng", so it was flagged; no clean cut was left, the line stayed and its ten
    numbers went to unverified. A ranking word that its own clause keeps to one round is in-round."""
    answer = _ED4A["final"].replace(_ED4A["final"].split("\n")[0], _2CFE)
    issues, plan = _checked(answer)
    assert issues == [] and plan["text"] == answer and plan["unverified"] == []
    for ok in ("- M có 47/60; thứ tự trong nội bộ vòng 1 không đổi.", "- M có 47/60; thứ hạng của vòng 1 giữ nguyên.",
               "- M has 47/60, and the ranking within round 1 is unchanged.", "- M has 47/60; the order among round-1 runs holds.",
               "- M has 47/60; the order inside round 1 holds."):  # fmt: skip
        assert _checked(_ED4A["final"] + "\n" + ok)[0] == [], ok
    # a ranking word that applies to M is still caught; a unit cut that takes the only run takes the
    # line (#288 /3), a clause cut keeps the in-round clause
    for bad, kept in (("- M có số cao nhất trong bảng đặt cạnh nhau ở mọi ngưỡng.", None),
                      ("- M đứng đầu; thứ hạng trong vòng 1 giữ nguyên.", None),
                      ("- M cao nhất, thứ hạng trong vòng 1 giữ nguyên.", "- Thứ hạng trong vòng 1 giữ nguyên.")):  # fmt: skip
        issues, plan = _checked(_ED4A["final"] + "\n" + bad)
        assert [i["kind"] for i in issues] == ["ranking"], bad
        assert plan["text"] == _ED4A["final"] + ("\n" + kept if kept else ""), bad


_FCA9 = ("**Kết luận:** Trên 60 lượt so sánh, M có tỉ lệ đặt khay cao hơn các run vòng 1 ở mọi ngưỡng, nhưng M chạy ở cảnh jig2 với "
         "bộ chấm bản 2 nên các số chỉ đặt cạnh nhau; khi nới ngưỡng, các số của M vẫn cao nhất trong bảng nhưng đây là mô tả, "
         "không phải xếp hạng.")  # fmt: skip


def test_a_negated_ranking_left_after_its_cut_clause_goes_with_it() -> None:
    """R2 live 29/11 (turn fca9, master a0e815ec): the cut of "các số của M vẫn cao nhất trong bảng"
    kept the clause that takes it back, so the conclusion ended "…; không phải xếp hạng." A kept
    clause that is only a negated ranking word goes with the cut clause before it."""
    head = _ED4A["final"].split("\n")[0]
    issues, plan = _checked(_ED4A["final"].replace(head, _FCA9))
    assert [i["kind"] for i in issues] == ["ranking"]
    cut = _FCA9.split("; khi nới ngưỡng")[0] + "."
    assert plan["text"] == _ED4A["final"].replace(head, cut) and plan["unverified"] == []
    issues, plan = _checked(_ED4A["final"] + "\n- M có 47/60, cao nhất trong bảng, not a ranking.")
    assert plan["text"] == _ED4A["final"] + "\n- M có 47/60."
    # with no cut before it, or with more to say, a negated ranking stays
    for ok in ("- M có 47/60, không phải xếp hạng.", "- Các số chỉ đặt cạnh nhau, không phải xếp hạng giữa hai vòng."):
        assert _checked(_ED4A["final"] + "\n" + ok)[1]["text"] == _ED4A["final"] + "\n" + ok, ok
    assert not critique._only_negated_ranking("không phải xếp hạng giữa hai vòng")
    assert critique._only_negated_ranking(" và đây không phải xếp hạng.") and critique._only_negated_ranking(" this is not a ranking")


def _place_rows(lang: str = "vi", total: bool = True) -> list[str]:
    """M's 28 misplaced rollouts as the rollouts lookup gives their bands: 4 within 5 cm (off by
    yaw), 13 in 5–7,5, 6 in 7,5–10, 5 over 10 cm."""
    from flywheel.console.chat.tools_objects import distance_bands
    from flywheel.console.chat.tools_round import Say

    dists = [3.55, 4.16, 4.39, 4.46] + [6.0] * 13 + [8.0] * 6 + [12.0] * 5
    rows = distance_bands(Say(lang), [{"dist_cm": d, "success": False} for d in dists], "M")
    return ["ROLLOUTS | run=M | matching=28", *rows] if total else rows


def test_distance_sets_read_the_band_rows() -> None:
    (d,) = critique.distance_sets(["\n".join(_place_rows())])
    assert d[5.0] == 4 and d[7.5] == 17 and d[10.0] == 23 and d[float("inf")] == 28
    (e,) = critique.distance_sets(["\n".join(_place_rows("en"))])
    assert e == d
    assert critique.distance_sets(["STATS | run=M | rollouts=28", "DISTANCE_BAND | band=x | rollouts=?"]) == []


@pytest.mark.parametrize(
    "line",
    [
        "Phần lớn lượt đặt lệch có khoảng cách từ khay tới đích lúc kết thúc vượt 5 cm ở cả 28 lượt.",
        "28 lượt kết thúc với khoảng cách tới đích trên 5 cm.",
        "Mọi lượt đặt lệch đều cách đích hơn 5 cm.",
        "Tất cả 28 lượt đặt lệch đều nằm ngoài 5 cm.",
        "All 28 misplaced rollouts ended more than 5 cm from the target.",
        "28 lượt đặt lệch vẫn tới được đích nhưng lệch quá dung sai 5 cm.",
        "Cả 28 lượt đều vượt ngưỡng 5 cm.",
    ],
)
def test_all_rollouts_over_a_band_edge_is_caught(line: str) -> None:
    lang = "en" if line.startswith("All") else "vi"
    bad = critique.distance_all(line, ["\n".join(_place_rows(lang))], lang=lang)
    assert len(bad) == 1, line
    i = bad[0]
    assert i["check"] == "band_sums" and i["kind"] == "distance_all" and i["source"] == "code"
    assert "4/28" in i["problem"] and "24" in i["fix"], i
    # the band_sums hook carries it when it gets the tool rows, and only then
    assert [x["kind"] for x in critique.band_sums(line, [], lang=lang, rows=["\n".join(_place_rows(lang))])] == ["distance_all"]
    assert critique.band_sums(line, [], lang=lang) == []


@pytest.mark.parametrize(
    "line",
    [
        "4 lượt ở dải ≤ 5 cm, 24 lượt trên 5 cm.",
        "Trong 28 lượt đặt lệch, 24 lượt kết thúc trên 5 cm.",
        "Trong 28 lượt đặt lệch có 24 lượt cách đích trên 5 cm.",
        "24 trong 28 lượt cách đích trên 5 cm.",
        "| Khoảng cách cuối > 10 cm | 5/28 lượt |",
        "Không phải cả 28 lượt đều trên 5 cm: 4 lượt nằm trong 5 cm.",
        "Cả 28 lượt đều trên 3 cm.",  # 3 cm is no band edge
        "Lỗi đặt lệch có ở cả hai mức, phần lớn trên 5 cm.",
        "Cả 28 lượt đều hỏng ở bước đặt.",
        "Trong 28 lượt có 4 lượt trong 5 cm nhưng 24 lượt trên 5 cm.",
        "Mức 2 có 20 lượt đặt lệch nhưng chỉ 16 lượt trên 5 cm.",
        # "less than" and "not over" phrases (review of #299): the over-word is negated
        "Mọi lượt thành công đều cách đích ít hơn 5 cm.",
        "Cả 28 lượt đều lệch không quá 10 cm.",
        "Tất cả các lượt đều gần hơn 5 cm.",
        "Cả 28 lượt đều nhỏ hơn 10 cm.",
        "All rollouts ended less than 5 cm away.",
        "Cả 28 lượt đều không vượt quá 5 cm.",
        "All 28 rollouts ended no more than 5 cm away.",
        "All 28 rollouts ended not over 5 cm from the target.",
        "Cả 28 lượt chưa quá 5 cm.",
    ],
)
def test_band_counts_and_other_claims_pass(line: str) -> None:
    assert critique.distance_all(line, ["\n".join(_place_rows())]) == [], line


def test_all_over_a_band_edge_passes_when_the_band_is_empty() -> None:
    from flywheel.console.chat.tools_objects import distance_bands
    from flywheel.console.chat.tools_round import Say

    rows = distance_bands(Say("vi"), [{"dist_cm": d, "success": False} for d in [6.0, 8.0, 12.0]], "C_70")
    assert critique.distance_all("Cả 3 lượt đều trên 5 cm.", ["\n".join(rows)]) == []
    assert critique.distance_all("Cả 3 lượt đều trên 5 cm.", []) == []


@pytest.mark.parametrize("mode", ["ask", "investigate"])
def test_the_turn_hands_its_tool_rows_to_the_distance_check(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """Both the quick and the deep checks run band_sums with the turn's tool rows, so a line
    that puts all 28 misplaced rollouts over 5 cm is a code finding of the turn."""
    orig, seen = critique.band_sums, []

    def spy(answer: str, declared: Any, *, lang: str = "vi", rows: Any = ()) -> Any:
        rows = list(rows)
        seen.append(rows)
        return orig(answer, declared, lang=lang, rows=[*rows, "\n".join(_place_rows(lang))])

    monkeypatch.setattr(critique, "band_sums", spy)
    line = "Run M: cả 28 lượt đặt lệch đều cách đích trên 5 cm."
    # the line's 28 is not in the turn's rows (only the spy adds them), so a quick answer gets the
    # fix pass (1/12/2026); here it writes the line without the count, and the check still finds it
    new = "Run M: cả các lượt đặt lệch đều cách đích trên 5 cm."
    fix = json.dumps({"fixes": [{"old": line, "new": new}]}, ensure_ascii=False)  # the changed sentence only
    _, _, rec = _run(idx, monkeypatch, mode=mode, draft=f"{HEAD}\n{line}", fix=fix)
    assert seen and all(seen)  # the turn's own tool texts, never empty
    if mode == "ask":
        assert rec["fix_unverified"]["before"] == ["28"] and rec["answer"] == f"{HEAD}\n{new}"
        assert ("band_sums", "distance_all") in {(i["check"], i.get("kind")) for i in rec["code_checks"]}
    else:
        # the deep critique gets it as a code issue, and the revise leaves the line out
        assert any(i["source"] == "code" and "4/28" in i["problem"] for i in rec["critique"]["issues"])
        assert "cả 28 lượt" not in rec["answer"]


def test_a_review_point_that_changes_nothing_is_no_point_and_names_the_draft_in_its_language() -> None:
    """R2 on 4178 (29/11): a reviewer point read "→ Draft khẳng định xếp hạng chéo…" in a Vietnamese
    answer, another ended "Fix: No change needed". The second is not a point to fix: it is left out
    (not counted, not sent to the revise); the first says "Bản nháp"."""
    for fix in ("Không cần sửa.", "không cần sửa gì", "No change needed.", "No change needed; the rows agree.", "no fix required",
                "Nothing to fix.", "Giữ nguyên.", "Keep as is", "N/A", "None"):  # fmt: skip
        assert critique.no_change(fix), fix
    for fix in ("Giữ nguyên số, bỏ chữ 'cao nhất'.", "Ghi 58/60 của M.", "Keep the number and drop the ranking.", "No ranking: put them side by side.",
                # Website's review of #300: a no-change opener followed by a turn or an instruction is a real fix
                "No change needed, but add the CI note.", "Không cần sửa, nhưng thêm ghi chú CI.", "No changes: drop the word best.",
                "Không cần sửa gì; chỉ ghi rõ lần lặp 0.", "No fix needed — however, say it is one seed."):  # fmt: skip
        assert not critique.no_change(fix), fix
    for fix in ("Không cần sửa; số khớp với dòng tra cứu.", "No change needed: the rows agree.", "No change needed — matches the 60-trial table."):
        assert critique.no_change(fix), fix  # a bare reason after it is still no change
    raw = json.dumps({"issues": [
        {"q": 6, "claim": "cao nhất trong năm run", "problem": "Draft khẳng định xếp hạng chéo giữa hai vòng.", "fix": "Bỏ chữ 'cao nhất'; the draft phải đặt cạnh nhau."},
        {"q": 1, "claim": "none of the 16 … is a success", "problem": "The rows give 0 successes, so no issue here.", "fix": "No change needed."},
    ]}, ensure_ascii=False)  # fmt: skip
    vi = critique.parse_issues(raw, "Vietnamese")
    assert vi is not None and len(vi) == 1
    assert vi[0]["problem"] == "Bản nháp khẳng định xếp hạng chéo giữa hai vòng." and vi[0]["fix"] == "Bỏ chữ 'cao nhất'; bản nháp phải đặt cạnh nhau."
    en = critique.parse_issues(raw, "English")
    assert en is not None and [i["problem"] for i in en] == ["Draft khẳng định xếp hạng chéo giữa hai vòng."]  # English keeps "draft"
    assert critique.parse_issues('{"issues": [{"claim": "x", "problem": "p", "fix": "Không cần sửa."}]}') == []
    # the reviewer is told so too
    for words in ("the language of the answer", "'bản nháp' in Vietnamese", "'the draft' in English", "leave out a point whose fix would be no change"):
        assert words in llm.REVIEW, words


def test_a_no_change_point_is_not_counted_nor_sent_to_the_revise(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    review = json.dumps({"issues": [json.loads(ONE_ISSUE)["issues"][0],
                                    {"q": 3, "claim": "M khác cảnh", "problem": "Draft đã nói rõ.", "fix": "Không cần sửa."}]}, ensure_ascii=False)  # fmt: skip
    evs, calls, rec = _run(idx, monkeypatch, review=review)
    crit = next(d for e, d in evs if e == "step" and d["kind"] == "critique")
    from_review = [i for i in crit["issues"] if i.get("source") == "review"]
    assert [i["claim"] for i in from_review] == ["M: 50/60 lượt mang khay tới bàn B"]
    revise_msg = next(c for k, c in calls if k == "revise")[-1]["content"]
    assert "M khác cảnh" not in revise_msg and "Không cần sửa" not in revise_msg
    assert "M khác cảnh" not in json.dumps(crit.get("view"), ensure_ascii=False)
