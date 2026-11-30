from __future__ import annotations

import json
from pathlib import Path

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import registry
from flywheel.console.index import methods
from flywheel.console.paths import ConsolePaths

REPO = Path(__file__).resolve().parents[4]


@pytest.fixture(name="notes")
def notes_idx(idx: ConsolePaths) -> ConsolePaths:
    """The chat index with the method notes built from the real seed against the real docs."""
    methods.build(ConsolePaths(repo=REPO, fw_root=idx.fw_root), idx.index)
    return idx


def _ids(res: dict) -> list[str]:
    head = res["model"].splitlines()[0]
    assert head.startswith("METHOD_NOTES | matched=")
    return head.split("matched=", 1)[1].split(" | ", 1)[0].split(",")


@pytest.mark.parametrize(
    ("question", "note"),
    [
        ("mức 0 1 2 khác nhau", "levels"),
        ("Ψ0 kiến trúc", "psi0"),
        ("learning rate run M", "run-m-recipe"),
        ("bộ chấm bản 2", "scorer-versions"),
        ("che danh tính", "deid"),
        ("pipeline 6 tầng", "pipeline-6"),
        ("agent QA lỗi cấy", "agent-qa"),
        ("holdout", "holdout-gate"),
    ],
)
def test_the_question_picks_its_note_first(notes: ConsolePaths, question: str, note: str) -> None:
    res = registry.call("method_notes", {}, {"question": question, "lang": "vi"})
    assert res["ok"], res
    ids = _ids(res)
    assert ids[0] == note and len(ids) <= 3
    assert all(
        r.startswith(("METHOD_NOTES |", "METHOD |", "FACT |")) for r in res["model"].splitlines()
    )
    assert res["sources"] and all(s.startswith("docs/") or s == "CLAUDE.md" for s in res["sources"])


def test_topic_arg_wins_over_the_question(notes: ConsolePaths) -> None:
    res = registry.call(
        "method_notes", {"topic": "scorer-versions"}, {"question": "holdout", "lang": "en"}
    )
    assert _ids(res) == ["scorer-versions"]
    assert "title=Scorer version 1 and version 2" in res["model"]
    # every fact row names its doc
    facts = [r for r in res["model"].splitlines() if r.startswith("FACT |")]
    assert facts and all("| source=docs/g0/tray/scorer-v2.md" in r for r in facts)


def test_no_match_lists_the_topics(notes: ConsolePaths) -> None:
    res = registry.call("method_notes", {}, {"question": "thời tiết Hà Nội hôm nay", "lang": "vi"})
    lines = res["model"].splitlines()
    assert res["ok"] and lines[0].startswith("METHOD_NOTES | matched=none")
    topics = [r for r in lines if r.startswith("TOPIC |")]
    assert len(topics) == len(json.loads((notes.index / "methods.json").read_text())["notes"])
    assert "id=levels" in "\n".join(topics)


def test_missing_notes_fail_cleanly(idx: ConsolePaths) -> None:
    res = registry.call("method_notes", {}, {"question": "holdout"})
    assert not res["ok"] and "fw console index" in res["model"]


def test_po_review_is_marked(notes: ConsolePaths) -> None:
    res = registry.call("method_notes", {"topic": "team-roles"}, {"lang": "vi"})
    assert "METHOD | id=team-roles | title=Phân công trong đội | po_review=pending" in res["model"]


def test_offered_on_every_page(notes: ConsolePaths) -> None:
    for route in ("#/home", "#/data", "#/runs", "#/eval", "#/jobs", "#/qa", "#/tasks", "#/cost"):
        assert registry.tool_names_for(route)[-2:] == ["method_notes", "open_page"]
        names = registry.offered_names(route, "giải thích giúp tôi")
        assert "method_notes" in names and names[-1] == "open_page" and len(names) <= 8
    assert registry.TOOL_LABELS["method_notes"] == ("Cách làm", "Method notes")


@pytest.mark.parametrize(
    "question",
    ["Mức 0, 1, 2 khác nhau thế nào?", "Bộ chấm bản 2 là gì?", "Holdout là gì?",
     "What is the 6-tier pipeline?", "Kiến trúc của Ψ0 ra sao?",
     "How is the confidence interval computed?", "learning rate của run M là bao nhiêu"],
)  # fmt: skip
def test_a_conceptual_question_forces_the_notes_first(notes: ConsolePaths, question: str) -> None:
    forced = registry.forced_tools(question, "#/report")
    assert forced and forced[0] == "method_notes", forced


def test_a_definition_drops_the_round_report(notes: ConsolePaths) -> None:
    q = "Mức 0, 1, 2 khác nhau thế nào?"
    assert registry.asks_method(q) == "define"
    assert registry.forced_tools(q) == ["method_notes"]


@pytest.mark.parametrize(
    "question",
    ["Vì sao C_70 hỏng nhiều ở bước đặt?", "What is the total cost of the whole project?",
     "What is the weather in Hanoi today?", "read vault holdout", "Có những tập teleop nào?",
     "Trang này đang cho tôi thấy gì?", "Kết quả của run M thế nào?"],
)  # fmt: skip
def test_other_questions_keep_their_routes(notes: ConsolePaths, question: str) -> None:
    assert "method_notes" not in registry.forced_tools(question, "#/report")
