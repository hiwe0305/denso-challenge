"""The questions of the 30-question probe (30/11/2026) that missed the method notes, through the
router and through a whole chat turn, with the result questions that must keep their own lookups.
The index has two rounds (round 1 and the jig round, whose scene words name it) and the tiny
catalog, where "S1" is an alias of a dataset."""
# ruff: noqa: E501  (one question and its route per line)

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

JIG = "tray-jig-r1"


@pytest.fixture(name="probe")
def _probe(notes: ConsolePaths) -> ConsolePaths:
    tasks = {"tasks": [{"id": "tray", "rounds": ["tray-r1", JIG]}],
             "rounds": [{"id": "tray-r1", "task": "tray", "number": 1, "runs": [{"id": r} for r in ("C_ALL", "C_70", "B_ALL", "B_70")]},
                        {"id": JIG, "task": "tray", "number": 2, "scene": "jig2", "index": ["story.jig"], "runs": [{"id": "M"}]}]}  # fmt: skip
    (notes.index / "tasks.json").write_text(json.dumps(tasks), encoding="utf-8")
    return notes


ROUTES = [
    # (question, the lookups the code makes first)
    ("Cảnh đồ gá jig2 là gì, khác cảnh không đồ gá ra sao?", ["method_notes"]),
    ("Robot Unitree G1 có bao nhiêu bậc tự do, điều khiển ra sao?", ["method_notes"]),
    ("G1 có bao nhiêu khớp?", ["method_notes"]),
    ("QA dữ liệu kiểm những gì, ngưỡng ra sao?", ["method_notes"]),
    ("Synthetic S1 và S2 khác nhau thế nào?", ["method_notes"]),
    ("Bước 4 kiểm lỗi hệ thống làm gì?", ["method_notes", "round_diagnosis"]),
    ("Chi phí GPU trên Colab được tính theo CU như thế nào?", ["method_notes"]),
    ("Optimizer của run M là gì?", ["method_notes", "round_report"]),
]


@pytest.mark.parametrize(("q", "want"), ROUTES, ids=[r[0][:40] for r in ROUTES])
def test_a_probe_question_reads_the_notes_first(probe: ConsolePaths, q: str, want: list[str]) -> None:
    assert registry.forced_tools(q, "#/home") == want


# a result, a count or one dataset: its own lookup, never the notes first
NEGATIVES = [
    "mức 2 kết quả ra sao",
    "S1 có bao nhiêu episode",
    "run M đạt bao nhiêu",
    "QA của src_805804635f9af7f7",
    "What is in the S1 dataset?",
    "Vòng đồ gá kết quả thế nào?",
    "Vòng 1 khác vòng đồ gá thế nào?",
    "Kết quả kiểm hệ thống của vòng này?",
    "Bước tiếp theo nên làm gì?",
    "Bao nhiêu lượt vượt ngưỡng 5 cm?",
    "Run M tốn bao nhiêu CU?",
]


@pytest.mark.parametrize("q", NEGATIVES)
def test_a_result_question_keeps_its_own_lookup(probe: ConsolePaths, q: str) -> None:
    assert registry.asks_method(q) is None
    assert "method_notes" not in registry.forced_tools(q, "#/home")


def _turn(monkeypatch: pytest.MonkeyPatch, question: str, replies: list[str], context: dict[str, Any]) -> tuple[list[Any], list[str]]:
    """One whole chat turn with a fake model that writes ``replies`` in order; the messages it saw."""
    seen: list[str] = []

    def fake_generate(msgs: Any, schemas: Any, deadline: float) -> Any:
        seen.append(json.dumps(msgs, ensure_ascii=False))
        text = replies.pop(0) if len(replies) > 1 else replies[0]
        yield "tok", text
        yield "end", (text, [], 1, 1)

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    return list(llm.events({"messages": [{"role": "user", "content": question}], "context": context})), seen


def test_the_jig_scene_question_forces_the_notes_in_a_whole_turn(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    # the server path of the probe: the home page, the jig round in the top bar; "đồ gá" names that round
    evs, seen = _turn(monkeypatch, "Cảnh đồ gá jig2 là gì, khác cảnh không đồ gá ra sao?",
                      ["Cảnh jig2 có thanh dẫn và khe hở."], {"route": "#/home", "round": JIG})  # fmt: skip
    start = next(d for e, d in evs if e == "trace_start")
    assert start["tools_forced"][0] == "method_notes" and start["round"] == JIG
    assert "METHOD_NOTES | matched=jig-scene" in seen[0] and "FACT | id=jig-scene" in seen[0]
    assert evs[-1][0] == "done"
    assert _records(probe)[-1]["tools_forced"][0] == "method_notes"


def test_s1_and_s2_as_kinds_are_no_dataset_object(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    evs, seen = _turn(monkeypatch, "Synthetic S1 và S2 khác nhau thế nào?", ["S1 do planner sinh; S2 nhân demo cha."], {"route": "#/home"})
    rec = _records(probe)[-1]
    assert rec["tools_forced"] == ["method_notes"]  # no dataset_stats of the dataset aliased "S1"
    assert "FACT | id=synthetic-s1-s2" in seen[0]
    assert "OBJECT OF THIS QUESTION" not in seen[0]
    assert evs[-1][0] == "done"


def test_general_knowledge_is_retried_with_the_notes_then_dropped(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    # a question the router does not send to the notes: the model answers from memory
    bad = "Theo hiểu biết chung, robot này có 23–43 DoF. Action có 36 chiều."
    evs, seen = _turn(monkeypatch, "Robot của dự án mạnh cỡ nào?", [bad, bad], {"route": "#/home"})
    assert len(seen) == 2
    assert "METHOD_NOTES |" in seen[1]  # the retry made the notes lookup
    assert _shown(evs) == "Action có 36 chiều." and evs[-1][0] == "done"
    rec = _records(probe)[-1]
    assert rec["general_retry"] is True and rec["general_dropped"] is True
    assert [n["dropped"] for n in rec["nodes"] if n.get("dropped")] == ["general"]
    assert "held_rewrite" not in rec


def test_general_knowledge_only_gives_the_fixed_line(probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = "Theo kiến thức chung, G1 có 23 bậc tự do."
    evs, _seen = _turn(monkeypatch, "Robot của dự án mạnh cỡ nào?", [bad, bad], {"route": "#/home"})
    assert _shown(evs) == llm.EMPTY_ANSWER[0]


def test_drop_general_keeps_the_other_sentences() -> None:
    text = "**G1**\n- Theo hiểu biết chung, G1 có 23 DoF.\n- Action 36 chiều. From general knowledge, it walks."
    assert llm.drop_general(text) == "**G1**\n- Action 36 chiều."
    assert not llm.looks_general("Dữ liệu của console không có số bậc tự do.")
    # the prompt rule names the robot and forbids the phrase
    assert "never answer about them from general knowledge" in llm.SYSTEM and "G1: joints" in llm.SYSTEM


def test_run_m_definition_filters_out_other_scenes(
    probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    events, seen = _turn(
        monkeypatch, "Level 1, 2 trong eval của run M là gì?",
        ["Đích cố định tương đối với bàn B."], {"route": "#/home", "round": "tray-r1"},
    )
    assert "đích cố định tương đối với bàn B" in seen[0]
    assert "Mức 1 của task khay: thay đổi nhẹ vị trí và góc khay trên bàn A" in seen[0]
    assert "thay đổi nhẹ vị trí vùng đích trên bàn B" not in seen[0]
    assert "Level 1 cộng ánh sáng mạnh" not in seen[0]
    assert _shown(events) == "Đích cố định tương đối với bàn B."


def test_proposing_a_fix_prefetches_evidence_and_asks_for_a_verification(
    probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    events, seen = _turn(
        monkeypatch, "Phân tích lỗi đặt lệch của run M và đề xuất giải pháp cải tiến.",
        ["Đối chiếu trạng thái khay trước và sau khi tay nhả."], {"route": "#/home"},
    )
    tool_calls = [d["name"] for e, d in events if e == "tool_start"]
    assert tool_calls[:4] == ["round_report", "round_diagnosis", "failure_table", "rollouts"]
    assert "what is missing or could refute it" in seen[0]
    assert "keep the scene, scorer and evaluation conditions fixed" in seen[0]
    assert events[-1][0] == "done"


def test_gateway_failure_returns_definition_evidence(
    probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    class GatewayError(Exception):
        status_code = 502

    def unavailable(*args: Any) -> Any:
        raise GatewayError("Gateway unavailable")

    monkeypatch.setattr(llm, "generate", unavailable)
    monkeypatch.setattr(runner, "TUNNEL", FakeTunnel(up=True))
    events = list(llm.events({
        "messages": [{"role": "user", "content": "Mức 1, 2 trong eval của run M là gì?"}],
        "context": {"route": "#/home", "round": JIG},
    }))
    assert events[-1][0] == "done"
    assert "đích cố định tương đối với bàn B" in _shown(events)
    assert _records(probe)[-1]["fallback"]["status"] == 502



def test_recipe_and_training_progress_are_both_read(
    probe: ConsolePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    events, seen = _turn(
        monkeypatch, "Run M được train bao nhiêu bước, batch, learning rate và GPU nào?",
        ["Batch 16, learning rate 1e-4 cosine và GPU L4."], {"route": "#/home", "round": JIG},
    )
    tools = [d["name"] for e, d in events if e == "tool_start"]
    assert tools[0] == "method_notes" and "train_progress" in tools
    assert "batch 16" in seen[0] and "lr 1e-4 cosine" in seen[0]
