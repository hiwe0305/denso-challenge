"""A term of the method asked about with a describe or explain verb, or named bare, beside a named
run (live console, 2/12/2026): "trình bày cho tôi về level 1, level 2 của lần chạy eval checkpoint
run M" got run M's per-level results and never said what the levels are. The notes come first,
then the run's results; a describe or explain word aimed at a result keeps the run's lookup."""
# ruff: noqa: E501  (one question and its route per line)

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm, registry
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import runner
from test_empty_answer import _records
from test_llm import FakeTunnel
from test_method_notes import notes_idx  # noqa: F401
from test_method_probe import JIG, _probe  # noqa: F401

LIVE = "trình bày cho tôi về level 1, level 2 của lần chạy eval checkpoint run M"

# a describe or explain verb, or the topic named bare, beside run M: the notes, then the run
DESCRIBED = [
    LIVE,
    "giải thích level 1, level 2 của run M",
    "cho tôi biết về mức 1 và mức 2 của eval run M",
    "Mức 1, mức 2 của run M",
    "level 1, level 2 run M",
    "Explain levels 1 and 2 of run M's eval",
    "Mô tả mức 2 của run M",
    "Mức 1 của run M là như thế nào?",
    "Tell me about level 2 in run M",
    "What about levels 1 and 2 of run M?",
]


@pytest.mark.parametrize("q", DESCRIBED)
def test_a_described_level_beside_a_run_reads_the_notes_then_the_run(probe: ConsolePaths, q: str) -> None:
    assert registry.runs_named(q) == {"M"}  # the index knows run M: the named-run branch decides
    assert registry.asks_method(q) == "topic"
    forced = registry.forced_tools(q, "#/home")
    assert forced == ["method_notes", "round_report"]
    assert "method_notes" in registry.offered_names("#/home", q)


@pytest.mark.parametrize("text", ["trình bày cho tôi về", "trình bày về", "giải thích", "cho tôi biết về", "cho biết về",
                                  "nói cho tôi về", "nói về", "mô tả", "kể về", "tìm hiểu về", "là như thế nào",
                                  "describe", "explain", "tell me about", "walk me through", "what about"])
def test_every_describe_verb_is_known(text: str) -> None:
    assert registry.DESCRIBE_RX.search(text)


# a result of the run, a count or two runs compared, also when a describe or explain word asks
# for it: the run's own lookup, never the notes first
RESULTS = [
    "mức 2 của run M ra sao",
    "run M mức 1 bao nhiêu lượt",
    "kết quả mức 1 của M",
    "run M khác run C_70 thế nào",
    "trình bày kết quả của run M",
    "giải thích vì sao run M hỏng ở mức 2",
    "tell me about run M's results",
    "trình bày kết quả mức 1, mức 2 của run M",
    "Explain why run M fails at level 2",
    "mô tả tỉ lệ thành công mức 1 của run M",
    "Mức 2 của run M thì sao?",
]


@pytest.mark.parametrize("q", RESULTS)
def test_a_result_of_a_named_run_keeps_its_lookup(probe: ConsolePaths, q: str) -> None:
    assert registry.asks_method(q) is None
    assert "method_notes" not in registry.forced_tools(q, "#/home")


def test_the_live_question_reads_the_levels_note_then_the_run_in_a_whole_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        seen.append(json.dumps(msgs, ensure_ascii=False))
        text = "Mức 1: vị trí và góc khay trên bàn A (nguồn: design 28/10). Mức 2: thêm ánh sáng. Run M: 77/90 ở mức 1."
        yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    body = {"messages": [{"role": "user", "content": LIVE}], "context": {"route": "#/home", "round": JIG}, "mode": "ask"}
    evs = list(llm.events(body))
    start = next(d for e, d in evs if e == "trace_start")
    assert start["tools_forced"][0] == "method_notes"
    assert "round_report" in start["tools_forced"]
    assert "method_notes" in start["tools_offered"]
    assert seen and "FACT | id=levels" in seen[0]
    assert evs[-1][0] == "done"
    assert _records(probe)[-1]["tools_forced"][0] == "method_notes"
