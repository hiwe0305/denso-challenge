"""Run M's "Tới bàn B" from its own measurement (Hiếu, 29/11/2026): the index reads the
``on-table-b.json`` the scorer and eval team (DA-42) writes, checks it against
``story.jig.rollouts`` and refuses a bad file; without the file the cell stays missing."""
# ruff: noqa: E501  (expected texts stay on one line each)

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from flywheel.console.index import jig, story, tasks
from flywheel.console.paths import ConsolePaths
from test_jig_index import _c60_outcome, _c60_pair

FIXTURE = Path(__file__).parent / "fixtures" / "jig" / "on-table-b.json"
REL = "tray/eval/jig-m/on-table-b.json"
SEED_REL = "tray/eval/jig-m-100000-r3/on-table-b.json"  # seed/tasks.yaml, run M


def _rollouts(run: str = "M") -> list[dict[str, Any]]:
    """story.jig.rollouts of the fixture's run: 3 repeats x 2 levels x 30 seeds, i in that order."""
    out, i = [], 0
    for rep in range(3):
        for lv in (1, 2):
            for s in range(30):
                out.append({"i": i, "run": run, "level": lv, "seed": 1000000 + lv * 100 + s, "repeat": rep})
                i += 1
    return out


def _run(rel: str | None = REL) -> Any:
    return SimpleNamespace(id="M", on_table_b=rel)


def _put(root: Path, doc: dict[str, Any] | None = None, rel: str = REL) -> Path:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    if doc is None:
        shutil.copyfile(FIXTURE, f)
    else:
        f.write_text(json.dumps(doc), encoding="utf-8")
    return f


def _doc() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_fixture_is_read_and_checked(tmp_path: Path) -> None:
    _put(tmp_path)
    m = jig.on_table_b(tmp_path, _run(), _rollouts())
    assert m is not None
    assert m["path"] == f"fwdata/{REL}" and m["rule"].startswith("TEST FIXTURE") and m["git_sha"] == "0" * 40
    assert m["totals"] == {"0": {"on_b": 54, "flat": 52, "n": 60}, "1": {"on_b": 56, "flat": 54, "n": 60},
                           "2": {"on_b": 51, "flat": 49, "n": 60}}  # fmt: skip


def test_no_file_or_no_manifest_key_gives_none(tmp_path: Path) -> None:
    assert jig.on_table_b(tmp_path, _run(), _rollouts()) is None  # not written yet
    _put(tmp_path)
    assert jig.on_table_b(tmp_path, _run(None), _rollouts()) is None
    assert jig.on_table_b(tmp_path, None, _rollouts()) is None


def _ladder(root: Path, m_on_b: dict[str, Any] | None) -> dict[str, Any]:
    ed = root / "eval"
    ed.mkdir(exist_ok=True)
    rows = [{"success": i < 10, "failure": None if i < 10 else "L-PLACE-POSE", "reach_b": i < 46,
             "distance_m": 0.06, "yaw_error_deg": 4.0} for i in range(60)]  # fmt: skip
    (ed / "place-error-C_70.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    block = {"rollouts": [{"run": "M", "repeat": 0, "success": True, "failure": None, "steps": [True] * 7,
                           "dist_cm": 2.0, "yaw_deg": 1.0} for _ in range(60)]}  # fmt: skip
    pair_rnd = SimpleNamespace(id="tray-r1", eval_dir="eval")
    rnd = SimpleNamespace(id="tray-jig-r1", baseline="M", scene="jig2", scorer_version=2)
    lad = jig.ladder60(root, block, rnd, pair_rnd, ["C_70"], {"C_70": 50}, m_on_b)  # type: ignore[arg-type]
    assert lad is not None
    return lad


def test_the_ladder_cell_is_repeat_0_and_the_note_gives_repeats_1_and_2(tmp_path: Path) -> None:
    _put(tmp_path)
    m = jig.on_table_b(tmp_path, _run(), _rollouts())
    lad = _ladder(tmp_path, m)
    by = {r["run"]: r for r in lad["runs"]}
    assert by["M"]["reach_b"] == 54 and by["C_70"]["reach_b"] == 50
    vi, en = lad["reach_b_rule"]["vi"], lad["reach_b_rule"]["en"]
    assert vi.endswith("Run M (lần lặp 0) theo luật đồ gá: tâm khay trong mặt bàn B và đáy khay cao không quá chiều cao gờ dẫn, nên khay tựa trên gờ dẫn của đồ gá vẫn tính là trên bàn B; không so ngang được với số onb.py 3 cm của vòng 1. Hình học: test fixture geometry. Số đo: fwdata/tray/eval/jig-m/on-table-b.json; lần lặp 1–2: 56, 51.")
    assert en.endswith("Run M (repeat 0) by the jig rule: tray centre inside table B's top and its underside no higher than the guides, so a tray resting on the jig's guides counts as on table B; not like-for-like with round 1's onb.py 3 cm count. Geometry: test fixture geometry. Measured in fwdata/tray/eval/jig-m/on-table-b.json; repeats 1–2: 56, 51.")
    assert "chưa có số đo" not in vi and "Run M chưa có" not in vi and "no count" not in en
    assert vi.startswith("Tới bàn B: khay nằm trên bàn B ở cuối lượt (onb.py")
    assert f"fwdata/{REL} (repeat 0; rule: TEST FIXTURE rule: not a measurement; tests/index/fixtures/jig/on-table-b.json @ 000000000000)" in lad["sources"]
    assert any("demo.ladder.on_table_b" in x for x in lad["sources"])
    # without the file: M's cell is missing and the note says so
    bare = _ladder(tmp_path, None)
    assert {r["run"]: r["reach_b"] for r in bare["runs"]}["M"] is None
    assert bare["reach_b_rule"] == jig.REACH_B_RULE and not any("on-table-b" in x for x in bare["sources"])


def test_nhom_a_extra_fields_are_accepted_and_only_on_b_is_read(tmp_path: Path) -> None:
    """Nhóm A's file adds ``flat_rule`` and ``onb_3cm`` per repeat (Website, 29/11/2026): accepted,
    never read into the ladder (the cell is on_b of the jig rule, never the onb.py 3 cm count)."""
    d = _doc()
    d["flat_rule"] = "fixture flat rule"
    for k, v in zip(("0", "1", "2"), (11, 12, 13), strict=True):
        d["totals"][k]["onb_3cm"] = v
    _put(tmp_path, d)
    m = jig.on_table_b(tmp_path, _run(), _rollouts())
    assert m is not None and m["totals"]["0"] == {"on_b": 54, "flat": 52, "n": 60}
    lad = _ladder(tmp_path, m)
    assert {r["run"]: r["reach_b"] for r in lad["runs"]}["M"] == 54
    assert "onb_3cm" not in json.dumps(lad) and "flat_rule" not in json.dumps(lad)


def _set(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def go(d: dict[str, Any]) -> None:
        *head, last = path.split(".")
        cur: Any = d
        for k in head:
            cur = cur[int(k)] if isinstance(cur, list) else cur[k]
        if isinstance(cur, list):
            cur[int(last)] = value
        else:
            cur[last] = value
    return go


def _drop_row(d: dict[str, Any]) -> None:
    d["rows"].pop(5)


def _dup_row(d: dict[str, Any]) -> None:
    d["rows"][5] = dict(d["rows"][4])


def _no_key(d: dict[str, Any]) -> None:
    d.pop("geometry")


BAD: list[tuple[str, Callable[[dict[str, Any]], None], str]] = [
    ("totals off", _set("totals.0.on_b", 55), r"totals\['0'\]\.on_b: 55, the rows give 54"),
    ("flat total off", _set("totals.2.flat", 50), r"totals\['2'\]\.flat: 50, the rows give 49"),
    ("n not 60", _set("totals.1.n", 59), r"totals\['1'\]\.n: 59, the rows give 60"),
    ("a row missing", _drop_row, r"rows: 1 rollouts of run M have no row \(i \[5\]\)"),
    ("i twice", _dup_row, r"rows\[5\]\.i: rollout 4 is listed twice"),
    ("i not M's rollout", _set("rows.7.seed", 1000999), r"rows\[7\]: rollout 7 is \(level, seed, repeat\) \(1, 1000107, 0\) in story\.jig\.rollouts, the row says \(1, 1000999, 0\)"),
    ("i unknown", _set("rows.7.i", 999), r"rows\[7\]\.i: run M has no rollout 999"),
    ("a bool is not an int", _set("rows.3.repeat", True), r"rows\[3\]\.repeat: expected an integer"),
    ("on_b not a bool", _set("rows.3.on_b", 1), r"rows\[3\]\.on_b: expected true or false"),
    ("flat but not on B", _set("rows.0.flat", True), r"rows\[0\]: flat but not on_b"),
    ("no geometry", _no_key, r"'geometry': expected a non-empty string"),
    ("empty rule", _set("rule", " "), r"'rule': expected a non-empty string"),
    ("an extra repeat", _set("totals.3", {"on_b": 0, "flat": 0, "n": 0}), r"'totals': repeats \['0', '1', '2', '3'\]"),
    ("rows not a list", _set("rows", {}), r"'rows': expected a non-empty list"),
]


@pytest.mark.parametrize(("name", "change", "why"), BAD, ids=[b[0] for b in BAD])
def test_a_bad_file_is_refused_with_a_clear_error(tmp_path: Path, name: str, change: Callable[[dict[str, Any]], None], why: str) -> None:
    d = _doc()
    change(d)
    _put(tmp_path, d)
    with pytest.raises(jig.OnTableBError, match=r"^fwdata/tray/eval/jig-m/on-table-b\.json: " + why):
        jig.on_table_b(tmp_path, _run(), _rollouts())


def test_a_repeat_of_other_than_60_rollouts_is_refused(tmp_path: Path) -> None:
    rolls = [r for r in _rollouts() if not (r["repeat"] == 2 and r["i"] >= 170)]
    d = _doc()
    d["rows"] = [r for r in d["rows"] if r["i"] in {x["i"] for x in rolls}]
    two = [r for r in d["rows"] if r["repeat"] == 2]
    d["totals"]["2"] = {"on_b": sum(r["on_b"] for r in two), "flat": sum(r["flat"] for r in two), "n": len(two)}
    _put(tmp_path, d)
    with pytest.raises(jig.OnTableBError, match="repeat 2 has 50 rows, expected 60"):
        jig.on_table_b(tmp_path, _run(), rolls)


def test_unreadable_json_is_refused(tmp_path: Path) -> None:
    f = tmp_path / REL
    f.parent.mkdir(parents=True)
    f.write_text("{not json", encoding="utf-8")
    with pytest.raises(jig.OnTableBError, match="not readable as JSON"):
        jig.on_table_b(tmp_path, _run(), _rollouts())


def test_the_seed_names_m_file_and_a_bad_one_stops_the_story_build(fw: ConsolePaths, tmp_path: Path) -> None:
    rnd = tasks.load(fw).round("tray-jig-r1")
    assert [(x.id, x.on_table_b) for x in rnd.runs if x.on_table_b] == [("M", SEED_REL)]
    _c60_outcome(fw)
    _c60_pair(fw)
    out = tmp_path / "out"
    story.build(fw, out)  # no file yet: the build goes on, M's cell stays missing
    _put(fw.fw_root, {"rule": "r", "script": "s", "git_sha": "g", "geometry": "x", "rows": [], "totals": {}}, SEED_REL)
    with pytest.raises(jig.OnTableBError, match=r"fwdata/tray/eval/jig-m-100000-r3/on-table-b\.json: 'rows'"):
        story.build(fw, tmp_path / "out2")


def test_a_withheld_run_cannot_declare_on_table_b(fw: ConsolePaths) -> None:
    raw = copy.deepcopy(tasks.load(fw).round("tray-jig-r1").raw)
    raw["runs"][1]["on_table_b"] = "tray/eval/jig-n-100000-r3/on-table-b.json"  # run N, withhold_runs
    with pytest.raises(tasks.ManifestError, match="on_table_b: the run is withheld"):
        tasks._round(raw, 0)
    pair = next(r for r in tasks.load(fw).rounds if "C70_R1" in r.withhold_eval)
    raw = copy.deepcopy(pair.raw)
    next(x for x in raw["runs"] if x["id"] == "C70_R1")["on_table_b"] = SEED_REL
    with pytest.raises(tasks.ManifestError, match="on_table_b: the run is withheld"):
        tasks._round(raw, 0)
