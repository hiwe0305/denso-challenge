"""A term of the method asked beside a named run (live console, 1/12/2026): "Level 1, 2 trong
kết quả eval của checkpoint run M là gì?" got run M's per-level results and never said what the
levels are. The notes come first, then the run's results; the result questions keep their lookup."""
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

LIVE = "Level 1, 2 trong kết quả eval của checkpoint run M là gì?"

MIXED = [
    LIVE,
    "Mức 1, 2 trong eval của run M là gì?",
    "Mức 2 của run M khó hơn mức 1 ở chỗ nào?",
    "L1, L2 của run M là gì?",
    "What are levels 1 and 2 in run M's eval?",
]


@pytest.mark.parametrize("q", MIXED)
def test_a_level_term_beside_a_run_reads_the_notes_then_the_run(probe: ConsolePaths, q: str) -> None:
    assert registry.asks_method(q) == "topic"
    forced = registry.forced_tools(q, "#/home")
    assert forced[0] == "method_notes" and forced[1:] == ["round_report"]
    assert "method_notes" in registry.offered_names("#/home", q)


def test_the_levels_asked_on_their_own_are_a_definition(probe: ConsolePaths) -> None:
    q = "Level 1 và level 2 là gì?"
    assert registry.asks_method(q) == "define"
    assert registry.forced_tools(q, "#/home") == ["method_notes"]
    assert registry.METHOD_TOPIC_RX.search(q)  # every level number is a term, not only level 0


@pytest.mark.parametrize("text", ["mức 1", "mức 2", "level 1", "levels 1 and 2", "level 1, 2", "L1, L2", "L1 và L2"])
def test_every_level_is_a_method_topic(text: str) -> None:
    assert registry.METHOD_TOPIC_RX.search(text)


@pytest.mark.parametrize("text", ["light_scale mức 0,8", "bước L1", "L-PLACE-POSE"])
def test_a_number_or_a_lone_label_is_no_level(text: str) -> None:
    assert not registry.METHOD_TOPIC_RX.search(text)


# a result of the run, a count or two runs compared: the run's own lookup, never the notes first
RESULTS = [
    "mức 2 của run M ra sao",
    "run M mức 1 bao nhiêu lượt",
    "kết quả mức 1 của M",
    "run M khác run C_70 thế nào",
    "Run M ở mức 2 đạt bao nhiêu?",
    "Vì sao run M hỏng ở mức 2?",
]


@pytest.mark.parametrize("q", RESULTS)
def test_a_result_of_a_named_run_keeps_its_lookup(probe: ConsolePaths, q: str) -> None:
    assert registry.asks_method(q) is None
    assert "method_notes" not in registry.forced_tools(q, "#/home")


def test_the_notes_are_offered_beside_a_named_id_within_the_cap(probe: ConsolePaths) -> None:
    for q in ["loss của C_70", "QA của S70", "run M khác run C_70 thế nào", LIVE]:
        for route in ("#/home", "#/runs", "#/data", "#/eval"):
            names = registry.offered_names(route, q)
            assert "method_notes" in names and len(names) <= registry.MAX_OFFERED + 1


def _turn(monkeypatch: pytest.MonkeyPatch, mode: str) -> tuple[list[Any], list[str]]:
    seen: list[str] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        seen.append(json.dumps(msgs, ensure_ascii=False))
        text = "Mức 1: vị trí và góc khay trên bàn A (nguồn: design 28/10). Mức 2: thêm ánh sáng. Run M: 77/90 ở mức 1."
        yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    body = {"messages": [{"role": "user", "content": LIVE}], "context": {"route": "#/home", "round": JIG}, "mode": mode}
    return list(llm.events(body)), seen


def test_the_live_question_reads_the_levels_note_then_the_run_in_a_whole_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, seen = _turn(monkeypatch, "ask")
    start = next(d for e, d in evs if e == "trace_start")
    forced = start["tools_forced"]
    assert forced[0] == "method_notes" and forced[1] in ("round_report", "run_card")
    assert "method_notes" in start["tools_offered"]
    assert seen and "FACT | id=levels" in seen[0]
    assert evs[-1][0] == "done"
    assert _records(probe)[-1]["tools_forced"][0] == "method_notes"
    assert "first say in one or two lines what each term is from the FACT rows" in llm.SYSTEM


def test_the_live_question_offers_and_reads_the_notes_in_a_deep_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, seen = _turn(monkeypatch, "investigate")
    start = next(d for e, d in evs if e == "trace_start")
    assert "method_notes" in start["tools_offered"] and "method_notes" in start["tools_forced"]
    assert "round_report" in start["tools_forced"]  # a deep turn starts from the round's facts
    assert any("FACT | id=levels" in m for m in seen)  # the first call is step A (understand)
    assert evs[-1][0] == "done"
