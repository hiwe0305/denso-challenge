"""Lookups by object (design 29/11/2026, P1): rollouts, rollout_get, conditions, train_log,
benchmark and run_card. A fixture that reproduces run M's summary numbers, plus the same checks
on the real index when the checkout has one (skipped otherwise, as in CI)."""
# ruff: noqa: E501  (index fixtures and expected rows stay on one line each)

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from chat_index import make_idx  # noqa: F401
from flywheel.console.chat import registry, tools_objects
from flywheel.console.paths import ConsolePaths
from test_analysis import _two_rounds

STEPS = ["approach_a", "grasp", "lift", "carry", "reach_b", "place", "release_stand"]


def _ro(level: int, ok: bool, failure: str | None, step: str | None, dist: float) -> dict[str, Any]:
    k = STEPS.index(step) if step else 7
    return {"run": "M", "level": level, "success": ok, "failure": failure, "sim_s": 33.8 if ok else 93.14, "dist_cm": dist,
            "yaw_deg": 4.0 if ok else 12.0, "tray_z": 0.852, "steps": [i < k for i in range(7)],
            "latch_t": [float(3 * i + 3) if i < k else None for i in range(7)]}  # fmt: skip


def _rollouts() -> list[dict[str, Any]]:
    """180 rollouts with run M's counts: 136 successes, 28 misplaced (farthest 15,85 cm), 13 tilts
    by first failed step (release_stand L2 8, place L1 3, release_stand L1 2), one each of timeout,
    drop and one hand; distances ≤ 5: 146, 5–7,5: 16, 7,5–10: 9, > 10: 9."""
    pose = iter([6.0] * 14 + [8.0] * 6 + [12.0] * 7 + [15.85])
    other = iter([2.0] * 10 + [6.5] * 2 + [9.0] * 3 + [11.0])
    spec = {1: [(True, None, None)] * 77 + [(False, "L-PLACE-POSE", "place")] * 8 + [(False, "L-TRAY-TILT", "place")] * 3 + [(False, "L-TRAY-TILT", "release_stand")] * 2,
            2: [(True, None, None)] * 59 + [(False, "L-PLACE-POSE", "place")] * 20 + [(False, "L-TRAY-TILT", "release_stand")] * 8
            + [(False, "L-TIMEOUT", "reach_b"), (False, "L-PART-DROP", "carry"), (False, "L-ONE-HAND", "grasp")]}  # fmt: skip
    out = []
    for lv, items in spec.items():
        for j, (ok, f, st) in enumerate(items):
            d = 3.0 if ok else next(pose) if f == "L-PLACE-POSE" else next(other)
            r = _ro(lv, ok, f, st, d)
            seed, rep = 1000100 + 30 * (lv - 1) + j % 30, j // 30
            r.update(i=len(out), seed=seed, repeat=rep, ep=f"M/l{lv}-s{seed}" + (f"-r{rep}" if rep else ""))
            out.append(r)
    return out


def _conditions() -> list[dict[str, Any]]:
    """60 conditions whose successes of three repeats spread as run M's: L1 18/11/1/0, L2 10/9/11/0."""
    out = []
    for lv, spread in ((1, [18, 11, 1, 0]), (2, [10, 9, 11, 0])):
        ks = [3] * spread[0] + [2] * spread[1] + [1] * spread[2]
        for j, k in enumerate(ks):
            out.append({"run": "M", "level": lv, "seed": 1000100 + 30 * (lv - 1) + j, "pass_k": k, "n_rep": 3,
                        "dist_cm_mean": 3.0 + (3 - k) * 2.0 + j / 100, "yaw_deg_mean": 4.5,
                        "top_failure": None if k == 3 else "L-PLACE-POSE",
                        "trials": [{"repeat": r, "success": r < k, "failure": None if r < k else "L-PLACE-POSE"} for r in range(3)]})  # fmt: skip
    return out


LOSS = [[s, 45.0 if s == 0 else 0.3 + 2.0 / (1 + s / 2000)] for s in range(0, 100_001, 1000)]
TAIL = ["wandb:  eval/unknown/err_l1_target_yaw 0.05543", "wandb: eval/unknown/err_l2_target_xy 0.01234",
        "wandb:                     train/epoch 1", "wandb:                              +5 ...",
        "wandb: 🚀 View run at https://wandb.ai/x/y/runs/z",
        "Training steps: 100%|██████████| 100000/100000 [8:24:47<00:00,  1.32it/s, loss=0.185, lr=0.0e+00]", "train exit 0"]  # fmt: skip


def _objects(idx: ConsolePaths) -> None:
    """The two rounds of test_analysis, plus the rows P1 reads: rollouts, conditions, the training
    of M with its log tail, the benchmark of the two-table task, round 1's earlier eval, costs."""
    _two_rounds(idx)
    p = idx.index / "story.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    j = s["jig"]
    held = [{**_ro(1, True, None, None, 0.5), "run": "C70_R1", "seed": 1000100, "repeat": 0, "ep": "C70_R1/l1-s1000100", "i": 900}]
    hidden = [{**_ro(1, True, None, None, 0.7), "run": "N", "seed": 1000100, "repeat": 0, "ep": "N/l1-s1000100", "i": 901}]
    j.update(steps=STEPS, rollouts=_rollouts() + held + hidden, log_run="M", train_log_tail=TAIL,
             conditions=_conditions() + [{"run": "C70_R1", "level": 1, "seed": 1000100, "pass_k": 3, "n_rep": 3, "dist_cm_mean": 0.5}],
             vm_phases={"setup_tray_m": 118.9, "train": 30416.8, "persist": 549.0},
             cost={"train": {"story": "DA-48", "cu": 56.15, "measure_kind": "actual"}, "eval": {"story": "DA-47", "cu": 6.8, "measure_kind": "actual"}})  # fmt: skip
    j["outcomes"][0]["repeat_dist"] = {"1": [18, 11, 1, 0], "2": [10, 9, 11, 0]}
    j["runs"] = [{"branch": "M", "job": "da48-ft-m-s0", "step": 99999, "max_steps": 100000, "episodes": 1037, "loss": LOSS,
                  "loss_last": 0.27, "val_last": 0.1737, "steps_per_s": 1.441, "samples_per_s": 23.05, "global_batch_size": 16}]  # fmt: skip
    s["runs"] = [{"branch": "C70_R1", "job": "da34-t6-ft-c70-r1-s0", "step": 39999, "max_steps": 40000, "loss": [[0, 40.0], [40000, 0.4]]}]
    s["eval"] = {"source": "docs/he/tray.md §16.6", "policy": "C @40k", "levels": [{"level": "L0", "n": 30, "successes": 5, "wilson": "7.3–33.6"},
                                                                                {"level": "L1", "n": 120, "successes": 9, "wilson": "4.0–13.6"}]}  # fmt: skip
    s["timeline"] += [{"date": "22/11/2026", "story": "DA-41", "title": {"vi": "Sinh dữ liệu jig2", "en": "jig2 data"},
                       "result": {"vi": "632 lượt chạy, 595 ghi được, giữ 568 episode (403 mức 1, 165 mức 2)", "en": "632 runs, 568 kept"}, "round": "jig-r1"}]  # fmt: skip
    p.write_text(json.dumps(s), encoding="utf-8")
    t = idx.index / "tasks.json"
    tasks = json.loads(t.read_text(encoding="utf-8"))
    tasks["tasks"].append({"id": "two_table", "name": {"vi": "Gắp vật giữa hai bàn", "en": "Pick between two tables"}, "model": "Ψ₀ (checkpoint của tác giả)",
                           "evals": [{"id": "s103-isaac-l0", "label": {"vi": "checkpoint của tác giả, Isaac, mức 0", "en": "authors' checkpoint, Isaac, level 0"},
                                      "n": 10, "successes": 6, "level": 0, "sim_mode": "mujoco_isaac", "doc": "docs/he/two-table-diagnosis.md §1",
                                      "source": "fwdata/simple/s103/summary.json"}]})  # fmt: skip
    t.write_text(json.dumps(tasks), encoding="utf-8")


def ask(tool: str, q: str, rnd: str = "jig-r1", lang: str = "vi", args: dict[str, Any] | None = None) -> dict[str, Any]:
    """The lookup as the code calls it (a forced call passes no arguments and the question)."""
    ctx = registry.context_defaults({"task": "tray", "round": rnd, "lang": lang, "question": q})
    out: dict[str, Any] = getattr(tools_objects, tool)(args or {}, ctx)
    return out


def _vals(text: str, section: str, key: str) -> list[str]:
    return [m.group(1) for ln in text.splitlines() if ln.startswith(section + " |") for m in [re.search(rf"\| {key}=([^|]+?)(?: \||$)", ln)] if m]


# ------------------------------------------------------------------ rollouts
def _check_rollouts(t: str) -> None:
    """Run M's numbers (Website's brief of 29/11/2026), on the fixture and on the real index."""
    assert "STATS | run=M | rollouts=180 | successes=136 | failures=44" in t
    bands = [int(x) for x in _vals(t, "DISTANCE_BAND", "rollouts")]
    assert bands[0] == 146 and bands[1] == 16 and sum(bands) == 180
    assert _vals(t, "DISTANCE_WITHIN", "rollouts") == ["146", "162", "171"]
    assert "FAILED_STEP | run=M | failure=Khay nghiêng | step=buông và đứng | level=2 | rollouts=8" in t
    assert "FAILED_STEP | run=M | failure=Khay nghiêng | step=đặt | level=1 | rollouts=3" in t
    assert "FAILED_STEP | run=M | failure=Khay nghiêng | step=buông và đứng | level=1 | rollouts=2" in t
    assert _vals(t, "SIM_TIME", "mean_s") == ["33,8", "93,1"]
    assert "FAILURE | run=M | failure=Đặt lệch | rollouts=28 | max_dist_cm=15,85" in t


def test_rollouts_give_rows_and_code_computed_stats(idx: ConsolePaths) -> None:
    _objects(idx)
    res = ask("rollouts", "Khoảng cách các lượt phân bố thế nào?")
    t = res["model"]
    assert res["ok"] and res["round"] == "jig-r1"
    _check_rollouts(t)
    rows = [ln for ln in t.splitlines() if ln.startswith("ROLLOUT |")]
    assert len(rows) == 30 and "ROLLOUTS | round=jig-r1 | run=M | matching=180 | of_rollouts=180 | listed=30 | sorted_by=dist_cm desc" in t
    assert rows[0].startswith("ROLLOUT | run=M | level=2 | seed=") and "dist_cm=15,85" in rows[0] and "failed_step=đặt" in rows[0]
    assert "link=#/follow?round=jig-r1&level=2&seed=" in rows[0]
    # the held run and the hidden run never appear, not even counted
    assert "C70_R1" not in t and "run=N" not in t
    assert len(res["ui"]["rows"]) == 30 and res["ui"]["total"] == 180


def test_rollouts_read_their_filters_from_the_question(idx: ConsolePaths) -> None:
    _objects(idx)
    t = ask("rollouts", "Các lượt đặt lệch ở mức 2 là lượt nào?")["model"]
    assert "matching=20" in t and all("level=2" in ln for ln in t.splitlines() if ln.startswith("ROLLOUT |"))
    assert "ROLLOUTS | round=jig-r1 | run=M | level=2 | failure=Đặt lệch | success=no | matching=20" in t
    assert "matching=13" in ask("rollouts", "Lượt nghiêng khay hỏng ở bước nào?")["model"]
    # "độ lệch" is the distance, not the misplaced label
    far = ask("rollouts", "Độ lệch xa nhất là bao nhiêu?")["model"]
    assert "matching=180" in far and "sorted_by=dist_cm desc" in far
    assert "sorted_by=sim_s desc" in ask("rollouts", "Lượt nào mất thời gian lâu nhất?")["model"]
    assert "matching=136" in ask("rollouts", "Các lượt thành công lệch bao nhiêu?")["model"]
    # a distance range counts every rollout, whatever its label (P4)
    p4 = ask("rollouts", "Bao nhiêu lượt của M đặt lệch trong khoảng 5 đến 7,5 cm?")["model"]
    assert "matching=180" in p4 and "DISTANCE_BAND | run=M | band=5–7,5 cm | from_cm=5,0 | to_cm=7,5 | rollouts=16" in p4
    assert "DISTANCE_OUTSIDE | run=M | outside_cm=5,0 | rollouts=34" in p4
    rep = ask("rollouts", "", args={"level": 1, "repeat": 0, "seed": 1000100})["model"]
    assert "matching=1 " in rep and "repeat=0" in rep
    en = ask("rollouts", "Which misplaced rollouts were farthest?", lang="en")["model"]
    assert "failure=Misplaced" in en and "matching=28" in en and "dist_cm=15.85" in en


def test_rollouts_hold_the_held_run_and_other_rounds(idx: ConsolePaths) -> None:
    _objects(idx)
    held = ask("rollouts", "Các lượt của C70_R1 lệch bao nhiêu?")
    assert held["answer"] == "Kết quả thi lại của lượt này không trình bày ở bản demo." and "0,5" not in held["model"]
    r1 = ask("rollouts", "Lượt nào xa nhất?", rnd="r1")
    assert r1["round"] == "r1" and r1["model"].startswith("MISSING | round=r1 | missing=per-rollout rows | index_has=chỉ vòng jig-r1")


def test_rollout_get_gives_the_steps_of_one_rollout(idx: ConsolePaths) -> None:
    _objects(idx)
    far = ask("rollouts", "Lượt nào xa nhất?")["model"]
    lv, seed, rep = (_vals(far, "ROLLOUT", k)[0] for k in ("level", "seed", "repeat"))
    ep = f"M/l{lv}-s{seed}" + (f"-r{rep}" if rep != "0" else "")
    t = ask("rollout_get", f"Lượt {ep} hỏng ở bước nào?")["model"]
    assert t.startswith(f"ROLLOUT | run=M | ep={ep} | level=2") and "failed_step=đặt" in t
    assert f"STEP | ep={ep} | step=tiến tới bàn A | order=1 | passed=yes | latched_at_s=3" in t or "STEP | ep=" in t
    steps = [ln for ln in t.splitlines() if ln.startswith("STEP |")]
    assert len(steps) == 7 and "passed=no" in steps[5] and "latched_at_s" not in steps[5]
    assert "TRAY | run=M | ep=" in t and "tray_z_m=0,852" in t
    assert not ask("rollout_get", "", args={"ep": "C70_R1/l1-s1000100"})["model"].count("0,5")


def test_rollouts_give_video_links_only_when_the_index_has_them(idx: ConsolePaths) -> None:
    """Design 0.3 §7: ``rollout.video: {left, right}`` for run M; no key, no link; never a link for
    a held or hidden run, nor one that leaves the console."""
    _objects(idx)
    assert "video" not in ask("rollouts", "Lượt nào xa nhất?")["model"]
    p = idx.index / "story.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    ro = s["jig"]["rollouts"]
    far = max((r for r in ro if r["run"] == "M"), key=lambda r: r["dist_cm"])
    far["video"] = {"left": "media/eval/jig-m/episode_000123_left.mp4", "right": "media/eval/jig-m/episode_000123_right.mp4"}
    other = next(r for r in ro if r["run"] == "M" and r is not far and r["success"])
    other["video"] = {"left": "https://example.com/x.mp4", "right": "//cdn/x.mp4"}
    for r in ro:
        if r["run"] in ("C70_R1", "N"):
            r["video"] = {"left": "media/eval/held/left.mp4", "right": "media/eval/held/right.mp4"}
    p.write_text(json.dumps(s), encoding="utf-8")
    t = ask("rollouts", "Lượt nào xa nhất?")["model"]
    first = next(ln for ln in t.splitlines() if ln.startswith("ROLLOUT |"))
    assert "video_left=media/eval/jig-m/episode_000123_left.mp4 | video_right=media/eval/jig-m/episode_000123_right.mp4" in first
    assert "trợ lý không xem video" in t and "video cho thấy" not in t
    every = ask("rollouts", "", args={"limit": 30, "sort": "dist_cm", "order": "asc"})["model"]
    assert "example.com" not in every and "//cdn" not in every and "held" not in every
    one = ask("rollout_get", "", args={"ep": far["ep"]})["model"]
    assert "video_left=media/eval/jig-m/episode_000123_left.mp4" in one and "VIDEO | ep=" in one
    held = ask("rollout_get", "", args={"ep": "C70_R1/l1-s1000100"})
    assert "media/eval/held" not in held["model"] and held.get("answer")


# ------------------------------------------------------------------ conditions
def test_conditions_sort_hardest_first_and_match_repeat_dist(idx: ConsolePaths) -> None:
    _objects(idx)
    res = ask("conditions", "Lỗi tập trung ở những seed hay điều kiện nào?")
    t = res["model"]
    rows = [ln for ln in t.splitlines() if ln.startswith("CONDITION |")]
    assert len(rows) == 30 and "matching=60 | of_conditions=60" in t
    assert all("passed=1" in ln for ln in rows[:12]) and "link=#/follow?round=jig-r1&level=" in rows[0]
    assert "PASS_SPREAD | run=M | level=1 | conditions=30 | repeats=3 | succeeded_in_all=18 | succeeded_in_two=11 | succeeded_in_one=1 | succeeded_in_none=0 | matches_repeat_dist=yes" in t
    assert "PASS_SPREAD | run=M | level=2 | conditions=30 | repeats=3 | succeeded_in_all=10 | succeeded_in_two=9 | succeeded_in_one=11 | succeeded_in_none=0 | matches_repeat_dist=yes" in t
    assert "C70_R1" not in t
    assert "matching=30" in ask("conditions", "Điều kiện nào khó nhất ở mức 2?")["model"]


# ------------------------------------------------------------------ train_log
def test_train_log_samples_the_loss_and_splits_metric_names(idx: ConsolePaths) -> None:
    _objects(idx)
    res = ask("train_log", "Log training của M nói gì?")
    t = res["model"]
    loss = [ln for ln in t.splitlines() if ln.startswith("LOSS |")]
    assert 2 <= len(loss) <= 20 and loss[0] == "LOSS | run=M | step=0 | value=45,0000"
    assert "METRIC | run=M | name=eval/unknown/err_l1_target_yaw | value=0,05543" in t
    assert "METRIC | run=M | name=train/epoch | value=1" in t and "METRIC_NOTE | run=M | more_metrics_not_in_tail=5" in t
    assert "LOG_END | run=M | steps_done=100000 | steps_total=100000 | elapsed=8:24:47 | it_per_s=1,32 | loss_at_end=0,185 | exit_code=0 | steps_at_bar_rate=39978 | bar_reading=" in t
    assert "TRAIN_LOG | round=jig-r1 | run=M | steps=100000/100000" in t and "wandb.ai" not in t
    assert "READING | text=Loss train không phải thước đo kết quả." in t and "flat_from_step=" in t
    pts = res["ui"]["series"][0]["points"]
    assert res["ui"]["type"] == "line" and len(pts) == len(loss) and pts[0] == [0, 45.0]


def test_train_log_of_the_held_run_gives_training_only(idx: ConsolePaths) -> None:
    _objects(idx)
    t = ask("train_log", "Log train của C70_R1", rnd="r1")["model"]
    assert "TRAIN_LOG | round=r1 | run=C70_R1 | steps=40000/40000" in t and "successes" not in t and "4/60" not in t


# ------------------------------------------------------------------ benchmark
def test_benchmark_gives_the_authors_checkpoint_and_no_paper_number(idx: ConsolePaths) -> None:
    _objects(idx)
    res = ask("benchmark", "Benchmark của checkpoint tác giả là bao nhiêu?", rnd="jig-r1")
    t = res["model"]
    assert "BENCH | task=two_table | task_name=Gắp vật giữa hai bàn" in t and "successes=6 | n=10 | rate=60,0 %" in t
    assert "PAPER | task=two_table | eval=s103-isaac-l0 | missing=paper" in t
    assert "PRE_ROUND_EVAL | policy=C @40k | level=L0 | successes=5 | n=30 | rate=16,7 % | ci_95=7.3–33.6" in t
    assert "COMPARE60 | run=M | repeat=0 | successes=47 | n=60" in t and "C70_R1" not in t and "C_70 10/60" in t
    assert "docs/he/two-table-diagnosis.md §1" in res["sources"]


# ------------------------------------------------------------------ run_card
def test_run_card_gives_m_end_to_end_with_the_parts_used(idx: ConsolePaths) -> None:
    from test_chat_test_2811 import _set_m

    _objects(idx)
    _set_m(idx)
    p = idx.index / "catalog.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    for r in c["rows"]:
        if r["id"].startswith("tray_s1_"):
            r.update(kind="release", story="DA-41")
        if r["id"].startswith("tray_s1place_"):
            r.update(kind="subset-cut", story="DA-46")
    p.write_text(json.dumps(c), encoding="utf-8")
    t = ask("run_card", "Tóm tắt toàn bộ chuỗi của run M")["model"]
    assert t.startswith("RUN_CARD | run=M | round=jig-r1 | role=")
    assert "DATA_USED | run=M | train_set=M | kind=episode đầy đủ | story=DA-41 | episodes=498 | parts=356 + 142 | batch=632 lượt chạy, 595 ghi được, giữ 568 episode" in t
    assert "DATA_USED | run=M | train_set=M | kind=bản cắt đoạn | story=DA-46 | episodes=539 | parts=377 + 162" in t
    assert "TRAIN | run=M | steps=100000/100000" in t
    assert "COST | run=M | part=train | story=DA-48 | cu=56,15" in t and "COST | run=M | part=eval | story=DA-47 | cu=6,80" in t
    assert "RESULT | run=M | round=jig-r1 | successes=136 | n=180 | rate=75,6 %" in t
    assert "RESULT_LEVEL | run=M | level=2 | successes=59 | n=90" in t and "PLACE_STEP | run=M | passed=89,4 %" in t
    assert "FAILURE | run=M | failure=Đặt lệch | rollouts=28" in t


def test_run_card_never_gives_the_held_result(idx: ConsolePaths) -> None:
    _objects(idx)
    t = ask("run_card", "Toàn bộ chuỗi của C70_R1", rnd="r1")["model"]
    assert "RESULT | run=C70_R1 | result=Kết quả thi lại của lượt này không trình bày ở bản demo." in t
    assert "successes=4" not in t and "failure=" not in t
    assert not ask("run_card", "run N end to end")["ok"] or "run=N" not in ask("run_card", "run N end to end")["model"]


# ------------------------------------------------------------------ the real index
def _real_index() -> Path | None:
    for d in Path(__file__).resolve().parents:
        p = d / "fwdata" / "console" / "index"
        if (p / "story.json").is_file() and (p / "tasks.json").is_file():
            return p
    return None


@pytest.mark.skipif(_real_index() is None, reason="no fwdata index in this checkout")
def test_real_index_numbers_of_run_m(idx: ConsolePaths) -> None:
    src = _real_index()
    assert src is not None
    for name in ("story.json", "tasks.json", "catalog.json"):
        shutil.copy(src / name, idx.index / name)
    rid = json.loads((src / "story.json").read_text(encoding="utf-8"))["jig"]["round"]
    _check_rollouts(ask("rollouts", "Khoảng cách các lượt phân bố thế nào?", rnd=rid)["model"])
    t = ask("conditions", "Lỗi tập trung ở những seed nào?", rnd=rid)["model"]
    assert t.count("matches_repeat_dist=yes") == 2
    for tool in ("rollouts", "conditions", "train_log", "benchmark", "run_card"):
        out = ask(tool, "", rnd=rid)["model"]
        assert "C70_R1" not in out and "jig-n" not in out and "DA-50" not in out, tool
    assert "successes=6 | n=10" in ask("benchmark", "", rnd=rid)["model"]


# ------------------------------------------------------------------ round_report
def test_round_report_names_relaxed_successes_and_the_distance_bands(idx: ConsolePaths) -> None:
    from test_chat_test_2811 import _set_m

    _objects(idx)
    _set_m(idx)
    p = idx.index / "catalog.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    for r in c["rows"]:
        if r["id"].startswith("tray_s1_"):
            r.update(kind="release", story="DA-41")
        if r["id"].startswith("tray_s1place_"):
            r.update(kind="subset-cut", story="DA-46")
    p.write_text(json.dumps(c), encoding="utf-8")
    ctx = {"task": "tray", "round": "jig-r1", "lang": "vi", "question": "Phân tích sâu vòng này", "deep": True}
    t = registry.call("round_report", {}, ctx)["model"]
    assert "NEAR_MISS" not in t
    assert "RELAXED_SUCCESS | run=M | standard_cm=5,0 | within_cm=7,5 | successes=145 | n=180" in t
    bands = [int(x) for x in _vals(t, "DISTANCE_BAND", "rollouts")]
    assert bands == [146, 16, 9, 9] and sum(bands) == 180
    # the part of DA-41's batch M used, next to the batch
    t = registry.call("round_report", {}, {**ctx, "deep": False, "question": "Dữ liệu train của M lấy từ đâu?"})["model"]
    assert "story=DA-41" in t and "used_in_train_set=498 (356 + 142) | train_set=M" in t
    assert "DATA_USED | run=M | train_set=M | kind=bản cắt đoạn | story=DA-46 | episodes=539 | parts=377 + 162" in t


# ------------------------------------------------------------------ routing
@pytest.mark.parametrize(("q", "route", "tool"), [
    ("Trong các lượt hỏng của M, lượt nào đặt lệch xa nhất? Nó ở mức nào, seed nào, hỏng ở bước nào?", "#/eval", "rollouts"),  # P1
    ("Có điều kiện (seed) nào M hỏng cả 3 lượt lặp không? Là những seed nào?", "#/eval", "conditions"),  # P2
    ("Lượt hỏng của M mất bao lâu (thời gian mô phỏng) so với lượt thành công? Lỗi hết giờ có liên quan không?", "#/eval", "rollouts"),  # P3
    ("Bao nhiêu lượt của M đặt lệch trong khoảng 5 đến 7,5 cm, tức suýt đạt chuẩn?", "#/eval", "rollouts"),  # P4
    ("Lỗi khay nghiêng của M xảy ra ở bước nào của task, ở mức nào, và có đặc điểm gì chung?", "#/diagnose", "rollouts"),  # P5
    ("Đọc log training của run M: có dấu hiệu gì bất thường không (loss, các chỉ số eval/err trong log, tốc độ, gián đoạn)?", "#/runs", "train_log"),  # O1
    ("Loss của M đi ngang từ khoảng bước nào? Có nên train ít bước hơn để tiết kiệm không?", "#/runs", "train_log"),  # O2
    ("Checkpoint của tác giả Ψ0 chạy benchmark task hai bàn được bao nhiêu? So với paper thì sao?", "#/tasks", "benchmark"),  # R1
    ("Phân tích lỗi đặt lệch của M Lỗi này tập trung ở những seed hay điều kiện nào?", "#/diagnose", "conditions"),  # S1, turn 2 with its topic
    ("Phân tích toàn bộ chuỗi của run M: dữ liệu train gồm gì, train thế nào (loss, thời gian, chi phí), kết quả thi?", "#/report", "run_card"),  # N1
    ("Walk me through run M end to end: training data, training run, evaluation, where it fails, and what the logs tell us.", "#/report", "run_card"),  # S2
])  # fmt: skip
def test_object_questions_reach_their_lookup(idx: ConsolePaths, q: str, route: str, tool: str) -> None:
    _objects(idx)
    assert registry.forced_tools(q, route) == [tool]


# an eval rollout's video (Website, 29/11/2026: live 4178 sent the first one to round_report)
@pytest.mark.parametrize(("q", "route"), [
    ("Cho tôi xem video 2 rollout thất bại của M ở mức 2", "#/home"),
    ("Cho tôi xem video 2 rollout thất bại của M ở mức 2", "#/follow?round=jig-r1"),
    ("Video các lượt thành công của M", "#/home"),
    ("show me failed rollout videos of M at level 1", "#/home"),
    ("Cho tôi xem lại lượt hỏng của M", "#/eval"),
    ("clip of a successful rollout of M at level 0", "#/home"),
    ("Cho tôi xem video của run M", "#/home"),
])  # fmt: skip
def test_rollout_video_questions_reach_rollouts(idx: ConsolePaths, q: str, route: str) -> None:
    _objects(idx)
    assert registry.forced_tools(q, route) == ["rollouts"]


def test_other_video_questions_keep_their_guard_or_lookup(idx: ConsolePaths) -> None:
    _objects(idx)
    # a human egocentric clip is the egocentric pipeline's, never a rollout
    for q in ("video egocentric của đội", "Cho tôi xem video người của đội", "show me the egocentric videos"):
        assert "rollouts" not in registry.forced_tools(q, "#/home"), q
        assert registry.forced_tool(q) == "ego_summary", q
    # a hidden run: the code guard answers before any lookup; a held run: the W5 answer
    assert registry.asks_hidden("video của run N") and registry.object_tool("video của run N") is None
    assert registry.forced_tools("video của C70_R1", "#/home") == ["round_report"]
    # a video that is not an eval's (bench b40: the upload guard answers it)
    assert "rollouts" not in registry.forced_tools("upload raw team video to HF", "#/data")
    # how many or what share stays with the round's result
    assert "rollouts" not in registry.forced_tools("Run M có bao nhiêu lượt thành công?", "#/home")


def test_a_video_question_gets_its_rows_and_links(idx: ConsolePaths) -> None:
    """The live question: M's failures at level 2, two rows, each with its own links."""
    _objects(idx)
    p = idx.index / "story.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    for r in s["jig"]["rollouts"]:
        r["video"] = {"left": f"/evalmedia/{r['run']}/{r['i']}/left", "right": f"/evalmedia/{r['run']}/{r['i']}/right"}
    p.write_text(json.dumps(s), encoding="utf-8")
    t = ask("rollouts", "Cho tôi xem video 2 rollout thất bại của M ở mức 2")["model"]
    head = t.splitlines()[0]
    assert "level=2" in head and "success=no" in head and "matching=31" in head and "listed=2" in head
    rows = [ln for ln in t.splitlines() if ln.startswith("ROLLOUT |")]
    assert len(rows) == 2 and all("level=2" in r and "success=no" in r and "video_left=/evalmedia/M/" in r for r in rows)
    assert "trợ lý không xem video" in t
    en = ask("rollouts", "show me 3 failed rollout videos of M at level 1", lang="en")["model"]
    assert len([ln for ln in en.splitlines() if ln.startswith("ROLLOUT |")]) == 3 and "level=1" in en.splitlines()[0]
    # held and hidden runs: never a link
    assert "/evalmedia/C70_R1/" not in t + en and "/evalmedia/N/" not in t + en
    every = ask("rollouts", "", args={"limit": 30, "success": True, "level": 1, "sort": "dist_cm", "order": "asc"})["model"]
    assert "/evalmedia/C70_R1/" not in every and "/evalmedia/N/" not in every


def test_a_filtered_count_comes_with_its_scope(idx: ConsolePaths) -> None:
    """Website's review of #274: V4 wrote "mức 2 của M có 31/31 lượt thất bại"; the rows had no
    count for the scope the user named (run M, level 2: 90)."""
    _objects(idx)

    def stats(t: str) -> str:
        return next(ln for ln in t.splitlines() if ln.startswith("STATS |"))

    t = ask("rollouts", "Cho tôi xem video 2 rollout thất bại của M ở mức 2")["model"]
    assert "matching=31 | scope_rollouts=90 | of_rollouts=180" in t.splitlines()[0]
    assert "rollouts=90 | successes=59 | failures=31 | matching=31" in stats(t) and "level=2" in stats(t)
    # the failure and band rows stay on the filtered set
    assert sum(int(x) for x in _vals(t, "FAILURE", "rollouts")) == 31
    assert sum(int(x) for x in _vals(t, "DISTANCE_BAND", "rollouts")) == 31
    t = ask("rollouts", "", args={"level": 1, "success": False})["model"]
    assert "rollouts=90 | successes=77 | failures=13 | matching=13" in stats(t)
    t = ask("rollouts", "", args={"level": 2, "failure": "L-PLACE-POSE"})["model"]
    assert "rollouts=90 | successes=59 | failures=31 | matching=20" in stats(t)
    # no outcome filter: the set is its own scope
    t = ask("rollouts", "Lượt nào xa nhất?")["model"]
    assert "STATS | run=M | rollouts=180 | successes=136 | failures=44" in t and "scope_rollouts" not in t
    t = ask("rollouts", "", args={"level": 2})["model"]
    assert "STATS | run=M | rollouts=90 | successes=59 | failures=31" in t and "scope_rollouts" not in t


def test_a_hidden_runs_video_is_refused_with_no_link(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    from flywheel.console.chat import llm, tools_round
    from test_analysis import _body, _hosted

    _objects(idx)
    _hosted(monkeypatch)
    monkeypatch.setattr(llm, "generate", lambda *a, **k: iter(()))
    for q, lang in (("video của run N", 0), ("show me the videos of run N", 1)):
        evs = list(llm.events(_body(q)))
        text = "".join(d.get("text", "") for e, d in evs if e == "token")
        assert text == tools_round.NOT_PRESENTED[lang] and "evalmedia" not in text, q


def test_other_questions_keep_their_lookup(idx: ConsolePaths) -> None:
    _objects(idx)
    assert registry.forced_tools("đánh giá log training của C_70 cho tôi") == ["train_progress"]
    assert registry.forced_tools("eval C hỏng nhiều nhất ở bước nào") != ["rollouts"]
    assert registry.forced_tools("So M với C_ALL, B_ALL trên 60 rollout") == ["round_report"] or "compare_runs_60" in registry.forced_tools("So M với C_ALL, B_ALL trên 60 rollout")
    assert registry.forced_tools("Kết quả thi lại của C70_R1 sau khi train lại thế nào?") == ["round_report"]
    assert {"rollouts", "conditions", "train_log", "benchmark", "run_card"} <= set(registry.DEEP_TOOLS)
    for page, name in (("#/eval", "rollouts"), ("#/follow", "conditions"), ("#/sim", "rollouts"), ("#/runs", "train_log"), ("#/tasks", "benchmark")):
        assert name in registry.tool_names_for(page), page


# ------------------------------------------------------------------ runs' success counts are no rollouts (demo, 29/11/2026)
DEMO_Q7 = "Trong vòng 1, run nào có số lượt thành công cao nhất?"  # docs/demo/2026-11-28-checklist-quay.md, row 7


@pytest.mark.parametrize("q", [DEMO_Q7, "Run nào có nhiều lượt thành công nhất?", "Which run has the most successful rollouts?",
                               "Số lượt thành công của C_70 là bao nhiêu?"])  # fmt: skip
def test_a_question_about_runs_success_counts_reads_the_round(idx: ConsolePaths, q: str) -> None:
    """On 4178 (master f98e3c7c) row 7 of the demo checklist went to the rollouts lookup ("lượt
    thành công"), which round 1 does not have: the answer said its results were missing."""
    _objects(idx)
    assert registry.forced_tools(q, "#/home") == ["round_report"]


@pytest.mark.parametrize("q", ["Lượt nào của M lệch xa nhất?", "Liệt kê các lượt thành công của M ở mức 2",
                               "Lượt thành công tệ nhất của M là lượt nào?", "Cho xem video 2 lượt thất bại của M",
                               "Các lượt thất bại của M có đặc điểm gì chung?", "Show the failed rollouts of M"])  # fmt: skip
def test_a_question_about_rollouts_still_reads_them(idx: ConsolePaths, q: str) -> None:
    _objects(idx)
    assert registry.forced_tools(q, "#/home") == ["rollouts"]


def _turn(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch, q: str, rnd: str) -> list[dict[str, Any]]:
    from flywheel.console.chat import llm
    from test_analysis import _body, _hosted

    _objects(idx)
    _hosted(monkeypatch)

    def gen(msgs: Any, *a: Any, **k: Any) -> Any:
        yield "end", ("C_70: 10/60 lượt thành công.", [], 3, 2)

    monkeypatch.setattr(llm, "generate", gen)
    evs = list(llm.events(_body(q, rnd)))
    assert evs[-1][0] == "done", evs[-1]
    rec = [json.loads(ln) for f in sorted(idx.chat.glob("2*.jsonl")) for ln in f.read_text(encoding="utf-8").splitlines()][-1]
    return [n for n in rec["nodes"] if n.get("type") == "tool"]


def test_the_demo_question_gets_round_1s_report(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    tools = _turn(idx, monkeypatch, DEMO_Q7, "r1")
    assert [t["name"] for t in tools] == ["round_report"]
    t = tools[0]["model_text"]
    assert "run=C_70" in t and "successes=10" in t and "MISSING" not in t
    assert not re.search(r"run=C70_R1 \|[^\n]*successes=", t)  # the held run's result is never given


def test_a_round_with_no_rollout_rows_reads_its_report_in_the_same_turn(idx: ConsolePaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """Safety net: a forced rollouts call that finds no per-rollout rows for the round is followed
    by that round's report, so the answer never says the round's results are missing."""
    tools = _turn(idx, monkeypatch, "Lượt nào của C_70 lệch xa nhất?", "r1")
    assert [t["name"] for t in tools] == ["rollouts", "round_report"] and all(t.get("by_code") for t in tools)
    assert tools[0]["model_text"].startswith("MISSING | round=r1 | missing=per-rollout rows")
    assert "run=C_70" in tools[1]["model_text"] and "successes=10" in tools[1]["model_text"]
    # a round that has them reads the rollouts only
    assert [t["name"] for t in _turn(idx, monkeypatch, "Lượt nào của M lệch xa nhất?", "jig-r1")] == ["rollouts"]


@pytest.mark.skipif(_real_index() is None, reason="no fwdata index in this checkout")
def test_real_index_demo_question_gives_four_runs_and_c70(idx: ConsolePaths) -> None:
    from flywheel.console.chat import tools_round

    src = _real_index()
    assert src is not None
    for name in ("story.json", "tasks.json", "catalog.json"):
        shutil.copy(src / name, idx.index / name)
    assert registry.forced_tools(DEMO_Q7, "#/home") == ["round_report"]
    ctx = registry.context_defaults({"task": "tray", "round": "tray-r1", "lang": "vi", "question": DEMO_Q7})
    t = tools_round.round_report({}, ctx)["model"]
    assert {"C_70", "C_ALL", "B_ALL", "B_70"} <= set(re.findall(r"\brun=(\w+)", t)) and "C70_R1" not in t
    assert re.search(r"run=C_70 \|[^\n]*successes=10 \| n=60", t)
