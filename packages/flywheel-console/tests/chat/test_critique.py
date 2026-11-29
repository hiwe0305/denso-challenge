"""Self-critique of a deep answer (design 29/11/2026 §6, §6.1): A understand, C draft (not sent),
D critique (code checks and a reviewer), E revise (the only text streamed); the code checks on a
quick answer. The model is a fake that answers by the system prompt of each call."""
# ruff: noqa: E501  (answers, rows and questions stay on one line each)

from __future__ import annotations

import json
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
DRAFT = f"{HEAD}\n\n**Bằng chứng**\n\n{TABLE}\n\n**Diễn giải**\n{RANK_1}\n{RANK_2}\n{WRONG_RUN}\n\n{TAIL}"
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
    return "draft"


def _fake(monkeypatch: pytest.MonkeyPatch, **texts: Any) -> list[tuple[str, Any]]:
    """``generate`` answering each call by its kind: understand, draft, review, revise. A text
    that is an exception is raised instead."""
    texts = {"understand": UNDERSTOOD, "draft": DRAFT, "review": NO_ISSUES, "revise": REVISED, **texts}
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
    return [d for e, d in evs if e == "step"]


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
    kept = REVISED.replace("- M: 58/60 lượt mang khay tới bàn B.", f"{RANK_1}\n{RANK_2}\n- M: 58/60 lượt mang khay tới bàn B.")
    evs, _, rec = _run(idx, monkeypatch, revise=kept)  # the revise keeps both lines
    crit = next(s for s in _steps(evs) if s["kind"] == "critique")
    code = [i["claim"] for i in crit["issues"] if i["source"] == "code"]
    assert RANK_1 in code and RANK_2 in code
    final = _screen(evs)
    assert "vị trí cao nhất" not in final and "đứng đầu" not in final and "thứ hạng" not in final
    assert final == rec["answer"] == REVISED
    rev = _steps(evs)[-1]
    assert rev["kind"] == "revise" and rev["dropped"] == [RANK_1, RANK_2]
    assert ("retract", {"reason": "checks"}) in evs


def test_the_r2_ranking_sentence_is_caught_by_the_code() -> None:
    rows = ["COMPARE60 | n=60 | runs=C_ALL,C_70,M | comparable=no"]
    real = "M vẫn đứng đầu ở mọi ngưỡng … thứ hạng không đổi"
    for line in (real, "Khi nới ngưỡng, thứ hạng không đổi.", "M vẫn giữ vị trí cao nhất"):
        hit = critique.banned(line, rows)
        assert len(hit) == 1 and hit[0]["kind"] == "ranking" and hit[0]["source"] == "code", line
    assert critique.banned(real, rows)[0]["phrase"] == "đứng đầu"
    # one round only: a ranking is not across rounds
    assert critique.banned(real, ["RESULT | run=M | round=jig-r1 | successes=136"]) == []
    # two round= values are two rounds too
    assert critique.banned(real, ["RUN | run=M | round=jig-r1", "RUN | run=C_70 | round=r1"])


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
    draft = f"{HEAD}\n\n**Diễn giải**\n{WRONG_RUN}\n\n{TAIL}"
    evs, _, rec = _run(idx, monkeypatch, draft=draft, revise=draft)  # the revise keeps it
    crit = next(s for s in _steps(evs) if s["kind"] == "critique")
    hit = [i for i in crit["issues"] if i["claim"] == WRONG_RUN]
    assert hit and hit[0]["source"] == "code" and "run M" in hit[0]["problem"] and "50" in hit[0]["problem"]
    final = _screen(evs)
    assert "50/60" not in final and final == rec["answer"] == f"{HEAD}\n\n**Diễn giải**\n\n{TAIL}".replace("\n\n\n", "\n\n")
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
def test_a_quick_answer_is_unchanged_and_only_checked(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    answer = f"{HEAD}\n{RANK_2}\n{WRONG_RUN}"
    evs, calls, rec = _run(idx, monkeypatch, mode="ask", draft=answer)
    assert [c[0] for c in calls] == ["draft"]  # no understand, review or revise call
    assert _screen(evs) == answer == rec["answer"]
    assert [e for e, _ in evs].index("token") < [e for e, _ in evs].index("step")
    assert _steps(evs) == [{"kind": "checks", "issues": len(rec["code_checks"])}]
    assert "50" in evs[-1][1]["unverified"] and "50" in rec["unverified"]
    kinds = {(i["check"], i.get("kind")) for i in rec["code_checks"]}
    assert ("banned", "ranking") in kinds and ("number_object", None) in kinds
    assert "understand" not in rec and "critique" not in rec and "revise" not in rec


def test_a_clean_quick_answer_has_no_step(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, _, rec = _run(idx, monkeypatch, mode="ask", draft=HEAD)
    assert _steps(evs) == [] and "code_checks" not in rec and evs[-1][1]["unverified"] == []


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
            "ROLLOUT | ep=M/l2-s1000103-r1 | seed=1000103 | level=2 | dist_cm=15,85"]  # fmt: skip
    ok = "M: 136/180 lượt thành công (75,6 %); ở mức 2, 59/90; seed 1000103 lệch 15,85 cm."
    assert critique.check_numbers(ok, rows, RUNS, hide=_HideN()) == []
    # a share never backs a count: "mark=50 %" is no 50 of M
    assert [i["number"] for i in critique.check_numbers("M: 50/180 lượt.", rows, RUNS, hide=_HideN())] == ["50"]
    # the level digit and the seed are ids, not numbers to check; a level gets its rows' numbers
    assert critique.check_numbers("Mức 2: 59/90 lượt.", rows, RUNS, hide=_HideN()) == []
    assert [i["number"] for i in critique.check_numbers("Mức 2: 77/90 lượt.", rows, RUNS, hide=_HideN())] == ["77"]
    assert [i["number"] for i in critique.check_numbers("Seed 1000103 lệch 9,5 cm.", rows, RUNS, hide=_HideN())] == ["9,5"]
    # run ids with digits are not numbers
    assert critique.check_numbers("C_70 và B_70.", rows, RUNS, hide=_HideN()) == []


def test_count_verb_and_video_wording() -> None:
    assert critique.banned("M đạt 47/60 lượt thành công.", [])[0]["kind"] == "count_verb"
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


def test_drop_lines_and_their_numbers() -> None:
    text = "A: 1/2.\n\n- M: 50/60.\n\nB."
    assert critique.drop_lines(text, ["- M: 50/60."]) == "A: 1/2.\n\nB."
    assert critique.drop_lines(text, []) == text
    assert critique.numbers_of(["- M: 50/60.", "x 50"]) == ["50", "60"]
