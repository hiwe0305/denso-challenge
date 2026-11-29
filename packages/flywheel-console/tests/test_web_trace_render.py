# ruff: noqa: E501  (expected view lines stay on one line each)
"""Render "Quá trình suy luận" (``renderTraceBox`` of chat.js) in headless Chrome from a turn with
the readable views chat/trace_view.py sends, and from a turn stored before them (counts only).

Hiếu, 29/11/2026: each step shows its content, not only its name; the box stays collapsed and the
header keeps "N bước · M số đã đối chiếu". Skipped when no Chrome is installed."""

from __future__ import annotations

from typing import Any

import pytest
from test_web_ladder_render import CHROME, _render

PAGE = """<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/style.css"><body><pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "vi"); } catch (e) {}</script>
<script type="module">
import { renderTraceBox } from "/chat.js";
const out = document.getElementById("out");
try {
  const turns = await (await fetch("/__fixture.json")).json();
  out.textContent = JSON.stringify(turns.map((tr) => {
    const node = renderTraceBox(tr, false);
    const seen = {
      summary: node.querySelector(":scope > summary").textContent,
      open: node.open,
      titles: [...node.querySelectorAll(".trace-step-title")].map((x) => x.textContent),
      gists: [...node.querySelectorAll(".agent-step .step-args-preview")].map((x) => x.textContent),
      lines: [...node.querySelectorAll(".trace-step .trace-line")].map((x) => x.textContent),
      pairs: [...node.querySelectorAll(".trace-pair")].map((x) => x.textContent),
      drafts: [...node.querySelectorAll(".trace-draft")].map((x) => [x.open, x.textContent]),
      draftMd: [...node.querySelectorAll(".trace-draft-text.md-body")].map((x) => ({
        strong: [...x.querySelectorAll("strong")].map((y) => y.textContent),
        cells: [...x.querySelectorAll("table td, table th")].map((y) => y.textContent),
        charts: x.querySelectorAll(".md-chart, canvas, svg").length,
      })),
      plain: [...node.querySelectorAll(":scope > .trace-lines > .trace-line")].map((x) => x.textContent),
    };
    // laid out with style.css, box and draft opened: the draft's table keeps its height
    document.body.append(node);
    node.open = true;
    node.querySelectorAll(".trace-draft").forEach((x) => { x.open = true; });
    seen.draftTableHeights = [...node.querySelectorAll(".trace-draft-text .md-table-wrap")].map((x) => x.getBoundingClientRect().height);
    node.remove();
    return seen;
  }));
} catch (e) { out.textContent = "ERROR " + e; }
</script>"""

VIEWED: dict[str, Any] = {
    "kind": "chat", "question": "R2", "traceRound": "tray-jig-r1", "groundedCount": 31, "unverified": [],
    "steps": [{"callId": "c0", "name": "compare_runs_60", "label": "So sánh 60 lượt", "rows": 23, "ms": 12, "ok": True,
               "args": {"round": "tray-jig-r1"}, "gist": "bảng 60 lượt: 5 run × 6 chỉ số, độ lệch, thứ tự trong vòng ở 5 ngưỡng"}],
    "reasoning": [
        {"kind": "understand", "view": {"lines": ["Câu hỏi: M đặt khay thế nào so với vòng 1?", "Định tra: So sánh 60 lượt."]}},
        {"kind": "draft", "numbers": 12, "view": {"lines": ["Bản nháp có 12 số, chưa gửi."], "text": "**Kết luận:** M có 47/60.\n\n| Run | Tới bàn B |\n|---|---|\n| M | 47/60 |\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\nLưu ý: số liệu sơ bộ, một seed, một lần train, trên mô phỏng.\n\n```chart\n{\"type\": \"bar\", \"title\": \"Tới bàn B\"}\n```"}},
        {"kind": "critique", "issues": [{}], "view": {"lines": ["1 điểm cần sửa.", "“M đứng đầu” → Xếp hạng giữa hai vòng. → Sửa: Bỏ câu. (kiểm bằng mã)"]}},
        {"kind": "revise", "changed": True, "view": {"lines": ["Mã kiểm lại bản đã sửa và cắt 1 dòng:"],
                                                    "pairs": [{"before": "- M đứng đầu; C_70 có 10/60.", "after": "- C_70 có 10/60.", "why": "Xếp hạng giữa hai vòng."}]}},
    ],
}  # fmt: skip
OLD = {"kind": "chat", "question": "q", "traceRound": "tray-r1", "groundedCount": 4, "unverified": ["95 %"],
       "steps": [{"callId": "c0", "name": "round_report", "label": "Báo cáo vòng", "rows": 9, "ms": 3, "ok": True, "args": {"run": "C_70"}}],
       "reasoning": [{"kind": "checks", "issues": 2}]}  # fmt: skip


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
def test_each_step_shows_its_content_collapsed() -> None:
    viewed, old = _render("vi", page=PAGE, fixture=[VIEWED, OLD])
    assert viewed["summary"] == "💭 Quá trình suy luận · 5 bước · 31 số đã đối chiếu" and viewed["open"] is False
    assert viewed["titles"] == ["Hiểu câu hỏi", "Tra cứu", "Bản nháp", "Tự phản biện", "Đã sửa"]
    assert viewed["gists"] == ["bảng 60 lượt: 5 run × 6 chỉ số, độ lệch, thứ tự trong vòng ở 5 ngưỡng"]
    assert "Câu hỏi: M đặt khay thế nào so với vòng 1?" in viewed["lines"]
    # the draft is drawn by the answer's own markdown renderer: bold, a table, no raw ** or | and no chart
    (draft_open, draft_text), = viewed["drafts"]
    assert draft_open is False and draft_text.startswith("Xem bản nháp") and "Kết luận: M có 47/60." in draft_text
    assert "**" not in draft_text and "|" not in draft_text and "```" not in draft_text and "chart" not in draft_text
    assert viewed["draftMd"] == [{"strong": ["Kết luận:"], "cells": ["Run", "Tới bàn B", "M", "47/60"], "charts": 0}]
    # 4197 (29/11): in the 260 px box (md-body is a flex column) the table's wrap shrank to 0 px
    assert len(viewed["draftTableHeights"]) == 1 and viewed["draftTableHeights"][0] > 20, viewed["draftTableHeights"]
    assert viewed["pairs"] == ["- M đứng đầu; C_70 có 10/60.→ - C_70 có 10/60.Lý do: Xếp hạng giữa hai vòng."]
    assert not [x for x in viewed["lines"] + viewed["gists"] if "=" in x or "{" in x]
    # a turn stored before the views: its counts, as before; the lookup shows no key=value when locked
    assert old["summary"] == "💭 Quá trình suy luận · 2 bước · 4 số đã đối chiếu"
    assert old["plain"][-2:] == ["Kiểm bằng mã: 2 điểm", "Đối chiếu số: 4 khớp, 1 chưa khớp"]


PARTS = """<!doctype html><meta charset="utf-8"><body><pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "%(lang)s"); } catch (e) {}</script>
<script type="module">
import { traceHeadNodes, traceTailNodes, traceStepCount, hasTrace } from "/chat.js";
const out = document.getElementById("out");
try {
  const turns = await (await fetch("/__fixture.json")).json();
  const text = (nodes) => nodes.map((x) => x.textContent);
  out.textContent = JSON.stringify(turns.map((tr) => ({
    head: text(traceHeadNodes(tr)), tail: text(traceTailNodes(tr, false)), count: traceStepCount(tr), has: hasTrace(tr),
    draftCells: traceTailNodes(tr, false).flatMap((x) => [...x.querySelectorAll(".trace-draft-text.md-body td")].map((y) => y.textContent)),
  })));
} catch (e) { out.textContent = "ERROR " + e; }
</script>"""


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(("lang", "say"), [
    ("vi", {"round": "Vòng: ", "understand": "Hiểu câu hỏi", "revise": "Đã sửa", "checks": "Kiểm bằng mã", "check": "Đối chiếu số: {} khớp, {} chưa khớp"}),
    ("en", {"round": "Round: ", "understand": "Reading the question", "revise": "Revised", "checks": "Code checks", "check": "Number check: {} matched, {} not matched"}),
])  # fmt: skip
def test_the_chat_page_gets_the_same_parts_as_the_side_box(lang: str, say: dict[str, str]) -> None:
    """Hiếu 29/11: the chat page (pages_chat.js renderReasoning) draws the head, tail and step
    count these helpers give, the same the side box draws; a quick turn with no lookup has a trace."""
    quick = {"kind": "chat", "question": "q", "steps": [], "groundedCount": 22, "unverified": [],
             "reasoning": [{"kind": "checks", "issues": 0, "view": {"lines": ["22 khớp."]}}]}  # fmt: skip
    viewed, old, q = _render(lang, page=PARTS % {"lang": lang}, fixture=[VIEWED, OLD, quick])
    assert viewed["count"] == 5 and viewed["has"] is True
    assert viewed["head"][0] == say["round"] + "tray-jig-r1" and viewed["head"][1].startswith(say["understand"])
    assert len(viewed["tail"]) == 4 and viewed["tail"][2].startswith(say["revise"]) and "→ - C_70 có 10/60." in viewed["tail"][2]
    assert viewed["tail"][-1] == say["check"].format(31, 0)
    assert viewed["draftCells"] == ["M", "47/60"]  # the page draws the draft as markdown too
    assert old == {"head": [say["round"] + "tray-r1"], "tail": [old["tail"][0], say["check"].format(4, 1)], "count": 2, "has": True, "draftCells": []}
    # a quick turn whose checks step has its view: that view, and no second count line
    assert q["head"] == [] and q["count"] == 1 and q["has"] is True and q["draftCells"] == []
    assert len(q["tail"]) == 1 and q["tail"][0] == say["checks"] + "22 khớp."
