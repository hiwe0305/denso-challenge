"""Unverified numbers of a quick answer (Hiếu, 1/12/2026): a label is no unverified number, and
one correction pass rewrites the sentences that hold the rest. Live example of 1/12/2026: "Level
1, 2 trong kết quả eval của checkpoint run M là gì?" was answered with "đặt lệch (24/31)" where
the rows give 20/31."""
# ruff: noqa: E501  (answers, rows and questions stay on one line each)

from __future__ import annotations

from flywheel.console.chat import llm
from flywheel.console.chat.numbers import label_numbers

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

