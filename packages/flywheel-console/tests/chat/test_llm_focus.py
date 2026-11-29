"""The object resolver and the analysis skills wired into the chat turn (design 29/11/2026 §4,
§5, P2-3): what the code loads first, what the model is told, what the record keeps and what the
"Hiểu câu hỏi" step shows."""
# ruff: noqa: E501  (questions and expected rows stay on one line each)

from __future__ import annotations

from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import critique, focus, llm, registry, skills, tools_round, trace_view
from flywheel.console.chat.focus import Focus
from flywheel.console.paths import ConsolePaths
from test_analysis import _hosted
from test_tools_objects import _objects

S1 = ("Phân tích lỗi đặt lệch của M", "Lỗi này tập trung ở những seed hay điều kiện nào?")


def _turn(monkeypatch: pytest.MonkeyPatch, messages: list[dict[str, Any]], mode: str = "ask", route: str = "#/diagnose",
          answer: str = "Run M: trả lời.") -> tuple[list[tuple[str, Any]], list[Any], dict[str, Any]]:  # fmt: skip
    """One turn with a model that only answers: (events, the messages of each model call, the record)."""
    _hosted(monkeypatch)
    seen: list[Any] = []

    def gen(msgs: Any, schemas: Any, deadline: float, *a: Any) -> Any:
        seen.append([dict(m) for m in msgs])
        yield "tok", answer
        yield "end", (answer, [], 1, 1)

    monkeypatch.setattr(llm, "generate", gen)
    body = {"messages": messages, "mode": mode, "context": {"route": route, "task": "tray", "round": "jig-r1"}}
    evs = list(llm.events(body))
    rec = llm.get_trace(evs[-1][1]["turn_id"]) or {}
    return evs, seen, rec


def _ask(q: str) -> list[dict[str, Any]]:
    return [{"role": "user", "content": q}]


def _system(seen: list[Any]) -> str:
    """The system prompt of the answer's own call (a deep turn's reading and review calls have theirs)."""
    return next((str(m[0]["content"]) for m in seen if str(m[0]["content"]).startswith(llm.SYSTEM[:60])), "")


def _tool_text(evs: list[tuple[str, Any]], rec: dict[str, Any], name: str) -> str:
    return "\n".join(n["model_text"] for n in rec.get("nodes", []) if n.get("type") == "tool" and n.get("name") == name)


# ------------------------------------------------------------------ the lookups loaded first
@pytest.mark.parametrize("mode", ["ask", "investigate"])
def test_the_preload_is_todays_lookups_then_the_focus_then_the_skills(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    _objects(idx)
    q = S1[0]
    forced = registry.forced_tools(tools_round.normalize_question(q), "#/diagnose")
    today = ["round_report", *forced] if mode == "investigate" else forced
    fo = focus.resolve(q, "#/diagnose")
    assert (fo.kind, fo.run, fo.failure) == ("rollouts", "M", "L-PLACE-POSE")
    evs, _, rec = _turn(monkeypatch, _ask(q), mode=mode)
    start = next(d for e, d in evs if e == "trace_start")
    pre = start["tools_forced"]
    assert pre[: len(list(dict.fromkeys(today)))] == list(dict.fromkeys(today))  # never less than today, in today's order
    assert len(pre) == len(set(pre)) and set(focus.preload(fo, q)) <= set(pre)  # each once, the object's own lookups too
    if mode == "investigate":  # the failure_analysis skill's table: offered on a deep turn
        assert "failure_table" in pre and rec["skills"] == ["failure_analysis"]
    assert [d["name"] for e, d in evs if e == "tool_start"][: len(pre)] == pre  # the code ran them all, none cut at three
    assert rec["focus"] == fo.row() == evs[-1][1]["focus"]


def test_code_lookups_are_not_cut_at_three_per_round(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _objects(idx)
    evs, _, _ = _turn(monkeypatch, _ask("Vì sao run M hỏng nhiều ở bước đặt?"), mode="investigate")
    pre = next(d for e, d in evs if e == "trace_start")["tools_forced"]
    assert len(pre) > llm.MAX_CALLS_PER_ROUND and len(pre) <= llm.PRELOAD_MAX
    assert [d["name"] for e, d in evs if e == "tool_start"][: len(pre)] == pre


def test_skill_tools_are_only_offered_ones_and_never_local_only(monkeypatch: pytest.MonkeyPatch) -> None:
    sk = [s for s in skills.load_all() if s.id in ("failure_analysis", "data_card")]
    assert llm.skill_tools(sk, ["failure_table"]) == ["failure_table"]  # catalog_search not offered: not loaded
    fake = skills.Skill(id="x", focus=("run",), triggers=(), tools_required=("log_tail", "failure_table"), tools_optional=(),
                        checks=(), shape="quick", body="b")  # fmt: skip
    from flywheel.console.chat.common import HOSTED

    tok = HOSTED.set(True)
    try:
        assert llm.skill_tools([fake], ["log_tail", "failure_table"]) == ["failure_table"]
    finally:
        HOSTED.reset(tok)


# ------------------------------------------------------------------ a follow-up keeps its object
@pytest.mark.parametrize("kept", [True, False])
def test_a_follow_up_keeps_its_object_across_two_turns(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, kept: bool) -> None:
    """Turn 2 parses turn 1's FOCUS row back (kept by the client on the answer) or, when the client
    sent none, resolves turn 1's question again: the same object either way."""
    _objects(idx)
    evs1, _, rec1 = _turn(monkeypatch, _ask(S1[0]), mode="investigate")
    assert rec1["focus"] == "FOCUS | kind=rollouts | run=M | failure=L-PLACE-POSE"
    answer1 = {"role": "assistant", "content": rec1["answer"], **({"focus": rec1["focus"]} if kept else {})}
    evs2, seen2, rec2 = _turn(monkeypatch, [*_ask(S1[0]), answer1, *_ask(S1[1])], mode="investigate")
    f2 = Focus.parse(rec2["focus"])
    assert (f2.kind, f2.run, f2.failure, f2.inherited_from) == ("condition", "M", "L-PLACE-POSE", "previous")
    # the lookup reads the object the follow-up kept: M's conditions with a misplaced trial
    cond = _tool_text(evs2, rec2, "conditions")
    assert cond.startswith("CONDITIONS | round=jig-r1 | run=M | failure=Đặt lệch")
    # the model is told the object and the turn before, in short
    sys = _system(seen2)
    assert rec2["focus"] in sys and "Run M, đặt lệch" in sys
    assert "TURN | ago=1 | q=Phân tích lỗi đặt lệch của M" in sys and "FOCUS | kind=rollouts | run=M | failure=L-PLACE-POSE" in sys
    # the reading step shows it, with where it came from
    [u] = [d for e, d in evs2 if e == "step" and d["kind"] == "understand"]
    assert "Đối tượng: run M, nhãn L-PLACE-POSE (kế thừa từ câu trước)." in u["view"]["lines"]
    assert "Kịch bản: Điều kiện và seed." in u["view"]["lines"]


def test_a_hosted_model_gets_no_number_of_an_earlier_answer(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _objects(idx)
    msgs = [*_ask(S1[0]), {"role": "assistant", "content": "Run M: 28 lượt đặt lệch trong 44 lượt hỏng, xa nhất 15,85 cm."}, *_ask(S1[1])]
    _, seen, _ = _turn(monkeypatch, msgs)
    sys = _system(seen)
    assert "TURN | ago=1" in sys and "NUMBERS |" not in sys and "15,85" not in sys
    assert all("15,85" not in str(m.get("content")) for m in seen[0])


# ------------------------------------------------------------------ no focus: today's turn
@pytest.mark.parametrize("q", ["Trang này cho thấy gì?", "Xin chào"])
def test_no_focus_is_todays_turn(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, q: str) -> None:
    _objects(idx)
    assert focus.resolve(q, "#/home").kind == "none"
    evs, seen, rec = _turn(monkeypatch, _ask(q), route="#/home")
    assert next(d for e, d in evs if e == "trace_start")["tools_forced"] == registry.forced_tools(q, "#/home")
    sys = _system(seen)
    assert "OBJECT OF THIS QUESTION" not in sys and "EARLIER TURNS" not in sys and "ANALYSIS SKILL" not in sys
    assert rec["focus"] == "FOCUS | kind=none" and "skills" not in rec and "skill_checks" not in rec
    assert not any(e == "step" and d["kind"] == "understand" for e, d in evs)  # a quick turn's steps as before
    ctx = {"route": "#/home", "task": "tray", "round": "jig-r1"}
    assert sys.startswith(llm.build_messages({"messages": _ask(q), "mode": "ask"}, ctx)[0][0]["content"].split(" Current page:")[0])


# ------------------------------------------------------------------ skills only when routed
def test_the_skills_prompt_only_when_a_skill_is_routed(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _objects(idx)
    _, seen, rec = _turn(monkeypatch, _ask("Run M thế nào?"), route="#/runs")
    assert Focus.parse(rec["focus"]).kind == "run" and skills.route("Run M thế nào?", "run", "ask") == []
    assert "ANALYSIS SKILL" not in _system(seen) and "skills" not in rec
    evs, seen, rec = _turn(monkeypatch, _ask(S1[0]), mode="investigate")
    sys = _system(seen)
    assert "ANALYSIS SKILL" in sys and "SKILL failure_analysis" in sys and skills.get("failure_analysis").body[:60] in sys
    assert rec["skills"] == ["failure_analysis"] and rec["skill_checks"] == list(skills.get("failure_analysis").checks)
    # the trace never carries the skill's text or the prompt
    shown = str([d for e, d in evs if e in ("step", "trace_start", "done")])
    assert "ANALYSIS SKILL" not in shown and skills.get("failure_analysis").body[:60] not in shown and "OBJECT OF THIS" not in shown


def test_every_skill_check_runs_on_every_answer() -> None:
    """A skill's checks are handed to the critique by recording them: each maps to a function that
    already runs on every answer. A new check outside ``llm.ALWAYS_CHECKS`` fails here until wired."""
    for name, (fn, _kind) in skills.KNOWN_CHECKS.items():
        assert fn in llm.ALWAYS_CHECKS, name
        assert callable(getattr(critique, fn)), fn


# ------------------------------------------------------------------ the "Hiểu câu hỏi" lines
def test_the_understand_view_names_the_object_and_the_playbook() -> None:
    g = trace_view.Guard()
    f = Focus(kind="rollouts", run="M", level=2, failure="L-PLACE-POSE", inherited_from="previous")
    v = trace_view.understand_view({"objects": {"runs": ["C_70"]}}, ["Các lượt thi"], g, "vi", focus=f, skills=["failure_analysis", "rollout_drilldown"])
    assert v["lines"] == ["Đối tượng: run M, mức 2, nhãn L-PLACE-POSE (kế thừa từ câu trước).",
                          "Kịch bản: Phân tích lỗi, Xem từng lượt thi.", "Định tra: Các lượt thi."]  # fmt: skip
    v = trace_view.understand_view({}, [], g, "en", focus=Focus(kind="condition", run="M", seed=1000107), skills=["condition_seed"])
    assert v["lines"] == ["Object: run M, seed 1000107.", "Playbook: Conditions and seeds."]
    # no focus: the reading's objects, as before
    v = trace_view.understand_view({"objects": {"runs": ["M"], "levels": ["2"]}}, [], g, "vi", focus=Focus())
    assert v["lines"] == ["Đối tượng: run M, mức 2."]
    assert set(trace_view.SKILL_NAMES) == {s.id for s in skills.load_all()}  # every skill has a readable name


def test_the_guard_still_takes_a_hidden_run_from_the_view() -> None:
    g = trace_view.Guard(hidden=lambda s: bool(__import__("re").search(r"\brun N\b", s)))
    v = trace_view.understand_view({"objects": {"runs": ["M"]}}, [], g, "vi", focus=Focus(kind="run", run="N"))
    assert v == {}  # neither the focus line nor the reading's objects stand in for it


# ------------------------------------------------------------------ hidden and held runs
def test_a_focus_never_names_a_hidden_or_held_run(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _objects(idx)
    for f in (Focus(kind="run", run="N"), Focus(kind="run", run="C70_R1"), Focus(kind="rollout", rollout="C70_R1/l1-s1000100", run="M"),
              Focus(kind="round", compare_runs=("M", "N")), Focus(kind="rollouts", run="M", rollout="N/l1-s1000100")):  # fmt: skip
        assert llm.focus_safe(f) == Focus(), f
    assert llm.focus_safe(Focus(kind="run", run="M")) == Focus(kind="run", run="M")
    # a FOCUS row the client sends back that names the held run is never kept, shown or told
    forged = {"role": "assistant", "content": "…", "focus": "FOCUS | kind=rollouts | run=C70_R1 | failure=L-PLACE-POSE"}
    evs, seen, rec = _turn(monkeypatch, [*_ask("Lượt nào hỏng?"), forged, *_ask(S1[1])])
    assert "C70_R1" not in rec["focus"] and "C70_R1" not in _system(seen)
    assert "C70_R1" not in str([d for e, d in evs if e in ("step", "done", "trace_start")])
    # a question about the hidden run gets the guard's answer, no focus
    evs, seen, rec = _turn(monkeypatch, _ask("Run N hỏng ở đâu?"))
    # (its stored record names run N, so the trace reader holds it back: the done event says it)
    assert evs[-1][1]["guard"] == "hidden" and not seen and "focus" not in evs[-1][1]


def test_lookups_take_the_focus_only_where_the_question_and_arguments_say_nothing(idx: ConsolePaths) -> None:
    _objects(idx)
    fo = {"run": "M", "level": 2, "failure": "L-PLACE-POSE"}
    ctx = {"task": "tray", "round": "jig-r1", "lang": "vi", "question": "Mở video lượt tệ nhất cho tôi", "focus": fo}
    t = registry.call("rollouts", {}, ctx)["model"]
    assert t.startswith("ROLLOUTS | round=jig-r1 | run=M | level=2 | failure=Đặt lệch")
    # the question's own words win: level 1 named
    t = registry.call("rollouts", {}, {**ctx, "question": "Lượt tệ nhất ở mức 1"})["model"]
    assert t.startswith("ROLLOUTS | round=jig-r1 | run=M | level=1 | failure=Đặt lệch")
    # a call with arguments (the model's own) keeps them as they are
    t = registry.call("rollouts", {"level": 1}, ctx)["model"]
    assert t.startswith("ROLLOUTS | round=jig-r1 | run=M | level=1 | matching=")
    # no focus: as before
    t = registry.call("rollouts", {}, {k: v for k, v in ctx.items() if k != "focus"})["model"]
    assert t.startswith("ROLLOUTS | round=jig-r1 | run=M | matching=")


def test_s1_turn_three_opens_the_worst_misplaced_rollout(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """S1 as one conversation: turn 3 keeps run M and the misplaced label through turn 2, so the
    rollouts lookup lists the misplaced rollouts of M farthest first."""
    _objects(idx)
    msgs: list[dict[str, Any]] = []
    rec: dict[str, Any] = {}
    for q in (*S1, "Mở video lượt tệ nhất cho tôi"):
        msgs.append({"role": "user", "content": q})
        evs, _, rec = _turn(monkeypatch, msgs, mode="investigate")
        msgs.append({"role": "assistant", "content": rec["answer"], "focus": rec["focus"]})
    assert rec["focus"] == "FOCUS | kind=rollouts | run=M | failure=L-PLACE-POSE | inherited_from=previous"
    t = _tool_text(evs, rec, "rollouts")
    assert t.startswith("ROLLOUTS | round=jig-r1 | run=M | failure=Đặt lệch") and "sorted_by=dist_cm desc" in t
    assert set(rec["skills"]) == {"video_request", "rollout_drilldown"}


# ------------------------------------------------------------------ a comparison's opening words
_ROUNDS = {"rounds": [
    {"id": "tray-r1", "number": 1, "title": {"vi": "Vòng 1 Failure → Data trên bản 425 bài", "en": "Failure → Data round 1"},
     "runs": [{"id": r} for r in ("C_ALL", "C_70", "B_ALL", "B_70")]},
    {"id": "tray-jig-r1", "number": 2, "title": {"vi": "Vòng trên cảnh đồ gá: run M", "en": "Jig-scene round: run M"},
     "runs": [{"id": "M"}]},
]}  # fmt: skip


@pytest.fixture(name="rounds")
def _rounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(focus, "manifest", lambda: _ROUNDS)


def _both(f: Focus) -> tuple[str, str, str, str]:
    return (llm.focus_words(f, "vi"), llm.focus_words(f, "en"), trace_view.focus_line(f, "vi"), trace_view.focus_line(f, "en"))


def test_a_run_beside_the_runs_of_another_round(rounds: None) -> None:
    """R2 on 4178 opened "Các run M, C_ALL, C_70, B_ALL, B_70, các vòng tray-jig-r1, tray-r1"."""
    f = Focus(kind="round", compare_runs=("M", "C_ALL", "C_70", "B_ALL", "B_70"), compare_rounds=("tray-jig-r1", "tray-r1"))
    assert _both(f) == ("M so với 4 run vòng 1", "M beside the 4 round-1 runs",
                        "Đối tượng: M so với 4 run vòng 1.", "Object: M beside the 4 round-1 runs.")  # fmt: skip


def test_a_round_without_a_short_name_keeps_its_id(rounds: None) -> None:
    f = Focus(kind="round", compare_runs=("C_70", "M"), compare_rounds=("tray-r1", "tray-jig-r1"))
    assert llm.focus_words(f, "vi") == "C_70 so với M"
    g = Focus(kind="round", compare_runs=("C_70", "M", "M2"), compare_rounds=("tray-r1", "tray-jig-r1"))
    jig = {"rounds": [_ROUNDS["rounds"][0], {**_ROUNDS["rounds"][1], "runs": [{"id": "M"}, {"id": "M2"}]}]}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(focus, "manifest", lambda: jig)
        assert focus.compare_words(g, "vi") == "C_70 so với 2 run tray-jig-r1"
        assert focus.compare_words(g, "en") == "C_70 beside the 2 runs of tray-jig-r1"


def test_two_runs_of_one_round(rounds: None) -> None:
    f = Focus(kind="round", compare_runs=("C_70", "C_ALL"), compare_rounds=("tray-r1",))
    assert _both(f) == ("C_70 và C_ALL", "C_70 and C_ALL", "Đối tượng: C_70 và C_ALL.", "Object: C_70 and C_ALL.")
    three = Focus(kind="round", compare_runs=("C_70", "C_ALL", "B_70"), compare_rounds=("tray-r1",))
    assert llm.focus_words(three, "vi") == "C_70, C_ALL và B_70"


def test_two_rounds_without_runs(rounds: None) -> None:
    f = Focus(kind="round", compare_rounds=("tray-r1", "tray-jig-r1"))
    assert _both(f) == ("Vòng tray-r1 và vòng tray-jig-r1", "Round tray-r1 and round tray-jig-r1",
                        "Đối tượng: vòng tray-r1 và vòng tray-jig-r1.", "Object: round tray-r1 and round tray-jig-r1.")  # fmt: skip


def test_other_focuses_keep_their_words(rounds: None) -> None:
    """A run, a single round or runs that mix rounds another way read as before."""
    assert llm.focus_words(Focus(kind="rollouts", run="M", level=2, failure="L-PLACE-POSE"), "vi") == "Run M, mức 2, đặt lệch"
    assert focus.compare_words(Focus(kind="round", compare_rounds=("tray-r1",)), "vi") == ""
    mixed = Focus(kind="round", compare_runs=("C_70", "M", "B_70"), compare_rounds=("tray-r1", "tray-jig-r1"))
    assert focus.compare_words(mixed, "vi") == ""
    assert llm.focus_words(mixed, "vi") == "Các run C_70, M, B_70, các vòng tray-r1, tray-jig-r1"
