"""Why one way of working was chosen over another, and a plan shipped as the answer (live console,
1/12/2026): "Vì sao chọn sinh dữ liệu synthetic thay vì thu thêm teleop?" forced only the round's
report, and the model's second generation, a plan to call method_notes, was sent verbatim."""
# ruff: noqa: E501  (one question or answer per line)

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm, registry
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import runner
from test_empty_answer import _records, _shown
from test_llm import FakeTunnel
from test_method_notes import notes_idx  # noqa: F401
from test_method_probe import JIG, _probe  # noqa: F401

CHOICE = "Vì sao chọn sinh dữ liệu synthetic thay vì thu thêm teleop?"
LEAKED = ("...để tránh suy diễn từ ngoài dữ liệu, tôi tra ghi chú phương pháp trước. (Gọi tra cứu.) Suy đoán ngoài số liệu "
          "là điều tôi tránh — nên tra thêm ghi chú phương pháp. Cuối cùng gọi `method_notes` để tìm lý do chọn dữ liệu synthetic.")  # fmt: skip
GOOD = "Synthetic S1 do planner sinh, rẻ hơn teleop theo ghi chú phương pháp."


@pytest.mark.parametrize(
    "text",
    [
        LEAKED,
        "Tôi sẽ gọi `round_report` trước.",
        "method_notes() trả về các dòng FACT.",
        "(Gọi tra cứu.) Kết quả sau.",
        "Tôi tra ghi chú phương pháp trước.",
        "Cần tra thêm ghi chú phương pháp.",
        "Calling `run_card` now.",
        "I will call the notes first.",
        "... và đây là phần tiếp theo.",
        "…vì vậy cần tra ghi chú.",
    ],
)
def test_a_plan_to_call_a_tool_is_internal(text: str) -> None:
    assert llm.looks_internal(text)


@pytest.mark.parametrize(
    "text",
    [
        "Theo **Cách làm** (ghi chú phương pháp), mức 1 đổi vị trí khay.",  # a tool's label in prose
        "Kết quả tra cứu cho thấy run M đạt 77/90 ở mức 1.",  # "tra cứu" in a normal sentence
        "Bảng **Báo cáo vòng** cho thấy C_70 đạt 10/60.",
        "Run M đạt 77/90 ở mức 1... và 59/90 ở mức 2.",  # "..." inside a sentence
        "...Run M đạt 77/90.",  # "..." then a capital: no hidden reasoning
        "Ghi chú: dữ liệu teleop thu bằng PICO.",
    ],
)
def test_a_normal_answer_is_not_internal(text: str) -> None:
    assert not llm.looks_internal(text)


@pytest.mark.parametrize(
    "q",
    [
        CHOICE,
        "Tại sao dùng planner mà không thu thêm teleop?",
        "Why use synthetic data instead of more teleop?",
        "Vì sao chọn cảnh đồ gá jig2 thay vì cảnh cũ?",
    ],
)
def test_why_one_method_over_another_reads_the_notes_first(probe: ConsolePaths, q: str) -> None:
    assert registry.asks_method(q) == "topic"
    forced = registry.forced_tools(q, "#/home")
    assert forced[0] == "method_notes"


def test_the_live_choice_question_keeps_the_rounds_lookup_after_the_notes(probe: ConsolePaths) -> None:
    assert registry.forced_tools(CHOICE, "#/home") == ["method_notes", "round_report"]


@pytest.mark.parametrize(
    "q",
    ["Vì sao run M hỏng ở mức 2?", "Vì sao C_70 hỏng nhiều ở bước đặt?", "Tại sao vòng đồ gá kết quả cao hơn?"],
)
def test_why_a_run_fails_stays_a_result(probe: ConsolePaths, q: str) -> None:
    assert registry.asks_method(q) is None
    assert "method_notes" not in registry.forced_tools(q, "#/home")


def _turn(monkeypatch: pytest.MonkeyPatch, question: str, replies: list[str]) -> tuple[list[Any], list[str]]:
    seen: list[str] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        seen.append(json.dumps(msgs, ensure_ascii=False))
        text = replies.pop(0) if len(replies) > 1 else replies[0]
        yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    body = {"messages": [{"role": "user", "content": question}], "context": {"route": "#/home", "round": JIG}}
    return list(llm.events(body)), seen


def test_the_leaked_plan_is_dropped_and_retried_in_a_whole_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, seen = _turn(monkeypatch, CHOICE, [LEAKED, GOOD])
    assert len(seen) == 2  # the plan, then the retry
    assert _shown(evs) == GOOD and evs[-1][0] == "done"
    rec = _records(probe)[-1]
    assert rec["tools_forced"][0] == "method_notes"
    assert [n["dropped"] for n in rec["nodes"] if n.get("dropped")] == ["internal"]
    assert "FACT | id=" in seen[0]


def test_a_plan_to_read_the_notes_makes_the_code_read_them(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    # a question the router sends to the round's report only: the plan names method_notes, so the
    # retry reads the notes before the model answers again
    evs, seen = _turn(monkeypatch, "Nhận xét vòng này", [LEAKED, GOOD])
    rec = _records(probe)[-1]
    assert rec["tools_forced"] == ["round_report"]  # at the start of the turn
    assert "method_notes" in [d["name"] for e, d in evs if e == "tool_result"]  # made by the code at the retry
    assert "METHOD_NOTES |" not in seen[0] and "METHOD_NOTES |" in seen[1]
    assert [n["dropped"] for n in rec["nodes"] if n.get("dropped")] == ["internal"]
    assert _shown(evs) == GOOD and evs[-1][0] == "done"
