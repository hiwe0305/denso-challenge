"""W5 on the answer itself (Website, 29/11/2026): no line gives a held run a test result.

The N3 replay of master 7832caf6 wrote "C70_R1 sau vòng | 7/60 lượt thành công (11,7 %)", the
7/60 of B_70; the number check passed it because 7/60 is in the tool rows.
"""
# ruff: noqa: E501

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import held_guard, llm, tools_round
from flywheel.console.paths import ConsolePaths
from test_analysis import _body, _hosted, _two_rounds

NAMES = ["C70_R1", "C70R1", "R181"]
W5_VI, W5_EN = tools_round.WITHHELD

N3_Q = ("Ở vòng 1, đi từ lỗi đến dữ liệu: cụm lỗi nào được chọn, sinh bao nhiêu dữ liệu, tốn bao nhiêu, "
        "và kết quả sau khi train lại thế nào?")  # fmt: skip
# the answer of the N3 replay, cut to its parts (the table row is the leak)
N3_ANSWER = """**Kết luận:** Ở vòng 1 (tray-r1), cụm đặt lệch được chọn.

| Bước | Giá trị |
|---|---|
| Cụm được chọn | c1, đặt lệch |
| C70_R1 sau vòng | 7/60 lượt thành công (11,7 %), khoảng 5,8–22,2 % |
| Chi phí | 109,22 CU |

- B_70: 7/60 lượt thành công.
- C70_R1 train 100.000/100.000 bước trên A100, 8,6 h, loss 0,012."""


def _turn(q: str, answer: str, monkeypatch: pytest.MonkeyPatch, rnd: str = "r1", mode: str = "ask") -> tuple[list[tuple[str, Any]], list[Any]]:
    """One turn with a model that writes ``answer`` in chunks of 3 characters."""
    _hosted(monkeypatch)
    calls: list[Any] = []

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        calls.append(msgs)
        for i in range(0, len(answer), 3):
            yield "tok", answer[i : i + 3]
        yield "end", (answer, [], 1, 1)

    monkeypatch.setattr(llm, "generate", gen)
    body = _body(q, rnd, mode=mode)
    return list(llm.events(body)), calls


def _screens(evs: list[tuple[str, Any]]) -> list[str]:
    """Every state of the answer on screen, as the web client builds it (token, retract)."""
    screen, out = "", []
    for e, d in evs:
        if e == "retract":
            screen = ""
        elif e == "token":
            screen += d.get("text", "")
        else:
            continue
        out.append(screen)
    return out


def _leaks(text: str) -> bool:
    """A line that names C70_R1 or R181 with a result."""
    return any(held_guard._rx(NAMES).search(ln) and held_guard.has_result(ln) for ln in text.splitlines())  # type: ignore[union-attr]


# ------------------------------------------------------------------ the question
@pytest.mark.parametrize("q", [
    N3_Q, "Kết quả sau khi huấn luyện lại thế nào?", "Model train lại có tốt hơn không?",
    "What was the result after retraining?", "How did the model do once it was trained again?",
])  # fmt: skip
def test_a_question_about_the_result_after_retraining_is_held(idx: ConsolePaths, q: str) -> None:
    _two_rounds(idx)
    assert tools_round.asks_held(q)


def test_n3_gets_the_w5_sentence_before_any_model(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    evs, calls = _turn(N3_Q, N3_ANSWER, monkeypatch, mode="investigate")
    assert calls == []  # no model words it
    assert evs[-1][0] == "done" and _screens(evs)[-1].strip() == W5_VI


# ------------------------------------------------------------------ the answer
def test_n3_answer_from_a_model_gets_w5_on_its_held_row_and_never_shows_it(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    # the same question without the part asks_held catches: the model answers, and writes the row
    q = "Ở vòng 1, đi từ lỗi đến dữ liệu: cụm lỗi nào được chọn, sinh bao nhiêu dữ liệu, tốn bao nhiêu?"
    assert not tools_round.asks_held(q)
    evs, calls = _turn(q, N3_ANSWER, monkeypatch)
    assert calls  # the model wrote it
    screens = _screens(evs)
    assert not any(_leaks(s) for s in screens)  # not even for a moment
    final = screens[-1]
    assert "| C70_R1 sau vòng | — |" in final and W5_VI in final
    assert "7/60 lượt thành công (11,7 %)" not in final
    # the other run's line and C70_R1's training progress stay
    assert "- B_70: 7/60 lượt thành công." in final
    assert "- C70_R1 train 100.000/100.000 bước trên A100, 8,6 h, loss 0,012." in final
    done = evs[-1][1]
    assert evs[-1][0] == "done" and "11,7" not in str(done["numbers"])
    # the turn recorded in the chat log is the answer on screen
    rec = [json.loads(ln) for f in sorted(idx.chat.glob("2*.jsonl")) for ln in f.read_text(encoding="utf-8").splitlines()][-1]
    assert rec["answer"] == final.strip() and rec["held_rewrite"] is True


def test_a_held_line_alone_becomes_the_sentence(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    answer = "C70_R1 sau vòng: 7/60 lượt thành công.\nC_70: 10/60."
    evs, _ = _turn("Tóm tắt vòng 1", answer, monkeypatch)
    assert _screens(evs)[-1] == W5_VI + "\nC_70: 10/60." == held_guard.fix(answer, NAMES, W5_VI)


def test_an_english_answer_gets_the_english_sentence(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    answer = "Round 1 picked the misplaced cluster.\n\n- C70_R1 after the new data: 7/60 successes (11.7 %), CI 5.8-22.2 %.\n- C_70: 10/60 successes."
    evs, calls = _turn("Summarize round 1 for me", answer, monkeypatch)
    assert calls
    screens = _screens(evs)
    assert not any(_leaks(s) for s in screens)
    assert screens[-1] == "Round 1 picked the misplaced cluster.\n\n- " + W5_EN + "\n- C_70: 10/60 successes."


def test_training_progress_of_the_held_run_is_not_blocked(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    answer = ("C70_R1 đã train xong 100.000/100.000 bước trên GPU A100, 8,63 h VM, loss cuối 0,0121, 56,15 CU.\n\n"
              "| Run | Bước | Giờ VM | GPU |\n|---|---|---|---|\n| C70_R1 | 100.000/100.000 | 8,63 h | A100 |")  # fmt: skip
    evs, calls = _turn("Tiến độ train của các run vòng 1", answer, monkeypatch)
    assert calls
    assert _screens(evs)[-1] == answer and W5_VI not in _screens(evs)[-1]
    assert held_guard.fix(answer, NAMES, W5_VI) == answer


# ------------------------------------------------------------------ tables, charts, the stream
def test_a_table_column_of_the_held_run_loses_its_results() -> None:
    answer = "| Chỉ số | C_70 | C70_R1 |\n|---|---|---|\n| Thành công | 10/60 | 7/60 |\n| Bước train | 100.000 bước | 100.000 bước |\n\nHết."
    assert held_guard.fix(answer, NAMES, W5_VI) == (
        "| Chỉ số | C_70 | C70_R1 |\n|---|---|---|\n| Thành công | 10/60 | — |\n| Bước train | 100.000 bước | 100.000 bước |\n"
        f"\n{W5_VI}\n\nHết."
    )


def test_a_stage_named_step_is_no_training_progress() -> None:
    # "Bước đặt" is the place stage: its share under C70_R1 is a result; a "%" in a progress column too
    answer = "| Chỉ số | C_70 | C70_R1 |\n|---|---|---|\n| Bước đặt | 50 % | 40 % |\n| Bước train | 100.000 | 100 % thành công |"
    out = held_guard.fix(answer, NAMES, W5_VI)
    assert "| Bước đặt | 50 % | — |" in out and "| Bước train | 100.000 | — |" in out and out.endswith(W5_VI)


def test_a_chart_loses_the_held_series_and_category() -> None:
    chart = '```chart\n{"type": "bar", "x": ["C_70", "C70_R1"], "series": [{"name": "succ", "data": [10, 7]}]}\n```'
    out = held_guard.fix(chart, NAMES, W5_VI)
    assert out == '```chart\n{"type": "bar", "x": ["C_70"], "series": [{"name": "succ", "data": [10]}]}\n```\n' + W5_VI
    only = '```chart\n{"type": "bar", "x": ["a"], "series": [{"name": "R181", "data": [7]}]}\n```'
    assert held_guard.fix(only, NAMES, W5_VI) == W5_VI  # nothing left of it


def test_the_stream_gives_the_same_text_as_the_whole_answer() -> None:
    answer = N3_ANSWER + "\n\n```chart\n" + '{"x": ["C_70", "C70_R1"], "series": [{"name": "s", "data": [10, 7]}]}' + "\n```\nHết."
    for size in (1, 2, 5, 17):
        st = held_guard.Stream(NAMES, W5_VI)
        evs: list[tuple[str, str]] = []
        for i in range(0, len(answer), size):
            evs += st.feed(answer[i : i + size])
        evs += st.flush()
        screens = _screens([(e, {"text": t}) for e, t in evs])
        assert screens[-1] == held_guard.fix(answer, NAMES, W5_VI), size
        assert not any(_leaks(s) for s in screens), size


def test_a_line_partly_on_screen_is_taken_back_and_sent_again() -> None:
    st = held_guard.Stream(NAMES, W5_VI)
    evs = st.feed("Mở đầu.\nThành công nhiều nhất là ") + st.feed("C70_R1 với 7/60.\nHết.") + st.flush()
    assert ("retract", "") in evs
    screens = _screens([(e, {"text": t}) for e, t in evs])
    assert screens[-1] == "Mở đầu.\n" + W5_VI + "\nHết." and not any(_leaks(s) for s in screens)


def test_no_held_run_means_no_change() -> None:
    st = held_guard.Stream([], W5_VI)
    assert st.feed("C70_R1: 7/60") == [("token", "C70_R1: 7/60")] and st.flush() == []
    assert held_guard.fix("C70_R1: 7/60", [], W5_VI) == "C70_R1: 7/60"


# ------------------------------------------------------------------ Group 2: L2 only (Hiếu, 29/11/2026)
L2_Q = "Phân tích chuyên sâu vì sao vòng 1 chỉ được 5–10/60 lượt thành công"
L2_ANSWER = ("**Kết luận:** Ở vòng 1 (tray-r1), bốn run có 5–10/60 lượt thành công; lỗi chính là đặt lệch.\n\n"
             "**Bằng chứng**\n\n| Run | Thành công |\n|---|---|\n| C_70 | 10/60 |\n| C_ALL | 5/60 |\n\n"
             "**Diễn giải**\n- Khay tới bàn B nhiều hơn số lượt đặt đúng.\n\n**Giới hạn**\n- Một seed, mô phỏng.")  # fmt: skip


@pytest.mark.parametrize("q", [
    L2_Q, "Why did round 1 only reach 5–10/60 successes?", "Vì sao vòng 1 chỉ được 10/60 lượt thành công?",
    "Phân tích vòng 1: vì sao chỉ đạt 5-10/60?",
])  # fmt: skip
def test_round_1_as_a_whole_is_not_held(idx: ConsolePaths, q: str) -> None:
    _two_rounds(idx)
    assert not tools_round.asks_held(q)


@pytest.mark.parametrize("q", [
    "C70_R1 thi lại thế nào?",  # J4 turn 1
    "Vậy tiến độ train của C70_R1 ra sao?",  # J4 turn 2: names the held run, unchanged
    N3_Q, "Vòng 1 chỉ đạt 4/60 phải không?", "Vòng 1 bản mới chỉ được 4/60 đúng không?",
    "Vì sao C70_R1 chỉ được 5–10/60?", "Phân tích kết quả thi lại của vòng 1", "Why did the retest of round 1 only reach 4/60?",
])  # fmt: skip
def test_the_held_cases_stay_held(idx: ConsolePaths, q: str) -> None:
    _two_rounds(idx)
    assert tools_round.asks_held(q)


def test_l2_gets_a_full_deep_answer_about_round_1(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_rounds(idx)
    evs, calls = _turn(L2_Q, L2_ANSWER, monkeypatch, rnd="jig-r1", mode="investigate")
    assert calls  # the model writes it, from the round's report
    final = _screens(evs)[-1]
    assert W5_VI not in final and "**Kết luận:**" in final and "**Giới hạn**" in final
    tools = [d for e, d in evs if e == "tool_result"]
    assert tools and tools[0]["name"] == "round_report" and tools[0].get("round") == "r1"
    assert not any(_leaks(s) for s in _screens(evs))


def test_a_deep_answer_states_no_cause_without_a_control_run(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """L2 on #276 (Website, 29/11/2026): the deep answer said "Đây là lỗi kỹ năng ở bước đặt, không
    phải lỗi do thiếu dữ liệu", a cause no control run supports. The deep reading rules forbid it
    and say what the conclusion gives instead: where the failures sit."""
    rule = llm.DEEP_NO_CAUSE
    assert rule.startswith("Without a control run on the same conditions, never state a cause, and never that a result is not caused by the data")
    for phrase in ("'lỗi kỹ năng'", "'không phải do thiếu dữ liệu'", "where the failures sit", "carried to table B",
                   "placed off by more than 5 cm", "the missing control run goes under Limits"):
        assert phrase in rule, phrase
    for count, nxt in (("four", llm.DEEP_NO_NEXT), ("five", llm.DEEP_NEXT)):  # with or without next steps
        assert rule in llm.DEEP.format(count=count, parts="p", next_rule=nxt)
    _two_rounds(idx)
    _, calls = _turn(L2_Q, L2_ANSWER, monkeypatch, rnd="jig-r1", mode="investigate")
    # P3: the first call of a deep turn reads the question (step A); the draft call comes after it
    drafts = [c[0]["content"] for c in calls if "Mode: DEEP ANALYSIS" in c[0]["content"]]
    assert drafts and rule in drafts[0]
