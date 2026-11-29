"""The answer text itself (P2, Website 29/11/2026): ids are never grouped ("seed 1.000.103"), in
the evidence table and in the answer."""
# ruff: noqa: E501  (answers and expected text stay on one line each)

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import llm, wording
from flywheel.console.paths import ConsolePaths
from test_analysis import _body, _hosted
from test_tools_objects import _objects, ask

WEB = Path(__file__).resolve().parents[2] / "src" / "flywheel" / "console" / "web"


def _streamed(text: str, size: int, **kw: Any) -> str:
    s = wording.Stream(**kw)
    return "".join(s.feed(text[i : i + size]) for i in range(0, len(text), size)) + s.flush()


# ------------------------------------------------------------------ ids
ROWS = ["ROLLOUT | run=M | level=2 | seed=1000103 | repeat=1 | success=no", "VIDEO | ep=M/l2-s1000117-r2 | video_left=/evalmedia/M/57/left",
        "TRAIN | run=M | episodes=1037 | steps=100000"]  # fmt: skip


def test_ids_come_from_the_id_keys_of_the_rows_only() -> None:
    assert wording.ids_in(ROWS) == frozenset({"1000103", "1000117"})


@pytest.mark.parametrize(("said", "shown"), [
    ("Lượt xa nhất: seed **1.000.103**, mức 2.", "Lượt xa nhất: seed **1000103**, mức 2."),
    ("| 2 | 1.000.117 | 1 |", "| 2 | 1000117 | 1 |"),
    ("The farthest rollout is seed 1,000,103 at level 2.", "The farthest rollout is seed 1000103 at level 2."),
    # a count, and an id the rows do not hold, stay as written
    ("M train trên 1.037 episode, 100.000 bước.", "M train trên 1.037 episode, 100.000 bước."),
    ("seed 1.000.999", "seed 1.000.999"),
    # a decimal number is never an id
    ("độ lệch 1.000,103 cm", "độ lệch 1.000,103 cm"),
])  # fmt: skip
def test_an_id_is_written_with_digits_only(said: str, shown: str) -> None:
    ids = wording.ids_in(ROWS)
    assert wording.fix(said, ids) == shown
    for size in range(1, 9):
        assert _streamed(said, size, ids=ids) == shown, size


def test_a_turn_writes_the_seed_as_the_rows_give_it(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _objects(idx)
    _hosted(monkeypatch)
    q = "Trong các lượt hỏng của M, lượt nào đặt lệch xa nhất? Seed nào?"
    rows = ask("rollouts", q)["model"]
    seed = re.search(r"^ROLLOUT \|.*?\| seed=(\d{7}) \|", rows, re.M).group(1)  # type: ignore[union-attr]
    grouped = f"{seed[0]}.{seed[1:4]}.{seed[4:]}"
    answer = f"Lượt đặt lệch xa nhất của M: **15,85 cm**, mức 2, seed {grouped}, lặp 0."

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        for i in range(0, len(answer), 3):
            yield "tok", answer[i : i + 3]
        yield "end", (answer, [], 1, 1)

    monkeypatch.setattr(llm, "generate", gen)
    evs = list(llm.events(_body(q)))
    streamed = "".join(d["text"] for e, d in evs if e == "token")
    tools = [d for e, d in evs if e == "tool_result"]
    assert tools and tools[0]["name"] == "rollouts"
    assert f"seed {seed}," in streamed and grouped not in streamed


def test_the_evidence_table_writes_id_columns_as_digits() -> None:
    chat = (WEB / "chat.js").read_text(encoding="utf-8")
    m = re.search(r"const ID_COLUMNS = new Set\(\[([^\]]*)\]\)", chat)
    assert m, "chat.js ID_COLUMNS"
    assert tuple(re.findall(r'"([^"]+)"', m.group(1))) == wording.ID_KEYS
    assert 'typeof r[c.key] === "number" && !ID_COLUMNS.has(c.key)' in chat
