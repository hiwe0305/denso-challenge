"""Unverified numbers of a quick answer (Hiếu, 1/12/2026): a label is no unverified number, and
one correction pass rewrites the sentences that hold the rest. Live example of 1/12/2026: "Level
1, 2 trong kết quả eval của checkpoint run M là gì?" was answered with "đặt lệch (24/31)" where
the rows give 20/31."""
# ruff: noqa: E501  (answers, rows and questions stay on one line each)

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm, registry
from flywheel.console.chat.numbers import derived_numbers, label_numbers
from flywheel.console.paths import ConsolePaths
from test_analysis import _body, _hosted, _two_rounds
from test_empty_answer import _shown

ROWS = [
    "LEVEL | run=M | level=1 | successes=77 | n=90 | rate=85,6 %",
    "LEVEL | run=M | level=2 | successes=59 | n=90 | rate=65,6 % | failures=31",
    "FAILURE | run=M | level=2 | L-PLACE-POSE=20 | L-TRAY-TILT=8 | other=3",
]


def _unverified(answer: str, question: str = "") -> list[str]:
    return [n["text"] for n in llm.ground(answer, [question, *ROWS], question) if not n["grounded"]]


# ------------------------------------------------------------------ 1. label numbers
def test_a_confidence_level_is_a_label() -> None:
    for text in ("Tỉ lệ 65,6 % (CI 95 %: 55–75 %).", "khoảng tin cậy 95 % là 55–75 %", "a 95% confidence interval",
                 "Wilson 95 %", "95 % CI"):
        assert "95" in " ".join(label_numbers(text)), text
    # the bounds of the interval are results, not its level
    assert label_numbers("CI 95 %: 55–75 %") == ["95 %"]
    # a percent with no interval word next to it is a result
    assert label_numbers("M đạt 95 % ở mức 1 vòng trước") == ["1"]
    assert label_numbers("tỉ lệ 95 %, khoảng tin cậy rộng") == []


def test_a_level_step_or_round_number_is_a_label() -> None:
    assert label_numbers("Ở mức 2, M hỏng 31 lượt.") == ["2"]
    assert label_numbers("bước 4 (đặt khay) và vòng 1") == ["4", "1"]
    assert label_numbers("levels 1 and 2; step 3–4; lượt lặp 2; repeat 3") == ["1", "2", "3", "4", "2", "3"]
    # above the plain range a row must name it
    assert label_numbers("mức 15") == [] and label_numbers("mức 15", rows=["LEVEL | level=15 | n=9"]) == ["15"]


def test_a_count_after_a_label_word_is_no_label() -> None:
    # a fraction, a percent or a list joined by a comma after the label word: results
    assert label_numbers("mức 24/31") == [] and label_numbers("mức 65 %") == []
    assert label_numbers("mức 1, 3 lượt") == ["1"]
    assert label_numbers("đặt lệch (24/31) và khay nghiêng (8/31)") == []


def test_a_number_of_the_question_is_a_label() -> None:
    q = "Level 1, 2 trong kết quả eval của checkpoint run M là gì?"
    assert label_numbers("Level 1 và level 2 của M", q) == ["1", "2", "1", "2"]
    assert label_numbers("M thử 7 seed", "M có 7 seed không?") == ["7"]
    assert label_numbers("M thử 7 seed", "M có 8 seed không?") == []


def test_ground_marks_labels_and_keeps_wrong_counts() -> None:
    q = "Level 1, 2 trong kết quả eval của checkpoint run M là gì?"
    answer = "Ở mức 2 (bước 4), M hỏng chủ yếu do đặt lệch (24/31) và khay nghiêng (8/31); CI 95 %: 55–75 %."
    assert _unverified(answer, q) == ["24", "55", "75 %"]
    nums = llm.ground(answer, [q, *ROWS], q)
    assert [n["text"] for n in nums if n.get("label")] == ["4", "95 %"]  # "2" and "31" are in the rows already
    # the right count grounds as before; a wrong count is never a label, even beside "mức"
    assert _unverified("Ở mức 2, đặt lệch (20/31).", q) == []
    assert _unverified("Mức 2: đặt lệch 24/31.", q) == ["24"]
    # ground without a question keeps today's behaviour for every non-label number
    assert [n["text"] for n in llm.ground("đặt lệch 24/31", ROWS) if not n["grounded"]] == ["24"]


# ------------------------------------------------------------------ 2. dropping sentences
L2 = "Ở mức 2, M hỏng 31 lượt, chủ yếu là đặt lệch (24/31) và khay nghiêng (8/31)."
WRONG = f"**Kết luận:** Mức 1 tốt hơn mức 2. {L2}\n\n**Bằng chứng**\n- Mức 1: 77/90 lượt thành công.\n- {L2} Còn lại 3 lượt khác."


def test_drop_numbers_keeps_lines_headings_and_other_sentences() -> None:
    text, n = llm.drop_numbers(WRONG, {"24"})
    assert n == 2
    assert text == "**Kết luận:** Mức 1 tốt hơn mức 2.\n\n**Bằng chứng**\n- Mức 1: 77/90 lượt thành công.\n- Còn lại 3 lượt khác."
    # a line that only held the sentence goes, with its bullet
    assert llm.drop_numbers(f"- Mức 1: 77/90.\n- {L2}", {"24"}) == ("- Mức 1: 77/90.", 1)
    # nothing to drop: the answer as it was, spacing and all
    assert llm.drop_numbers(WRONG + "\n\n\n", {"99"}) == (WRONG + "\n\n\n", 0)


def test_drop_numbers_in_a_table_blanks_the_cell_and_keeps_the_shape() -> None:
    table = "| Mức | Đặt lệch | Khay nghiêng |\n|---|---|---|\n| 1 | 9/13 | 2/13 |\n| 2 | 24/31 | 8/31 |"
    text, n = llm.drop_numbers(table, {"24"})
    assert n == 1 and text == table.replace("| 24/31 |", "| — |")
    # a header row is never touched
    assert llm.drop_numbers(table, {"1"})[0].split("\n")[0] == table.split("\n")[0]


def test_drop_numbers_on_a_line_only_touches_that_line() -> None:
    line = "- M: 50/60 lượt mang khay tới bàn B."
    text = f"- C_70: 50/60 lượt.\n{line}"
    assert llm.drop_numbers(text, set(), {line: {"50"}}) == ("- C_70: 50/60 lượt.", 1)


def test_drop_numbers_drops_a_wrong_chart_whole() -> None:
    chart = '```chart\n{"type": "bar", "title": "M", "x": ["a", "b", "c", "d"], "series": [{"name": "M", "data": [1, 2, 3, 99]}]}\n```'
    text = f"**M** 77/90.\n\n{chart}\n\nHết."
    assert llm.drop_numbers(text, set(), charts_bad={0}) == ("**M** 77/90.\n\nHết.", 1)
    assert llm.drop_numbers(text, {"77"})[0] == f"{chart}\n\nHết."  # a heading goes with the last of its text
    assert llm.drop_numbers("**M: 24/31.** Hết.", {"24"}) == ("Hết.", 1)  # a bold sentence is text


def test_drop_general_reuses_the_helper_and_keeps_a_heading() -> None:
    text = "**Kết luận:** Theo hiểu biết chung, G1 có 23–43 DoF. Action có 36 chiều."
    assert llm.drop_general(text) == "**Kết luận:** Action có 36 chiều."


# ------------------------------------------------------------------ 3. the correction pass of a turn
Q = "Level 1, 2 trong kết quả eval của checkpoint run M là gì?"
HEAD = "**Kết luận:** Ở mức 2, M hỏng 31/90 lượt."
L1 = "- Mức 1: 77/90 lượt thành công (85,6 %)."
FIRST = f"{HEAD} Chủ yếu là đặt lệch (24/31) và khay nghiêng (8/31).\n{L1}"
FIXED = f"{HEAD} Chủ yếu là đặt lệch (20/31) và khay nghiêng (8/31).\n{L1}"
S24 = "Chủ yếu là đặt lệch (24/31) và khay nghiêng (8/31)."
S20 = "Chủ yếu là đặt lệch (20/31) và khay nghiêng (8/31)."


def _fx(*pairs: tuple[str, str]) -> str:
    """The fix pass's reply: the sentences it changes, as llm.FIX_NUMBERS asks."""
    return json.dumps({"fixes": [{"old": o, "new": n} for o, n in pairs]}, ensure_ascii=False)


CAPS: list[Any] = []  # the token cap of each fix call


def _rows(name: str, args: Any, ctx: Any = None) -> dict[str, Any]:
    return {"ok": True, "model": "\n".join(ROWS), "ui": None}


def _turn(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, first: str, fix: str | BaseException | None = None,
          mode: str = "ask", q: str = "", call: Any = _rows) -> tuple[list[tuple[str, Any]], list[str], dict[str, Any]]:  # fmt: skip
    """One turn whose every lookup returns ``call``'s rows (``ROWS``); the model writes ``first``,
    then ``fix`` when asked to correct its numbers. Returns the events, the kind of each model
    call and the record."""
    _two_rounds(idx)
    _hosted(monkeypatch)
    monkeypatch.setattr(registry, "call", call)
    kinds: list[str] = []

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        head, last = str(msgs[0].get("content") or ""), str(msgs[-1].get("content") or "")
        if head == llm.UNDERSTAND:
            kinds.append("understand")
            yield "end", ('{"question": "", "objects": {}}', [], 1, 1)
            return
        if head.startswith(llm.REVIEW[:60]):
            kinds.append("review")
            yield "end", ('{"issues": []}', [], 1, 1)
            return
        if last.startswith(llm.FIX_NUMBERS[:40]):
            kinds.append("fix")
            CAPS.append(a[0] if a else None)
            if isinstance(fix, BaseException):
                raise fix
            text = fix if fix is not None else first
        elif not any(m.get("role") == "tool" for m in msgs):
            kinds.append("lookup")
            yield "end", ("", [{"name": "round_report", "arguments": {}}], 1, 1)
            return
        else:
            kinds.append("answer")
            text = first
        for i in range(0, len(text), 9):
            yield "tok", text[i : i + 9]
        yield "end", (text, [], 3, 2)

    monkeypatch.setattr(llm, "generate", gen)
    evs = list(llm.events(_body(q or Q, "jig-r1", mode=mode)))
    assert evs[-1][0] == "done", evs[-1]
    rec = [json.loads(ln) for f in sorted(idx.chat.glob("2*.jsonl")) for ln in f.read_text(encoding="utf-8").splitlines()][-1]
    return evs, kinds, rec


def _after_tools(rec: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = rec["nodes"]
    last_tool = max(i for i, n in enumerate(nodes) if n["type"] == "tool")
    return [n for n in nodes[last_tool + 1 :] if n["type"] == "generation"]


def test_the_fix_pass_rewrites_a_wrong_count(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, kinds, rec = _turn(idx, monkeypatch, FIRST, _fx((S24, S20)))
    assert kinds[-2:] == ["answer", "fix"]
    done = evs[-1][1]
    assert _shown(evs) == FIXED == rec["answer"] and "24/31" not in rec["answer"]
    assert done["unverified"] == [] and rec["unverified"] == []
    assert rec["fix_unverified"] == {"before": ["24"], "after": [], "dropped_sentences": 0}
    assert ("retract", {"reason": "fix_numbers"}) in evs
    # the draft was on screen, then taken back: the tokens after the retract are the corrected answer
    at = evs.index(("retract", {"reason": "fix_numbers"}))
    assert "".join(d["text"] for e, d in evs[at:] if e == "token") == FIXED
    gens = _after_tools(rec)
    assert len(gens) == 2 and gens[-1]["pass"] == "fix_numbers" and "pass" not in gens[0]
    # the instruction names the number and keeps the rest
    steps = [d for e, d in evs if e == "step"]
    assert [s["kind"] for s in steps][-2:] == ["fix", "checks"]
    assert steps[-2]["view"]["lines"][0] == "Số chưa kiểm chứng ở bản đầu: 24."


def test_a_number_still_wrong_after_the_fix_drops_its_sentence(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, kinds, rec = _turn(idx, monkeypatch, FIRST, _fx((S24, S24)))  # the fix pass writes 24 again
    assert kinds[-2:] == ["answer", "fix"]
    assert _shown(evs) == rec["answer"] == f"{HEAD}\n{L1}"  # the other sentences stay
    assert rec["fix_unverified"] == {"before": ["24"], "after": ["24"], "dropped_sentences": 1}
    assert evs[-1][1]["unverified"] == [] and ("retract", {"reason": "fix_numbers"}) in evs


def test_a_failed_fix_pass_drops_the_sentence_of_the_draft(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, _, rec = _turn(idx, monkeypatch, FIRST, RuntimeError("gateway"))
    assert _shown(evs) == rec["answer"] == f"{HEAD}\n{L1}"
    assert rec["fix_unverified"]["reason"].startswith("error") and rec["fix_unverified"]["dropped_sentences"] == 1
    assert evs[-1][1]["unverified"] == []


def test_a_clean_answer_gets_no_fix_pass(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, kinds, rec = _turn(idx, monkeypatch, FIXED)
    assert "fix" not in kinds and len(_after_tools(rec)) == 1
    assert "fix_unverified" not in rec and "retract" not in [e for e, _ in evs]
    assert _shown(evs) == FIXED and evs[-1][1]["unverified"] == []
    assert [d["kind"] for e, d in evs if e == "step"][-1] == "checks"


def test_a_deep_answer_keeps_its_critique_and_gets_no_fix_pass(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, kinds, rec = _turn(idx, monkeypatch, FIRST, FIXED, mode="investigate")
    assert "fix" not in kinds and "review" in kinds
    assert "fix_unverified" not in rec and not any(n.get("pass") for n in rec["nodes"])
    assert "24" in evs[-1][1]["unverified"] and "24/31" in _shown(evs)  # unchanged: listed, not rewritten


def test_the_fix_pass_skips_a_turn_with_a_held_result(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    held = "- C70_R1 sau vòng: 7/60 lượt thành công."
    evs, kinds, rec = _turn(idx, monkeypatch, f"{FIRST}\n{held}")
    assert "fix" not in kinds and "fix_unverified" not in rec
    assert rec.get("held_rewrite") and "24" in evs[-1][1]["unverified"]


# ------------------------------------------------------------------ 4. numbers of another round (live 1/12/2026)
QC = "Vì sao run C_70 hỏng nhiều ở bước đặt?"
# the rows of run C_70 are tagged with its own round, not the round of the top bar (jig-r1)
R1_ROWS = ["RUN | round=r1 | run=C_70 | failed=50 | n=60", "FAILURE | label=Đặt lệch | C_70=32 | B_70=30",
           "FAILURE | run=C_70 | failure=Đặt lệch | rollouts=32"]  # fmt: skip
OPEN = "Run C_70 (vòng tray-r1): hỏng **50/60 lượt**, chủ yếu **đặt lệch 32 lượt**."


def _two_round_rows(name: str, args: Any, ctx: Any = None) -> dict[str, Any]:
    if name in ("failure_table", "run_card"):
        return {"ok": True, "model": "\n".join(R1_ROWS), "ui": None, "round": "r1"}
    return {"ok": True, "model": "\n".join(ROWS), "ui": None, "round": "jig-r1"}


def test_another_rounds_numbers_are_never_rewritten_or_dropped(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """Live 1/12/2026: the opening sentence of C_70 (50/60, 32) was dropped because its rows are of
    tray-r1. Only a number no row gives (99 here) goes to the pass; 50/60 and 32 stay, listed as
    unverified for this round and marked round_mismatch."""
    first = f"{OPEN} Thêm 99 lượt hỏng khác.\n- Mức 2: hỏng 31/90."
    fixed = f"{OPEN}\n- Mức 2: hỏng 31/90."
    evs, kinds, rec = _turn(idx, monkeypatch, first, _fx(("Thêm 99 lượt hỏng khác.", "")), q=QC, call=_two_round_rows)
    assert any(n["type"] == "tool" and n.get("round") == "r1" for n in rec["nodes"])  # the case: rows of another round
    assert kinds[-1] == "fix" and rec["fix_unverified"]["before"] == ["99"]
    assert _shown(evs) == rec["answer"] == fixed and OPEN in rec["answer"]
    done = evs[-1][1]
    assert {"50", "60", "32"} <= set(done["unverified"]) and set(done["round_mismatch"]) == set(done["unverified"])


def test_only_another_rounds_numbers_get_no_fix_pass(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, kinds, rec = _turn(idx, monkeypatch, OPEN, q=QC, call=_two_round_rows)
    assert "fix" not in kinds and "fix_unverified" not in rec and _shown(evs) == OPEN
    assert {"50", "32"} <= set(evs[-1][1]["round_mismatch"])


# ------------------------------------------------------------------ 5. derived numbers (live 1/12/2026)
def test_a_percent_beside_its_fraction_is_derived() -> None:
    rows = ["LEVEL | run=M | level=2 | failures=31 | n=90"]
    assert derived_numbers("Mức 2: 31/90 lượt hỏng (34,4 %).", rows) == ["34,4 %"]
    assert derived_numbers("| M | 31/90 (34 %) |", rows) == ["34 %"]  # a table cell
    # the shown precision decides: 34,5 % is no 31/90, nor a percent in another sentence
    assert derived_numbers("Mức 2: 31/90 lượt hỏng (34,5 %).", rows) == []
    assert derived_numbers("Mức 2: 31/90 lượt hỏng. Tỉ lệ 34,4 %.", rows) == []
    # a fraction the rows do not give derives nothing
    assert derived_numbers("Mức 2: 24/31 lượt (77,4 %).", rows) == []


def test_the_other_part_of_a_count_is_derived() -> None:
    rows = ["RESULT | run=C_70 | successes=10 | n=60"]
    assert derived_numbers("C_70 hỏng 50/60 lượt.", rows) == ["50"]
    assert derived_numbers("C_70 hỏng 50/60 lượt (83,3 %).", rows) == ["50", "83,3 %"]
    assert derived_numbers("C_70 hỏng 49/60 lượt.", rows) == []
    # 60 and 10 in two different rows: no count
    assert derived_numbers("C_70 hỏng 50/60 lượt.", ["RESULT | successes=10", "RUN | n=60"]) == []


def test_no_free_sum_or_difference_is_derived() -> None:
    rows = ["FAILURE | run=C_70 | Đặt lệch=32 | Khay nghiêng=10 | Rơi=7 | Khác=1", "RESULT | successes=10 | n=60"]
    assert derived_numbers("32 + 10 + 7 + 1 = 50 lượt hỏng.", rows) == []
    assert derived_numbers("C_70 hỏng 50 lượt.", rows) == []  # the complement needs its fraction
    assert derived_numbers("Chênh 22 lượt (32 - 10).", rows) == []


def test_ground_marks_derived_numbers() -> None:
    nums = llm.ground("C_70 hỏng 50/60 lượt (83,3 %); 31/90 (34,4 %).", ["RESULT | run=C_70 | successes=10 | n=60", *ROWS])
    assert all(n["grounded"] for n in nums), nums
    assert [n["text"] for n in nums if n.get("derived")] == ["50", "83,3 %", "34,4 %"]


def test_a_derived_percent_gets_no_fix_pass(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    answer = f"{HEAD} Tức là 31/90 lượt hỏng (34,4 %).\n{L1}"
    evs, kinds, rec = _turn(idx, monkeypatch, answer)
    assert "fix" not in kinds and "fix_unverified" not in rec and evs[-1][1]["unverified"] == []


# ------------------------------------------------------------------ 6. list ordinals (live 1/12/2026)
def test_a_list_marker_is_a_label() -> None:
    text = "Các bước:\n6. **Bước đặt khay**: lệch 20/31.\n  1) tiếp cận\n12) nhả khay"
    assert label_numbers(text) == ["6", "1", "12"]
    assert [n["text"] for n in llm.ground(text, ROWS) if not n["grounded"]] == []
    # a number in prose, or a list number not at the start of a line, is no marker
    assert label_numbers("Kiến trúc 3 tầng. Xem mục 6. Bước sau.") == []
    assert [n["text"] for n in llm.ground("- Kiến trúc 4 tầng.", ROWS) if not n["grounded"]] == ["4"]


def test_a_count_in_prose_the_rows_lack_loses_only_its_number(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """Live 1/12/2026: "kiến trúc 3 tầng" was rewritten without the 3; the code keeps that
    rewritten sentence (nothing left unverified) and drops nothing."""
    first = f"{FIXED}\n- Pipeline có kiến trúc 4 tầng, đọc từ dữ liệu tra cứu."
    fixed = f"{FIXED}\n- Pipeline có kiến trúc nhiều tầng, đọc từ dữ liệu tra cứu."
    pair = ("Pipeline có kiến trúc 4 tầng, đọc từ dữ liệu tra cứu.", "Pipeline có kiến trúc nhiều tầng, đọc từ dữ liệu tra cứu.")
    evs, kinds, rec = _turn(idx, monkeypatch, first, _fx(pair))
    assert kinds[-1] == "fix" and rec["fix_unverified"] == {"before": ["4"], "after": [], "dropped_sentences": 0}
    assert _shown(evs) == rec["answer"] == fixed and evs[-1][1]["unverified"] == []


# ------------------------------------------------------------------ 7. the pass writes only what it changes
def test_the_fix_pass_asks_for_the_changed_sentences_only(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """Latency (live 1/12/2026: 6-12 s to write the whole answer again): the pass replies with the
    sentences it changes, as JSON, under a token cap; the code puts them in place."""
    CAPS.clear()
    evs, kinds, rec = _turn(idx, monkeypatch, FIRST, _fx((S24, S20)))
    assert CAPS == [llm.FIX_TOKENS] and '"fixes"' in llm.FIX_NUMBERS
    [gen] = [n for n in rec["nodes"] if n.get("pass") == "fix_numbers"]
    assert gen["fixes"] == 1 and "reason" not in gen


def test_a_fix_can_change_no_other_sentence() -> None:
    # an old sentence that holds no number of the pass, or that is not in the answer, is ignored
    fixes = [(L1, "- Mức 1: tốt."), ("Câu không có trong câu trả lời 24.", "x"), (S24, S20)]
    assert llm.apply_fixes(FIRST, fixes, ["24"]) == (FIXED, 1)
    # dropping the only sentence of a bullet takes the bullet; a heading keeps its other sentence
    text, n = llm.apply_fixes(f"{HEAD} {S24}\n- Thêm 24 lượt.\n{L1}", [(S24, ""), ("Thêm 24 lượt.", "")], ["24"])
    assert (text, n) == (f"{HEAD}\n{L1}", 2)


def test_an_unreadable_fix_reply_falls_back_to_the_code(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, _, rec = _turn(idx, monkeypatch, FIRST, "Đây là câu trả lời đã sửa, không phải JSON.")
    assert rec["fix_unverified"]["reason"] == "unparsed" and rec["fix_unverified"]["dropped_sentences"] == 1
    assert _shown(evs) == rec["answer"] == f"{HEAD}\n{L1}" and evs[-1][1]["unverified"] == []


def test_failure_count_must_match_its_label_and_level(
    idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrong = "Mức 2: đặt lệch (24/31)."
    right = "Mức 2: đặt lệch (20/31)."

    def facts(name: str, args: Any, ctx: Any = None) -> dict[str, Any]:
        return {
            "ok": True, "round": "jig-r1", "ui": None,
            "model": "FAILURES | run=M | scope=mức 2 | failed=31 | n=90 | Đặt lệch=20 | Khay nghiêng=8\n"
                     "ROSTER | run=M | examples=24",
        }

    evs, kinds, rec = _turn(idx, monkeypatch, wrong, _fx((wrong, right)), call=facts)
    assert kinds[-1] == "fix" and rec["fix_unverified"]["before"] == ["24"]
    assert _shown(evs) == right
