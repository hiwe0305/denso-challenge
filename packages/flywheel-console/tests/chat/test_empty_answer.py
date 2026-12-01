"""The near-empty answer guard of a chat turn (``llm.looks_empty``, ``EMPTY_ANSWER``)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import runner
from test_llm import FakeTunnel

Q = {"messages": [{"role": "user", "content": "list the jobs"}], "context": {"route": "#/jobs"}}


def _records(idx: ConsolePaths) -> list[dict[str, Any]]:
    files = sorted(idx.chat.glob("2*.jsonl"))
    return [json.loads(ln) for f in files for ln in f.read_text(encoding="utf-8").splitlines()]


def _shown(evs: list[tuple[str, Any]]) -> str:
    """The answer on screen at the end, as the web client builds it (token, retract)."""
    screen = ""
    for e, d in evs:
        if e == "retract":
            screen = ""
        elif e == "token":
            screen += d.get("text", "")
    return screen


def test_looks_empty() -> None:
    assert all(llm.looks_empty(t) for t in ("", "  ", ".", "**", "- -", "…", "a", "7"))
    assert not any(llm.looks_empty(t) for t in ("ok", "Có", "M: 1/3", "42%"))


@pytest.mark.parametrize("empty", ["", " . ", "**", "x"])
def test_a_near_empty_answer_is_dropped_and_asked_again(
    idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, empty: str
) -> None:
    # the fixture has one job: "2 job" would be an unverified count, rewritten by the fix pass
    replies = [empty, "Có một job: j-aaa111."]

    def fake_generate(msgs: Any, schemas: Any, deadline: float) -> Any:
        text = replies.pop(0)
        if text:
            yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    evs = list(llm.events(Q))
    assert not replies  # asked once more, with the code's lookup
    assert _shown(evs) == "Có một job: j-aaa111." and evs[-1][0] == "done"
    rec = _records(idx)[-1]
    assert rec["empty_retry"] is True and "empty_answer" not in rec
    assert [n["dropped"] for n in rec["nodes"] if n.get("dropped")] == ["empty"]


def test_still_empty_after_the_retry_sends_the_fixed_line(
    idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float) -> Any:
        seen.append(1)
        yield "tok", "."
        yield "end", (".", [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    evs = list(llm.events(Q))
    assert len(seen) == 2  # one retry, no more
    assert _shown(evs) == llm.EMPTY_ANSWER[1]
    assert evs[-1][0] == "done" and not evs[-1][1].get("no_narration")
    rec = _records(idx)[-1]
    assert rec["empty_retry"] is True and rec["empty_answer"] == "fixed"
    assert rec["answer"] == llm.EMPTY_ANSWER[1]
    assert "error" not in rec and "held_rewrite" not in rec


def test_an_answer_is_not_touched(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_generate(msgs: Any, schemas: Any, deadline: float) -> Any:
        yield "tok", "Không có job nào."
        yield "end", ("Không có job nào.", [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    assert _shown(list(llm.events(Q))) == "Không có job nào."
    rec = _records(idx)[-1]
    assert "empty_retry" not in rec and "empty_answer" not in rec
