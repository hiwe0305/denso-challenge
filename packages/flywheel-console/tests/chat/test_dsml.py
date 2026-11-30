"""DeepSeek's DSML tool-call markup written as text (30/11/2026, ``deepseek-v4.1-flash`` behind
the gateway): its calls run like parsed ``tool_calls`` and nothing of it is ever shown."""
# ruff: noqa: E501  (the samples and the expected calls stay on one line each)

from __future__ import annotations

from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import dsml, llm
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import runner
from test_llm import FakeTunnel

# the two live samples of 30/11/2026, as the gateway returned them (U+FF5C, then a space)
LIVE_1 = """<｜DSML｜ calls>
<｜DSML｜ invoke name="rollouts">
<｜DSML｜ parameter name="run" string="true">M</｜DSML｜ parameter>
<｜DSML｜ parameter name="failure" string="true">Đặt lệch</｜DSML｜ parameter>
</｜DSML｜ invoke>
<｜DSML｜ invoke name="conditions">
<｜DSML｜ parameter name="run" string="true">M</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>"""
LIVE_2 = """<｜DSML｜ calls>
<｜DSML｜ invoke name="qa_summary">
<｜DSML｜ parameter name="dataset_id" string="true">M</｜DSML｜ parameter>
</｜DSML｜ invoke>
<｜DSML｜ invoke name="lineage">
<｜DSML｜ parameter name="dataset_id" string="true">M</｜DSML｜ parameter>
</｜DSML｜ invoke>
<｜DSML｜ invoke name="run_card">
<｜DSML｜ parameter name="run" string="true">M</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>"""
CALLS_1 = [{"name": "rollouts", "arguments": {"run": "M", "failure": "Đặt lệch"}},
           {"name": "conditions", "arguments": {"run": "M"}}]  # fmt: skip
CALLS_2 = [{"name": "qa_summary", "arguments": {"dataset_id": "M"}}, {"name": "lineage", "arguments": {"dataset_id": "M"}},
           {"name": "run_card", "arguments": {"run": "M"}}]  # fmt: skip
MALFORMED = [
    LIVE_1[: LIVE_1.index("</｜DSML｜ calls>")] + "<｜DSML｜ invoke",  # cut by the token cap
    LIVE_1.replace("</｜DSML｜ invoke>\n<｜DSML｜ invoke", "\n<｜DSML｜ invoke", 1),  # an invoke never closed
    LIVE_1.replace('invoke name="rollouts"', "invoke", 1),  # an invoke without its name
    LIVE_1.replace("<｜DSML｜ parameter name=\"run\"", "chạy run <｜DSML｜ parameter name=\"run\"", 1),  # text in an invoke
    "<｜DSML｜ calls>\n</｜DSML｜ calls>",  # no call in it
]


def _chunked(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def _streamed(chunks: list[str]) -> str:
    f = dsml.Filter()
    return "".join(f.feed(c) for c in chunks) + f.flush()


@pytest.mark.parametrize(("text", "calls"), [(LIVE_1, CALLS_1), (LIVE_2, CALLS_2)])
def test_the_live_samples_are_calls_and_are_never_streamed(text: str, calls: list[dict[str, Any]]) -> None:
    assert dsml.split(text) == ("", calls, "", True)
    for chunks in [[text], list(text)] + [_chunked(text, n) for n in (2, 3, 5, 7, 16, 40)]:
        assert _streamed(chunks) == "", chunks[:2]


def test_text_before_the_markup_streams_and_text_after_it_is_kept() -> None:
    said = "Để xem lượt hỏng của M.\n" + LIVE_1 + "\nXong."
    assert dsml.split(said) == ("Để xem lượt hỏng của M.\n", CALLS_1, "Xong.", True)
    for n in (1, 2, 3, 4, 9, 64):
        assert _streamed(_chunked(said, n)) == "Để xem lượt hỏng của M.\n", n
    # a "<" that never grows into a tag is sent at the end; one cut at a chunk end is held till then
    f = dsml.Filter()
    assert f.feed("a < b <") == "a < b " and f.feed("i>x") == "<i>x" and f.feed(" <｜DS") == " " and f.feed("ML｜ calls>") == ""
    f = dsml.Filter()
    assert f.feed("1 <") == "1 " and f.flush() == "<"


def test_the_markup_is_read_with_ascii_bars_no_spaces_and_other_wrappers() -> None:
    text = ('<|DSML|function_calls><|DSML|invoke name="rollouts"><|DSML|parameter name="run" string="true"> M </|DSML|parameter>'
            '<|DSML|parameter name="limit" string="false">5</|DSML|parameter><|DSML|parameter name="levels" string="false">[1, 2]</|DSML|parameter>'
            '<|DSML|parameter name="kind" string="false">not json</|DSML|parameter></|DSML|invoke></|DSML|function_calls>')  # fmt: skip
    args = {"run": "M", "limit": 5, "levels": [1, 2], "kind": "not json"}
    assert dsml.split(text) == ("", [{"name": "rollouts", "arguments": args}], "", True)
    assert _streamed(list(text)) == "" and _streamed(["ok ", text]) == "ok "
    bare = LIVE_2.replace("</｜DSML｜ calls>", "").replace("<｜DSML｜ calls>", "")  # invokes without a wrapper
    assert dsml.split(bare)[1:] == (CALLS_2, "", True)


@pytest.mark.parametrize("bad", MALFORMED)
def test_markup_that_cannot_be_read_gives_no_call_and_is_dropped(bad: str) -> None:
    assert dsml.split("Trước. " + bad + "\nSau.") == ("Trước. ", [], "", False)
    assert _streamed(_chunked("Trước. " + bad, 3)) == "Trước. "


def test_content_without_markup_is_left_as_it_is() -> None:
    text = "Run M: 136/180 lượt thành công; a < b, x | y."
    assert dsml.split(text) == (text, [], "", True)
    assert _streamed(_chunked(text, 2)) == text


# ------------------------------------------------------------------ the turn loop
def _jobs_turn(monkeypatch: pytest.MonkeyPatch, first: list[tuple[str, Any]]) -> tuple[list[Any], list[Any]]:
    """A turn on the jobs page whose first generation yields ``first``; the next ones answer."""
    seen: list[Any] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float) -> Any:
        seen.append([m.get("role") for m in msgs])
        if len(seen) == 1:
            yield from first
        else:
            yield "tok", "no jobs"
            yield "end", ("no jobs", [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    evs = list(llm.events({"messages": [{"role": "user", "content": "list the jobs"}], "context": {"route": "#/jobs"}}))
    return evs, seen


def _dsml_job_list(name2: str) -> str:
    return (f'<｜DSML｜ calls>\n<｜DSML｜ invoke name="job_list">\n</｜DSML｜ invoke>\n<｜DSML｜ invoke name="{name2}">\n'
            '<｜DSML｜ parameter name="run" string="true">M</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>')  # fmt: skip


@pytest.mark.parametrize("size", [1, 4, 1000])
def test_a_turn_runs_the_dsml_calls_and_never_shows_the_markup(
    idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    said = "Xem danh sách job.\n" + _dsml_job_list("no_such_tool")
    first = [("tok", c) for c in _chunked(said, size)] + [("end", (said, [], 1, 1))]
    evs, seen = _jobs_turn(monkeypatch, first)
    tokens = "".join(d["text"] for e, d in evs if e == "token")
    assert "DSML" not in tokens and "｜" not in tokens and "invoke" not in tokens
    # both calls go through the tool loop; the unknown name is refused like any model call
    starts = [d["name"] for e, d in evs if e == "tool_start"]
    assert starts == ["job_list", "no_such_tool"]
    ends = [d for e, d in evs if e == "tool_result"]
    assert len(ends) == 2 and ends[1]["ok"] is False
    assert len(seen) == 2 and seen[1][-1] == "tool"
    assert tokens.endswith("no jobs") and evs[-1][0] == "done"
    tr = llm.get_trace(evs[-1][1]["turn_id"])
    assert tr is not None and tr["dsml_calls"] == 2 and "dsml_dropped" not in tr
    gen = next(n for n in tr["nodes"] if n.get("type") == "generation")
    assert [c["name"] for c in gen["tool_calls"]] == ["job_list", "no_such_tool"] and "DSML" not in gen["content"]


def test_a_turn_drops_markup_it_cannot_read(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = MALFORMED[0]
    first = [("tok", c) for c in _chunked(bad, 5)] + [("end", (bad, [], 1, 1))]
    evs, seen = _jobs_turn(monkeypatch, first)
    tokens = "".join(d["text"] for e, d in evs if e == "token")
    assert "DSML" not in tokens and "｜" not in tokens
    assert tokens.endswith("no jobs") and evs[-1][0] == "done"
    tr = llm.get_trace(evs[-1][1]["turn_id"])
    assert tr is not None and tr["dsml_dropped"] == 1 and "dsml_calls" not in tr
    assert tr["nodes"][0].get("dropped") == "dsml" and tr["nodes"][0]["tool_calls"] == []


def test_structured_tool_calls_are_unchanged(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    first = [("tok", "a < b"), ("end", ("a < b", [{"name": "job_list", "arguments": {}}], 1, 1))]
    evs, seen = _jobs_turn(monkeypatch, first)
    assert [d["name"] for e, d in evs if e == "tool_start"] == ["job_list"]
    assert "".join(d["text"] for e, d in evs if e == "token").startswith("a < b")
    tr = llm.get_trace(evs[-1][1]["turn_id"])
    assert tr is not None and "dsml_calls" not in tr and "dsml_dropped" not in tr
