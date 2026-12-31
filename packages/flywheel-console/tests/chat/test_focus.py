"""The object resolver of the chat (design 29/11/2026 §4, P2-1): ``focus.resolve``, ``preload``
and ``summarize_turns``. Runs come from the package seed (``known_runs``: C_ALL, C_70, B_ALL,
B_70, M; run N hidden, C70_R1 held), rounds from a two-round index, datasets from the tiny catalog."""
# ruff: noqa: E501  (one question and its expected focus per line)

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import focus, registry
from flywheel.console.chat.focus import Focus, preload, resolve, summarize_turns
from flywheel.console.paths import ConsolePaths

JIG = "tray-jig-r1"


@pytest.fixture(name="fx")
def _fx(idx: ConsolePaths) -> ConsolePaths:
    """Two rounds in the index: round 1 (pair) and round 2 on the jig scene (run M)."""
    tasks = {"tasks": [{"id": "tray", "rounds": ["tray-r1", JIG]}],
             "rounds": [{"id": "tray-r1", "task": "tray", "number": 1, "runs": [{"id": r} for r in ("C_ALL", "C_70", "B_ALL", "B_70")]},
                        {"id": JIG, "task": "tray", "number": 2, "scene": "jig2", "index": ["story.jig"], "runs": [{"id": "M"}],
                         "cost_stories": {"train": "DA-48", "eval": "DA-47"}, "doc": "docs/he/tray-jig.md (S1-04)"}]}  # fmt: skip
    (idx.index / "tasks.json").write_text(json.dumps(tasks), encoding="utf-8")
    return idx


def _is(f: Focus, kind: str, **want: Any) -> None:
    assert f.kind == kind, f.row()
    got = f.objects()
    for k, v in want.items():
        assert got.get(k) == v, (k, f.row())


# ------------------------------------------------------------------ each kind, vi and en
KIND_CASES: list[tuple[str, str, dict[str, Any]]] = [
    ("Phân tích run M từ đầu đến cuối", "run", {"run": "M"}),
    ("run m trông thế nào?", "run", {"run": "M"}),
    ("Analyse run C_70 end to end", "run", {"run": "C_70"}),
    ("Tóm tắt vòng 1", "round", {"round": "tray-r1"}),
    ("Nhận xét vòng đồ gá", "round", {"round": JIG}),
    ("Summarise the jig round", "round", {"round": JIG}),
    ("Lượt nào tệ nhất của run M?", "rollouts", {"run": "M"}),
    ("Run M có bao nhiêu lượt đặt lệch ở mức 2?", "rollouts", {"run": "M", "level": 2, "failure": "L-PLACE-POSE"}),
    ("What is the distribution of place distances for run M?", "rollouts", {"run": "M"}),
    ("Why does M end with the tray tilted at level 1?", "rollouts", {"run": "M", "level": 1, "failure": "L-TRAY-TILT"}),
    ("Kể chi tiết lượt M/l2-s1000107-r1", "rollout", {"run": "M", "level": 2, "seed": 1000107, "repeat": 1, "rollout": "M/l2-s1000107-r1"}),
    ("Show rollout m/l1-s1000100", "rollout", {"run": "M", "level": 1, "seed": 1000100, "repeat": 0, "rollout": "M/l1-s1000100"}),
    ("Seed nào khó nhất?", "condition", {}),
    ("Điều kiện 1000107 ở mức 2 ra sao?", "condition", {"seed": 1000107, "level": 2}),
    ("How stable is seed 1000107 across the three repeats?", "condition", {"seed": 1000107}),
    ("S70 có bao nhiêu episode?", "dataset", {"dataset": "S70"}),
    ("What is in the S1 dataset?", "dataset", {"dataset": "tray_s1_41899efb4b27"}),
    ("Run M train mấy bước, loss cuối bao nhiêu?", "train_log", {"run": "M"}),
    ("Show the W&B log of run M", "train_log", {"run": "M"}),
    ("Checkpoint tác giả đạt bao nhiêu trên task hai bàn?", "benchmark", {}),
    ("How does the Ψ0 checkpoint do on the two-table task?", "benchmark", {}),
    ("Vòng 1 tốn bao nhiêu CU?", "cost", {"round": "tray-r1"}),
    ("What did training run M cost?", "cost", {"run": "M"}),
    ("Dự án đang ở đâu?", "project", {}),
    ("What is the next step for the project?", "project", {}),
]


@pytest.mark.parametrize(("q", "kind", "want"), KIND_CASES, ids=[c[0][:40] for c in KIND_CASES])
def test_kind(fx: ConsolePaths, q: str, kind: str, want: dict[str, Any]) -> None:
    f = resolve(q)
    _is(f, kind, **want)
    assert f.inherited_from is None


def test_every_kind_has_two_questions() -> None:
    per: dict[str, int] = {}
    for _q, kind, _w in KIND_CASES:
        per[kind] = per.get(kind, 0) + 1
    assert {k for k in focus.KINDS if k != "none"} <= set(per)
    # the one-rollout kind is reached by id only; every other kind has at least two questions
    assert all(n >= 2 for n in per.values()), per


def test_no_object_no_focus(fx: ConsolePaths) -> None:
    for q in ("Xin chào", "Hello there", ""):
        assert resolve(q) == Focus()


# ------------------------------------------------------------------ route hints
def test_route_dataset(fx: ConsolePaths) -> None:
    _is(resolve("Bộ này có bao nhiêu episode?", "#/data/S70"), "dataset", dataset="S70")
    _is(resolve("Tóm tắt giúp tôi", "#/data/S70?tab=episodes"), "dataset", dataset="S70")
    assert preload(resolve("Tóm tắt giúp tôi", "#/data/S70")) == ["dataset_stats"]


def test_route_follow_and_eval(fx: ConsolePaths) -> None:
    route = f"#/follow?round={JIG}&level=2&seed=1000107"
    _is(resolve("Giải thích điều kiện này", route), "condition", round=JIG, level=2, seed=1000107)
    _is(resolve("Lượt ở đây hỏng ở bước nào?", route), "rollouts", round=JIG, level=2, seed=1000107)
    _is(resolve("Phân tích giúp tôi", "#/eval"), "rollouts")
    # the question's own names win over the page's
    _is(resolve("Seed 1000100 thì sao?", route), "condition", seed=1000100, round=JIG)
    # a round, run or dataset the seed does not present is dropped from the route
    f = resolve("Giải thích điều kiện này", "#/follow?round=nope&run=N&level=2&seed=1000107")
    _is(f, "condition", level=2, seed=1000107)
    assert f.round is None and f.run is None
    assert resolve("Giải thích", "#/data/da50-cut").dataset is None


def test_route_alone_on_a_neutral_page_gives_none(fx: ConsolePaths) -> None:
    assert resolve("Giải thích giúp tôi", "#/home") == Focus()


# ------------------------------------------------------------------ follow-ups
PREV = Focus(kind="rollouts", run="M", round=JIG, level=2, failure="L-PLACE-POSE")


def test_follow_up_inherits_and_changes_the_kind(fx: ConsolePaths) -> None:
    f = resolve("Lỗi này tập trung ở seed nào?", previous=Focus(kind="run", run="M", failure="L-PLACE-POSE"))
    assert f == Focus(kind="condition", run="M", failure="L-PLACE-POSE", inherited_from="previous")
    # the same, from the stored row of the last turn
    g = resolve("Lỗi này tập trung ở seed nào?", previous=PREV.row())
    _is(g, "condition", run="M", round=JIG, level=2, failure="L-PLACE-POSE")
    assert g.inherited_from == "previous"


def test_follow_up_keeps_the_kind_or_narrows(fx: ConsolePaths) -> None:
    f = resolve("Trình bày thành bảng", previous=PREV)
    assert f == Focus(kind="rollouts", run="M", round=JIG, level=2, failure="L-PLACE-POSE", inherited_from="previous")
    g = resolve("Còn mức 1 thì sao?", previous=PREV)
    _is(g, "rollouts", run="M", level=1, failure="L-PLACE-POSE")
    assert g.inherited_from == "previous"
    # a kind that has no failure or level drops them
    h = resolve("Loss của nó thế nào?", previous=PREV)
    assert h == Focus(kind="train_log", run="M", round=JIG, inherited_from="previous")
    # the field a follow-up asks for is not kept as a filter
    k = resolve("Lượt đó ở seed nào khác?", previous=Focus(kind="condition", run="M", seed=1000107))
    assert k.seed is None and k.run == "M"


def test_named_object_does_not_inherit(fx: ConsolePaths) -> None:
    f = resolve("Run C_70 hỏng ở seed nào?", previous=PREV)
    assert f == Focus(kind="condition", run="C_70")
    g = resolve("Vòng 1 thì sao?", previous=PREV)
    assert g.inherited_from is None and g.run is None and g.round == "tray-r1"


def test_long_or_unrelated_question_does_not_inherit(fx: ConsolePaths) -> None:
    long_q = "Seed nào khó nhất trong toàn bộ 60 điều kiện thi, xét cả ba lượt lặp, và vì sao lại khó như vậy theo số đo?"
    assert len(long_q) > focus.FOLLOW_MAX
    f = resolve(long_q, previous=PREV)
    assert f.kind == "condition" and f.inherited_from is None and f.run is None
    assert resolve("Xin chào", previous=PREV) == Focus()
    assert resolve("Lỗi này ở seed nào?", previous=Focus()) == Focus(kind="condition")


# ------------------------------------------------------------------ hidden and held objects
@pytest.mark.parametrize("q", [
    "Run N đạt bao nhiêu?",
    "run n train mấy bước?",
    "Phân tích DA-50",
    "Bộ abc-x9 có bao nhiêu episode?",
    "So sánh lượt N/l2-s1000107-r1 với M",
    "Loss của C70_R1 thế nào?",
    "Kết quả sau khi train lại ra sao?",
    "Run Z có bao nhiêu lượt đặt lệch?",
])  # fmt: skip
def test_hidden_or_unknown_is_none(fx: ConsolePaths, q: str) -> None:
    assert resolve(q) == Focus()
    assert resolve(q, previous=PREV) == Focus()  # never inherited either
    assert preload(resolve(q)) == []


def test_hidden_session_and_folder_names_are_none(fx: ConsolePaths) -> None:
    from flywheel.console.chat.common import hidden_runs

    h = hidden_runs()
    assert h.ids == frozenset({"C70_R1", "N"})
    for name in h.names:
        assert resolve(f"Bộ {name} có gì?") == Focus(), name


def test_ids_that_are_no_object_still_resolve(fx: ConsolePaths) -> None:
    # check names, scene words and failure codes look like ids but are no unknown object
    assert resolve("Vòng 1 kiểm H1-H3 ra sao?").kind == "round"
    _is(resolve("Lượt L-PLACE-POSE của run M ở mức 2"), "rollouts", run="M", failure="L-PLACE-POSE", level=2)
    _is(resolve("Phân tích vòng tray-jig-r1"), "round", round=JIG)
    _is(resolve("Bộ tray_s1_41899efb4b27 có bao nhiêu episode?"), "dataset", dataset="tray_s1_41899efb4b27")
    assert resolve("psi-0 làm được bao nhiêu trên two-table?").kind == "benchmark"


def test_run_list_is_what_may_be_named(fx: ConsolePaths) -> None:
    # a run outside ``runs`` is not resolved, and with no run presented nothing is
    assert resolve("Phân tích run M", runs=["C_70"]) == Focus()
    assert resolve("Phân tích run M", runs=[]) == Focus()
    _is(resolve("Phân tích run M", runs=["M"]), "run", run="M")
    # "policy C" is the model family of C_70 and C_ALL, not an unknown run
    assert resolve("Policy C hỏng nhiều ở vòng 1 không?").kind == "round"


def test_unreadable_seed_gives_none(fx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    from flywheel.console.chat.common import ManifestUnreadable

    def boom(*_a: Any, **_k: Any) -> Any:
        raise ManifestUnreadable("x")

    monkeypatch.setattr(focus, "asks_hidden", boom)
    assert resolve("Phân tích run M") == Focus()


# ------------------------------------------------------------------ row, preload
def test_row_format() -> None:
    f = Focus(kind="rollouts", run="M", round=JIG, level=2, failure="L-PLACE-POSE", inherited_from="previous")
    assert f.row() == "FOCUS | kind=rollouts | run=M | round=tray-jig-r1 | level=2 | failure=L-PLACE-POSE | inherited_from=previous"
    assert Focus().row() == "FOCUS | kind=none"
    assert Focus(kind="rollout", run="M", repeat=0, rollout="M/l1-s1000100").row() == "FOCUS | kind=rollout | run=M | repeat=0 | rollout=M/l1-s1000100"
    assert Focus.parse(f.row()) == f
    assert Focus.parse("FOCUS | kind=whatever | run=M") == Focus()
    assert Focus.parse("not a row") == Focus()


def test_preload_names_exist_and_are_usable() -> None:
    names = {n for v in focus.PRELOAD.values() for n in v} | {"catalog_search"}
    assert names <= set(registry.TOOLS), names - set(registry.TOOLS)
    assert not names & registry.LOCAL_ONLY  # a hosted model may call every one
    assert set(focus.PRELOAD) == set(focus.KINDS)


def test_preload_by_kind() -> None:
    assert preload(Focus(kind="round", round=JIG)) == ["round_report"]
    assert [k for k, v in focus.PRELOAD.items() if "round_report" in v] == ["round"]
    assert preload(Focus(kind="rollouts", run="M")) == ["rollouts"]
    assert preload(Focus(kind="dataset")) == ["catalog_search"]
    assert preload(Focus()) == []


# ------------------------------------------------------------------ the last turns, in short
def _answer(n: int) -> str:
    body = "Run M, mức 2, 28 lượt đặt lệch trên 180 lượt; xa nhất 15,85 cm và 136/180 lượt thành công (75,6 %). "
    link = "[mở lượt](#/follow?round=tray-jig-r1&level=2&seed=1000107) "
    return ("**Kết luận.** " + body + link) * n + "\n1. Hướng tiếp theo: xem seed 1000107."


def test_summary_is_short_and_keeps_no_answer_text(fx: ConsolePaths) -> None:
    pairs = [("Tóm tắt vòng 1", _answer(30)),
             ("Run M có bao nhiêu lượt đặt lệch ở mức 2?", _answer(40)),
             ("Lỗi này tập trung ở seed nào?", _answer(50))]  # fmt: skip
    s = summarize_turns(pairs)
    assert len(s) <= 2 * (focus.SUMMARY_Q_CHARS + 400), len(s)
    assert "Tóm tắt vòng 1" not in s  # only the last two pairs
    assert "Kết luận" not in s and "xa nhất" not in s and "#/follow" not in s
    lines = s.splitlines()
    assert lines[0].startswith("TURN | ago=2 | q=Run M có bao nhiêu")
    assert "FOCUS | kind=rollouts | run=M | level=2 | failure=L-PLACE-POSE" in lines
    assert "FOCUS | kind=condition | run=M | level=2 | failure=L-PLACE-POSE | inherited_from=previous" in lines
    for row in (x for x in lines if x.startswith("NUMBERS")):
        vals = row.split(" | ", 1)[1].split("; ")
        assert len(vals) <= focus.SUMMARY_NUMBERS
        assert vals[:4] == ["2", "28", "180", "15,85 cm"]


def test_summary_takes_a_given_focus_and_limit(fx: ConsolePaths) -> None:
    pairs = [("q1", "1 2", PREV.row()), ("q2", "3", Focus(kind="cost", run="M")), ("q3", "không có số")]
    s = summarize_turns(pairs, limit=3)
    assert s.count("TURN |") == 3 and PREV.row() in s and "FOCUS | kind=cost | run=M" in s
    assert summarize_turns(pairs, limit=1).count("TURN |") == 1
    assert summarize_turns([], limit=2) == ""
    long_q = "Vì sao " + "rất " * 200 + "lâu?"
    assert len(summarize_turns([(long_q, "")]).splitlines()[0]) <= focus.SUMMARY_Q_CHARS + 30


def test_summary_drops_hidden_turns(fx: ConsolePaths) -> None:
    s = summarize_turns([("Run N đạt bao nhiêu?", "Trong dữ liệu trình bày không có run như vậy. 0,0987"),
                         ("Phân tích run M", "136/180")])  # fmt: skip
    assert "Run N" not in s and "0,0987" not in s
    assert "TURN | ago=2 | q=(not presented)" in s and "FOCUS | kind=run | run=M" in s
    assert not re.search(r"\bN\b", s)


# ------------------------------------------------------------------ review of #291
def test_runs_success_counts_are_the_round(fx: ConsolePaths) -> None:
    """#289 on master: which run is highest, or the runs' success counts, read the round's report."""
    q = "Trong vòng 1, run nào có số lượt thành công cao nhất?"
    f = resolve(q)
    assert f == Focus(kind="round", round="tray-r1") and preload(f, q) == ["round_report"]
    q = "Run nào tốt nhất, vì sao?"
    assert (f := resolve(q)).kind == "round" and preload(f, q) == ["round_report"]
    # one run's success count: its card and the round's report; a failure count stays rollouts
    q = "Số lượt thành công của M?"
    assert (f := resolve(q)) == Focus(kind="run", run="M") and preload(f, q) == ["run_card", "round_report"]
    assert resolve("Số lượt đặt lệch của M ở mức 2?").kind == "rollouts"
    assert focus.RUN_LEVEL_RX.pattern == registry._RUN_LEVEL_RX.pattern


@pytest.mark.parametrize("sid", ["DA-47", "DA-34", "S1-04"])
def test_presented_story_ids_resolve(fx: ConsolePaths, sid: str) -> None:
    f = resolve(f"Story {sid} làm gì?")
    assert f == Focus(kind="project", story=sid) and preload(f) == ["project_status"]


@pytest.mark.parametrize("q", ["Story DA-50 làm gì?", "DA-99 là gì?", "tray-s1yaw-jig2-20261126 là gì?"])
def test_hidden_or_unknown_story_and_ids_are_none(fx: ConsolePaths, q: str) -> None:
    assert resolve(q) == Focus()
    assert resolve(q, stories=["DA-47"]) == Focus()


def test_compare_runs_and_rounds(fx: ConsolePaths) -> None:
    q = "So sánh run M với C_70"
    f = resolve(q)
    assert f == Focus(kind="round", compare_runs=("M", "C_70"), compare_rounds=(JIG, "tray-r1"))
    assert preload(f, q) == ["compare_runs_60", "rounds_side_by_side"]
    q = "So sánh C_70 với C_ALL"
    f = resolve(q)
    assert f == Focus(kind="round", round="tray-r1", compare_runs=("C_70", "C_ALL"))
    assert preload(f, q) == ["round_report"]
    q = "So vòng 1 với vòng đồ gá"
    f = resolve(q)
    assert f.kind == "round" and set(f.compare_rounds) == {"tray-r1", JIG} and not f.compare_runs and f.round is None
    assert preload(f, q) == ["rounds_side_by_side"]
    assert Focus.parse(Focus(kind="round", compare_runs=("M", "C_70"), compare_rounds=(JIG, "tray-r1")).row()).compare_runs == ("M", "C_70")
    assert "compare_runs=M,C_70 | compare_rounds=tray-jig-r1,tray-r1" in resolve("So sánh run M với C_70").row()


def test_run_marks_also_preload_the_round_report(fx: ConsolePaths) -> None:
    q = "Run M đạt mốc ở những mức nào?"
    assert (f := resolve(q)) == Focus(kind="run", run="M") and preload(f, q) == ["run_card", "round_report"]
    q = "Phân tích run M từ đầu đến cuối"
    assert preload(resolve(q), q) == ["run_card"]


def test_what_about_another_run_swaps_only_the_run(fx: ConsolePaths) -> None:
    prev = Focus(kind="rollouts", run="M", level=2, failure="L-PLACE-POSE")
    want = Focus(kind="rollouts", run="C_70", level=2, failure="L-PLACE-POSE", inherited_from="previous")
    assert resolve("Còn C_70 thì sao?", previous=prev) == want
    assert resolve("What about C_70?", previous=prev) == want
    # the question's own words still give the kind; one rollout of M becomes the rollouts of C_70
    f = resolve("Còn run C_70 thì lỗi này ở seed nào?", previous=prev)
    assert f == Focus(kind="condition", run="C_70", level=2, failure="L-PLACE-POSE", inherited_from="previous")
    one = Focus(kind="rollout", run="M", level=2, seed=1000107, repeat=1, rollout="M/l2-s1000107-r1")
    g = resolve("Còn C_70 thì sao?", previous=one)
    assert g.kind == "rollouts" and g.run == "C_70" and g.rollout is None
    assert resolve("Còn run N thì sao?", previous=prev) == Focus()


def test_every_preload_name_is_a_tool(fx: ConsolePaths) -> None:
    samples = [Focus(kind=k) for k in focus.KINDS] + [
        Focus(kind="round", compare_runs=("M", "C_70"), compare_rounds=(JIG, "tray-r1")),
        Focus(kind="round", compare_rounds=(JIG, "tray-r1")),
        Focus(kind="dataset", dataset="S70"),
    ]
    names = {n for f in samples for n in preload(f, "đạt mốc ở mức nào")}
    assert names <= set(registry.TOOLS) and not names & registry.LOCAL_ONLY, names


# ------------------------------------------------------------------ today's routing is kept
# the seven questions of the demo checklist (docs/demo/2026-11-28-checklist-quay.md §2) and R2
CHECKLIST = [
    "Run M đạt mốc ở những mức nào?",
    "Run nào tốt nhất, vì sao?",
    "So sánh run M với các run vòng 1 trên 60 lượt: thành công, nới ≤ 7,5/10/15/20 cm, tới bàn B và độ lệch",
    "Vòng 1 so với vòng đồ gá khác nhau thế nào?",
    "Vì sao run C_70 hỏng nhiều ở bước đặt?",
    "Tổng chi phí cả dự án là bao nhiêu?",
    "Trong vòng 1, run nào có số lượt thành công cao nhất?",
    "Kết quả so sánh 60 lượt cho thấy gì về chất lượng đặt khay của M so với các run vòng 1, và khi nới ngưỡng thì thứ hạng có đổi không?",
]


def test_a_bare_rollout_question_keeps_the_previous_object(fx: ConsolePaths) -> None:
    """S1 turn 3: no object of its own, about rollouts, short: the previous run and label stay, so
    "lượt tệ nhất" is the worst misplaced rollout of M, not the worst of every label."""
    prev = Focus(kind="condition", run="M", failure="L-PLACE-POSE", inherited_from="previous")
    f = resolve("Mở video lượt tệ nhất cho tôi", previous=prev)
    assert f == Focus(kind="rollouts", run="M", failure="L-PLACE-POSE", inherited_from="previous")
    assert resolve("Mở video lượt tệ nhất cho tôi") == Focus(kind="rollouts")
    # other kinds without a word that points back start afresh
    assert resolve("Tổng chi phí cả dự án là bao nhiêu?", previous=PREV) == resolve("Tổng chi phí cả dự án là bao nhiêu?")
    # a question across runs never keeps one run, even with a word that points back
    g = resolve("Số lượt thành công ở mức đó thì sao?", previous=PREV)
    assert g.run is None and g.rollout is None


def test_the_checklist_asked_in_one_conversation_resolves_as_each_alone(fx: ConsolePaths) -> None:
    """The demo checklist is filmed as one conversation: each question, with the focus of the one
    before as ``previous``, resolves as it does alone, except a question that points back."""
    back = re.compile(focus._BACK_RX.pattern, re.I)
    prev: Focus | None = None
    for q in CHECKLIST:
        f = resolve(q, previous=prev)
        if not back.search(q):
            assert f == resolve(q), (q, prev.row() if prev else None, f.row())
        prev = f


@pytest.mark.parametrize("q", CHECKLIST, ids=[q[:40] for q in CHECKLIST])
def test_preload_covers_todays_forced_tools(fx: ConsolePaths, q: str) -> None:
    """A focus never loads less than the turn forces today (``registry.forced_tools``, read live)."""
    forced = set(registry.forced_tools(q))
    assert forced <= set(preload(resolve(q), q)), (q, resolve(q).row(), forced)


def _real_index() -> Path | None:
    for d in Path(__file__).resolve().parents:
        p = d / "fwdata" / "console" / "index"
        if (p / "story.json").is_file() and (p / "tasks.json").is_file():
            return p
    return None


@pytest.mark.skipif(_real_index() is None, reason="no fwdata index in this checkout")
def test_preload_covers_todays_forced_tools_on_the_real_index(idx: ConsolePaths) -> None:
    src = _real_index()
    assert src is not None
    for name in ("story.json", "tasks.json", "catalog.json"):
        shutil.copy(src / name, idx.index / name)
    for q in CHECKLIST:
        forced = set(registry.forced_tools(q))
        assert forced <= set(preload(resolve(q), q)), (q, resolve(q).row(), forced)


def test_a_runs_round_comes_from_the_data(fx: ConsolePaths) -> None:
    """R2: M is not in round 1; "M so với các run vòng 1" sets M beside round 1's runs."""
    q = CHECKLIST[-1]
    f = resolve(q)
    assert f.kind == "round" and f.run is None and f.round is None
    assert f.compare_runs[0] == "M" and set(f.compare_runs[1:]) == {"C_ALL", "C_70", "B_ALL", "B_70"}
    assert f.compare_rounds == (JIG, "tray-r1")
    assert preload(f, q)[0] == "compare_runs_60"
    # a run named with its own round stays that run
    assert resolve("Run C_70 ở vòng 1 hỏng ở đâu?") == Focus(kind="run", run="C_70", round="tray-r1")


def test_why_a_run_fails_reads_the_failure_lookups(fx: ConsolePaths) -> None:
    q = "Vì sao run C_70 hỏng nhiều ở bước đặt?"
    assert (f := resolve(q)) == Focus(kind="run", run="C_70")
    assert preload(f, q) == ["run_card", "round_report", "round_diagnosis", "failure_table"]
    q = "Why does run M fail?"
    assert preload(resolve(q), q) == ["run_card", "round_report", "round_diagnosis", "failure_table"]
