"""A conceptual question in a whole chat turn: the code reads the method notes first."""

from __future__ import annotations

import json
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import runner
from test_llm import FakeTunnel
from test_method_notes import notes_idx  # noqa: F401


def test_a_conceptual_turn_reads_the_notes_before_the_model_writes(
    notes: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float) -> Any:
        seen.append((schemas, json.dumps(msgs, ensure_ascii=False)))
        text = "Mức 0 chỉ đổi hạt giống vật lý; mức 1 thêm vị trí khay; mức 2 thêm ánh sáng."
        yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    body = {"messages": [{"role": "user", "content": "Mức 0, 1, 2 khác nhau thế nào?"}],
            "context": {"route": "#/report"}}  # fmt: skip
    evs = list(llm.events(body))
    assert evs[-1][0] == "done"
    assert seen and seen[0][0] is None  # answer only: the code made the lookup
    assert "METHOD_NOTES | matched=levels" in seen[0][1] and "FACT | id=levels" in seen[0][1]
    assert '"name": "method_notes"' in seen[0][1]
    assert '"name": "round_report"' not in seen[0][1]  # a definition reads no round result
    assert "docs/superpowers/specs/2026-10-28-tray-transfer-he-design.md" in evs[-1][1]["sources"]
    assert "METHOD NOTES." in llm.SYSTEM
