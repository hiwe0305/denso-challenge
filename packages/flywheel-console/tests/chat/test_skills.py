"""Skills of the console chat (design 29/11/2026 §5): every file loads and validates, sample
questions route to their skill, a plain question routes to none, and the files ship in the wheel."""
# ruff: noqa: E501  (sample questions stay on one line each)

from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
import yaml
from flywheel.console.chat import critique, registry, skills
from flywheel.console.index import hidden, tasks

IDS = ("run_deep_dive", "failure_analysis", "rollout_drilldown", "condition_seed", "training_log", "data_card",
       "data_to_result", "compare_side_by_side", "benchmark", "video_request", "cost", "project_next")  # fmt: skip
PKG = Path(skills.__file__).resolve().parents[5]  # packages/flywheel-console

# each question must route to its skill first (vi, and en where a user would ask in English)
SAMPLES: dict[str, list[str]] = {
    "run_deep_dive": [
        "Phân tích toàn bộ chuỗi của run M.",
        "Run C_70 từ dữ liệu đến kết quả thi thế nào, từ đầu đến cuối?",
        "Walk me through run M end to end.",
    ],
    "failure_analysis": [
        "Run M hỏng ở đâu?",
        "Lỗi chính của C_70 là gì, vì sao hỏng?",
        "What are the main failure modes of run M?",
    ],
    "rollout_drilldown": [
        "Lượt nào tệ nhất của run M?",
        "Bao nhiêu lượt lệch 5–7,5 cm, phân bố độ lệch ra sao?",
        "Show the distance distribution of the worst rollout of M.",
    ],
    "condition_seed": [
        "Seed nào khó nhất ở mức 2?",
        "Điều kiện nào hỏng cả 3 lượt lặp?",
        "Which seeds are stable across the three repeats?",
    ],
    "training_log": [
        "Loss của run M đi ngang từ bước nào?",
        "Nên train bao nhiêu bước, đọc log W&B giúp tôi.",
        "What does the training log of M say about eval/err?",
    ],
    "data_card": [
        "Bộ dữ liệu jig2 gồm những gì, bao nhiêu episode?",
        "Thẻ dữ liệu của tập train run M: thành phần và nguồn gốc?",
        "What is in the dataset tray_s1?",
    ],
    "data_to_result": [
        "Dữ liệu bước đặt có giúp M tăng kết quả không?",
        "M tốt lên là nhờ dữ liệu đồ gá phải không?",
        "Did the place-step data help run M?",
    ],
    "compare_side_by_side": [
        "So sánh M với C_70.",
        "Vòng 1 và vòng đồ gá khác nhau thế nào?",
        "Compare run M and C_70 side by side.",
    ],
    "benchmark": [
        "Checkpoint của tác giả được bao nhiêu trên task hai bàn?",
        "Benchmark của Ψ₀ thế nào, paper báo bao nhiêu?",
        "What did the authors' checkpoint score on the two-table task?",
    ],
    "video_request": [
        "Cho xem video lượt M/l2-s1000107-r1.",
        "Video lượt hỏng cho thấy gì?",
        "Play the video of that rollout.",
    ],
    "cost": [
        "Chi phí của vòng đồ gá là bao nhiêu CU?",
        "Train M tốn bao nhiêu, ước tính hay thực đo?",
        "How much did run M cost in GPU hours?",
    ],
    "project_next": [
        "Bước tiếp theo của dự án là gì?",
        "Run K là gì, kế hoạch thế nào?",
        "What comes next for the project?",
    ],
}
PLAIN = ["Xin chào, bạn khỏe không?", "Hôm nay thời tiết thế nào?", "Giúp tôi tóm tắt kết quả vòng đồ gá.",
         "Hello, who are you?", "Có những trang nào trên console?"]  # fmt: skip
# questions that hit many skills at once: still at most MAX_SKILLS
BUSY = [
    "So sánh chi phí, loss, log, seed, video và lỗi của run M với C_70 trên benchmark hai bàn, bước tiếp theo là gì?",
    "Compare the cost, training log, seeds, rollouts and failure modes of M versus C_70, and what comes next?",
]


def test_all_twelve_load_and_validate() -> None:
    loaded = skills.load_all()
    assert [s.id for s in loaded] == list(IDS)
    for s in loaded:
        assert skills.validate(s) == [], s.id
        assert s.path is not None and s.path.name == f"{s.id}.md"
        assert set(s.focus) <= skills.FOCUS_KINDS and s.shape in skills.SHAPES
        assert all(t in registry.TOOLS for t in (*s.tools_required, *s.tools_optional))


def test_known_checks_exist_in_critique() -> None:
    """Each check a skill may name is a function of critique.py, and a banned kind it really reports."""
    for name, (fn, kind) in skills.KNOWN_CHECKS.items():
        assert callable(getattr(critique, fn, None)), name
        if kind is not None:
            assert kind in critique._TEXT and f"{kind}_fix" in critique._TEXT, name


@pytest.mark.parametrize(("sid", "q"), [(sid, q) for sid, qs in SAMPLES.items() for q in qs])
def test_sample_routes_to_its_skill(sid: str, q: str) -> None:
    got = [s.id for s in skills.route(q)]
    assert got and got[0] == sid, (q, got)


def test_every_skill_has_two_samples() -> None:
    assert set(SAMPLES) == set(IDS)
    assert all(len(qs) >= 2 for qs in SAMPLES.values())


@pytest.mark.parametrize("q", PLAIN)
def test_plain_question_routes_to_none(q: str) -> None:
    assert skills.route(q) == []


@pytest.mark.parametrize("q", BUSY + [q for qs in SAMPLES.values() for q in qs])
def test_never_more_than_two(q: str) -> None:
    assert len(skills.route(q)) <= skills.MAX_SKILLS
    assert len(skills.route(q, mode="investigate")) <= skills.MAX_SKILLS


@pytest.mark.parametrize(
    ("q", "first", "never"),
    [  # questions of the deep suite (tests/chat/suite/deep25.json) that routed wrong once
        (
            "Bao nhiêu lượt của M đặt lệch trong khoảng 5 đến 7,5 cm, tức suýt đạt chuẩn?",
            "rollout_drilldown",
            None,
        ),  # P4
        (
            "Lượt hỏng của M mất bao lâu (thời gian mô phỏng) so với lượt thành công? Lỗi hết giờ có liên quan không?",
            "rollout_drilldown",
            None,
        ),  # P3
        (
            "Kết quả so sánh 60 lượt cho thấy gì về chất lượng đặt khay của M so với các run vòng 1?",
            "compare_side_by_side",
            "video_request",
        ),  # R2
        (
            "Cho tôi xem video các lượt hỏng vì đặt lệch của M ở mức 2, kèm độ lệch của từng lượt",
            "video_request",
            None,
        ),  # V1
        (
            "Video egocentric của đội có bao nhiêu clip?",
            None,
            "video_request",
        ),  # V7: egocentric clips, not rollouts
        (
            "Giúp tôi xem bảng lỗi của run M",
            "failure_analysis",
            "data_to_result",
        ),  # "giúp tôi" is not "có giúp"
    ],
)
def test_suite_traps(q: str, first: str | None, never: str | None) -> None:
    got = [s.id for s in skills.route(q)]
    if first:
        assert got and got[0] == first, (q, got)
    if never:
        assert never not in got, (q, got)


R2 = (
    "Kết quả so sánh 60 lượt cho thấy gì về chất lượng đặt khay của M so với các run vòng 1, "
    "và khi nới ngưỡng thì thứ hạng có đổi không?"
)
_FX = json.loads(
    (Path(__file__).parent / "fixtures" / "deep25_dropped.json").read_text(encoding="utf-8")
)


def test_r2_routes_to_the_order_step() -> None:
    """R2 asks whether the order changes: it routes to compare_side_by_side, whose script answers
    that part from the ORDER_CHANGE row (2 of 3 live answers skipped it, 29/11/2026)."""
    got = skills.route(R2, mode="investigate")
    assert got and got[0].id == "compare_side_by_side", [s.id for s in got]
    assert "order_claims" in got[0].checks


@pytest.mark.parametrize("sid", ["compare_side_by_side", "benchmark"])
def test_order_step_in_skill(sid: str) -> None:
    s = skills.get(sid)
    assert s is not None and "order_claims" in s.checks
    for words in ("ORDER_CHANGE row", "never compute the order yourself", "inside one round only",
                  "never place M in round 1's order", "Trong nhóm run vòng 1"):  # fmt: skip
        assert words in s.body, (sid, words)


@pytest.mark.parametrize(
    "line",
    [
        "- Trong nhóm run vòng 1, thứ tự không đổi khi nới ngưỡng; ở 10 cm, B_70 và B_ALL bằng nhau.",
        "- Trong nhóm run vòng 1, thứ tự C_70 > B_70 > B_ALL > C_ALL giữ nguyên ở mọi ngưỡng, chỉ hoà ở 10 cm.",
    ],
)
def test_an_order_sentence_as_the_skill_says_passes_the_checks(line: str) -> None:
    """The order sentence of step 7, in an answer that also names M (two rounds), passes the
    critique's ranking and order checks on the rows of R2 (compare_runs_60 with ORDER rows)."""
    rows = _FX["order_check"][0]["rows"]
    assert any(r.startswith("ORDER_CHANGE |") for ev in rows for r in str(ev).splitlines())
    answer = (
        "- M: 47/60 lượt thành công (78,3 %), khác cảnh và bộ chấm nên chỉ đặt cạnh nhau.\n" + line
    )
    issues = critique.check_numbers(answer, rows, critique.known_runs()) + critique.banned(
        answer, rows
    )
    assert issues == [], issues


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        (
            "- Thứ tự không đổi: M > C_70 > B_70 > B_ALL > C_ALL ở mọi ngưỡng.",
            "ranking",
        ),  # M in round 1's order
        (
            "- Trong nhóm run vòng 1, thứ tự có đổi khi nới ngưỡng.",
            "order",
        ),  # against ORDER_CHANGE changes=no
    ],
)
def test_an_order_sentence_against_the_skill_fails_the_checks(line: str, kind: str) -> None:
    rows = _FX["order_check"][0]["rows"]
    answer = (
        "- M: 47/60 lượt thành công (78,3 %), khác cảnh và bộ chấm nên chỉ đặt cạnh nhau.\n" + line
    )
    issues = critique.check_numbers(answer, rows, critique.known_runs()) + critique.banned(
        answer, rows
    )
    assert [i.get("kind") for i in issues] == [kind], issues


def test_busy_question_gives_two() -> None:
    assert len(skills.route(BUSY[0])) == 2


def test_focus_kind_breaks_a_tie() -> None:
    # "chi phí" and "loss" hit cost and training_log once each: the design order puts training_log
    # first, a focus on cost turns that round, a focus neither skill has does not
    q = "chi phí và loss"
    assert [s.id for s in skills.route(q)] == ["training_log", "cost"]
    assert [s.id for s in skills.route(q, focus_kind="cost")] == ["cost", "training_log"]
    assert [s.id for s in skills.route(q, focus_kind="benchmark")] == ["training_log", "cost"]
    # then the chat mode: "ask" prefers a quick skill, "investigate" a deep one
    q = "rollout video"
    assert [s.id for s in skills.route(q)] == ["rollout_drilldown", "video_request"]
    assert [s.id for s in skills.route(q, mode="ask")] == ["video_request", "rollout_drilldown"]
    assert [s.id for s in skills.route(q, mode="investigate")] == [
        "rollout_drilldown",
        "video_request",
    ]
    # focus comes before mode: both skills focus on a rollout, so the mode decides; only
    # rollout_drilldown focuses on a condition, so it wins even in the quick mode
    assert skills.route(q, focus_kind="rollout", mode="ask")[0].id == "video_request"
    assert skills.route(q, focus_kind="condition", mode="ask")[0].id == "rollout_drilldown"


def test_more_hits_win_over_focus() -> None:
    q = "Chi phí CU của run M, ước tính hay thực đo?"
    assert skills.route(q, focus_kind="run")[0].id == "cost"


def test_prompt_block_holds_the_bodies() -> None:
    picked = [skills.get("rollout_drilldown"), skills.get("video_request")]
    assert all(picked)
    block = skills.prompt_block([s for s in picked if s])
    for s in picked:
        assert s is not None
        assert s.body in block and f"SKILL {s.id}" in block
        assert all(t in block for t in s.tools_required)
    assert skills.prompt_block([]) == ""
    assert skills.tools_to_load([s for s in picked if s]) == ["rollouts"]


# ------------------------------------------------------------------ what every body keeps
def _bodies() -> list[tuple[str, str]]:
    return [(s.id, s.body) for s in skills.load_all()]


def test_bodies_never_say_dat_before_a_count() -> None:
    for sid, body in _bodies():
        assert not critique.COUNT_VERB_RX.search(body), sid


def _lines_outside_bans(body: str) -> list[str]:
    """The lines of a body outside its "Never conclude:" and "Traps already met:" parts."""
    out, banned = [], False
    for line in body.splitlines():
        if re.match(r"^[A-Z][^:]*:$", line.strip()):
            banned = line.strip() in ("Never conclude:", "Traps already met:")
            continue
        if not banned:
            out.append(line)
    return out


def test_ranking_words_only_as_banned() -> None:
    """Outside the never and trap parts, a ranking word stands only in a sentence that bans it,
    or as 'cao nhất' with its number inside one round, which compare_side_by_side allows."""
    rank = re.compile(r"đứng đầu|dẫn đầu|thứ hạng|xếp hạng|tốt nhất|cao nhất", re.I)
    for sid, body in _bodies():
        assert "Never conclude:" in body and "Traps already met:" in body, sid
        for line in _lines_outside_bans(body):
            if rank.search(line):
                assert re.search(r"never|no ranking|inside one round", line, re.I), (sid, line)


def test_video_bodies_never_claim_to_watch() -> None:
    """Outside the never and trap parts, "video cho thấy" stands only where it is banned."""
    for sid, body in _bodies():
        for line in _lines_outside_bans(body):
            if critique.VIDEO_RX.search(line):
                assert re.search(r"never", line, re.I), (sid, line)


@pytest.mark.parametrize("sid", ["failure_analysis", "rollout_drilldown"])
def test_place_pose_trap_keeps_the_5_cm_band(sid: str) -> None:
    """A misplaced rollout can end within 5 cm with its yaw off: the skill says so as a trap and
    asks for the count of each distance band, never "every misplaced rollout is over 5 cm"."""
    body = dict(_bodies())[sid]
    traps = body.split("Traps already met:", 1)[1].split("Never conclude:", 1)[0]
    line = next(x for x in traps.splitlines() if "within 5 cm" in x)
    assert re.search(r"yaw", line) and re.search(r"[Nn]ever", line), line


def test_bodies_name_no_held_or_hidden_run() -> None:
    """No skill names a run, story or folder the seed holds back (``withhold_eval``,
    ``withhold_runs``): the chat's own guards answer those questions."""
    m = tasks.parse(
        yaml.safe_load((PKG / "src/flywheel/console/seed/tasks.yaml").read_text(encoding="utf-8"))
    )
    h = hidden.from_manifest(m)
    held = {str(x) for r in m.rounds for x in r.withhold_eval}
    assert h.ids == {"C70_R1", "N"}  # the seed really hides some, so this checks something
    words = held | set(h.stories) | set(h.names)
    for f in sorted(skills.DIR.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        assert not h.mentions(text), f.name
        for w in words:
            assert not re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I), (f.name, w)


# ------------------------------------------------------------------ invalid files
GOOD = """---
id: {id}
focus: [run]
triggers: ['toàn bộ chuỗi']
tools_required: [run_card]
tools_optional: []
checks: [entity_bound_numbers]
shape: deep
---
Body.
"""


def _write(d: Path, name: str, text: str) -> Path:
    p = d / f"{name}.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_valid_tmp_skill_loads(tmp_path: Path) -> None:
    _write(tmp_path, "my_skill", GOOD.format(id="my_skill"))
    (s,) = skills.load_all(tmp_path)
    assert s.id == "my_skill" and s.body == "Body."
    assert skills.route("toàn bộ chuỗi", skills=[s]) == [s]


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("id: {id}", "id: other_name", "is not the file name"),
        ("[run_card]", "[no_such_tool]", "unknown tool: no_such_tool"),
        ("[entity_bound_numbers]", "[looks_fine]", "unknown check: looks_fine"),
        ("shape: deep", "shape: long", "shape 'long'"),
        ("focus: [run]", "focus: [galaxy]", "unknown focus kind: galaxy"),
        ("tools_optional: []", "tools_optional: [run_card]", "both required and optional"),
        ("Body.", "", "empty body"),
        ("checks:", "extra: 1\nchecks:", "unknown key: extra"),
    ],
)
def test_invalid_file_fails(tmp_path: Path, old: str, new: str, problem: str) -> None:
    p = _write(tmp_path, "bad", GOOD.replace(old, new).format(id="bad"))
    s, problems = skills.parse(p)
    assert s is not None
    assert any(problem in x for x in problems + skills.validate(s)), problems + skills.validate(s)
    with pytest.raises(skills.SkillError, match="bad.md"):
        skills.load_all(tmp_path)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("no front matter\n", "no front matter"),
        ("---\nid: [unclosed\n---\nBody\n", "not valid YAML"),
        ("---\n- a list\n---\nBody\n", "not a mapping"),
        (GOOD.format(id="bad").replace("'toàn bộ chuỗi'", "'(unclosed'"), "does not compile"),
    ],
)
def test_unreadable_file_fails(tmp_path: Path, text: str, problem: str) -> None:
    p = _write(tmp_path, "bad", text)
    s, problems = skills.parse(p)
    assert s is None and any(problem in x for x in problems), problems
    with pytest.raises(skills.SkillError, match=problem):
        skills.load_all(tmp_path)


# ------------------------------------------------------------------ the wheel
@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
def test_skill_files_ship_in_the_wheel(tmp_path: Path) -> None:
    """hatch packs ``src/flywheel`` whole; the .md files must not be left out (gitignore, excludes)."""
    out = subprocess.run(["uv", "build", "--wheel", "-q", "-o", str(tmp_path), str(PKG)],
                         capture_output=True, text=True, timeout=300)  # fmt: skip
    assert out.returncode == 0, out.stderr[-2000:]
    (wheel,) = tmp_path.glob("flywheel_console-*.whl")
    names = set(zipfile.ZipFile(wheel).namelist())
    for sid in IDS:
        assert f"flywheel/console/chat/skills/{sid}.md" in names, sid
    assert "flywheel/console/chat/skills/__init__.py" in names
