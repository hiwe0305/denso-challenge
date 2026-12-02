"""Two levels named in one question (live console, 2/12/2026): "trình bày cho tôi về level 1,
level 2 của lần chạy eval checkpoint run M" showed "Đối tượng: run M, mức 1." The turn's object
kept the first level only, and a lookup the code makes could read level 1 alone. Now no single
level is pinned; the trace and the model's object line show both. One level named keeps it."""
# ruff: noqa: E501  (one question and its route per line)

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import focus, llm, registry, tools_objects, trace_view
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import runner
from test_empty_answer import _records
from test_llm import FakeTunnel
from test_method_notes import notes_idx  # noqa: F401
from test_method_probe import JIG, _probe  # noqa: F401

LIVE = "trình bày cho tôi về level 1, level 2 của lần chạy eval checkpoint run M"
ONE = "mức 2 của run M ra sao"


@pytest.mark.parametrize(("text", "want"), [
    (LIVE, [1, 2]),
    ("Mức 1, mức 2 của run M", [1, 2]),
    ("mức 1, 2 của run M", [1, 2]),
    ("level 1 và 2", [1, 2]),
    ("Explain levels 1 and 2 of run M's eval", [1, 2]),
    ("L1, L2 của run M", [1, 2]),
    ("mức 2 khó hơn mức 1", [2, 1]),
    (ONE, [2]),
    ("run M ở level 1", [1]),
    ("light_scale mức 0,8", []),
    ("bước L1", [1]),
])
def test_every_level_a_question_names(text: str, want: list[int]) -> None:
    assert focus.levels_in(text) == want


def test_two_levels_pin_no_level_and_show_both(probe: ConsolePaths) -> None:
    f = focus.resolve(LIVE, "#/home")
    assert f.run == "M" and f.level is None and f.levels == (1, 2)
    assert "levels=1,2" in f.row() and "| level=" not in f.row()
    assert focus.Focus.parse(f.row()) == f
    assert "level" not in f.objects() and "levels" not in f.objects()  # nothing a lookup filters by
    assert trace_view.focus_line(f) == "Đối tượng: run M, mức 1, 2."
    assert trace_view.focus_line(f, "en") == "Object: run M, levels 1, 2."


def test_two_levels_drop_the_level_of_the_page_or_the_turn_before(probe: ConsolePaths) -> None:
    f = focus.resolve(LIVE, f"#/follow?round={JIG}&level=2&seed=1000107")
    assert f.level is None and f.levels == (1, 2)


def test_one_level_keeps_it(probe: ConsolePaths) -> None:
    f = focus.resolve(ONE, "#/home")
    assert f.run == "M" and f.level == 2 and f.levels == ()
    assert "level=2" in f.row()
    assert trace_view.focus_line(f) == "Đối tượng: run M, mức 2."


@pytest.mark.parametrize(("q", "fo", "want"), [
    (LIVE, {"run": "M"}, None),
    (LIVE, {"run": "M", "level": 1}, None),  # a focus from before never narrows two levels to one
    ("mức 1, 2 của run M", {"run": "M"}, None),
    (ONE, {"run": "M", "level": 2}, 2),
    (ONE, {"run": "M"}, 2),
    ("lượt hỏng của run M", {"run": "M", "level": 2}, 2),  # no level named: the turn's object fills it
])
def test_a_lookup_the_code_makes_filters_one_level_only(q: str, fo: dict[str, Any], want: int | None) -> None:
    assert tools_objects._filters({}, {"question": q, "focus": fo})["level"] == want


def test_a_model_call_keeps_its_own_level() -> None:
    assert tools_objects._filters({"level": 1}, {"question": LIVE, "focus": {"run": "M"}})["level"] == 1


def _turn(monkeypatch: pytest.MonkeyPatch, q: str) -> tuple[list[Any], list[str], list[tuple[str, Any, Any]]]:
    seen: list[str] = []
    calls: list[tuple[str, Any, Any]] = []
    real = registry.call

    def spy(name: str, args: Any, context: Any = None) -> Any:
        calls.append((name, args, dict((context or {}).get("focus") or {})))
        return real(name, args, context)

    def fake_generate(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        seen.append(json.dumps(msgs, ensure_ascii=False))
        text = "Mức 1: vị trí và góc khay trên bàn A (nguồn: design 28/10). Mức 2: thêm ánh sáng."
        yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(registry, "call", spy)
    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    body = {"messages": [{"role": "user", "content": q}], "context": {"route": "#/home", "round": JIG}, "mode": "ask"}
    return list(llm.events(body)), seen, calls


def test_the_live_question_pins_no_level_in_a_whole_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, seen, calls = _turn(monkeypatch, LIVE)
    start = next(d for e, d in evs if e == "trace_start")
    row = _records(probe)[-1]["focus"]  # the stored trace: what the trace view reads
    assert "levels=1,2" in row and "| level=" not in row
    assert trace_view.focus_line(focus.Focus.parse(row)) == "Đối tượng: run M, mức 1, 2."
    assert [c[0] for c in calls] == start["tools_forced"] == ["method_notes", "round_report", "run_card"]
    for _name, args, fo in calls:  # code-made calls: no arguments, and no level in the object they read
        assert args == {} and fo.get("run") == "M" and "level" not in fo
    assert "levels=1,2" in seen[0] and "Run M, mức 1, 2" in seen[0]
    assert "| level=1" not in seen[0]
    assert evs[-1][0] == "done"


def test_one_level_keeps_it_in_a_whole_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _evs, seen, calls = _turn(monkeypatch, ONE)
    row = _records(probe)[-1]["focus"]
    assert "level=2" in row and "levels=" not in row
    assert trace_view.focus_line(focus.Focus.parse(row)) == "Đối tượng: run M, mức 2."
    assert calls and all(fo.get("level") == 2 for _n, _a, fo in calls)
    assert "Run M, mức 2" in seen[0]
