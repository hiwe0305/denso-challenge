"""Eval videos of run M (design 2026-11-29 §7, V1): ``rollout.video`` from ``videos.json``.

Only a run whose seed entry has ``videos`` gets them; a withheld run may never declare one; a
manifest row joins a rollout on (level, seed, repeat) only with the same outcome.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from flywheel.console.index import hidden, jig, story, tasks
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import withhold

STEPS = ("approach_a", "grasp", "lift", "carry", "reach_b", "place", "release_stand")
VIDEOS = "tray/eval/jig-m-100000-r3/videos.json"
# (level, seed, repeat, success): 2 conditions x 3 repeats
ROLL = [(lv, seed, rep, (seed + rep) % 2 == 0)
        for lv, seed in ((1, 1000100), (2, 1000103)) for rep in range(3)]  # fmt: skip


def _round(fw: ConsolePaths) -> tasks.Round:
    return tasks.load(fw).round("tray-jig-r1")


def _outcome(fw: ConsolePaths, run: str = "M") -> None:
    folder = fw.fw_root / f"tray/outcomes/jig-{run.lower()}-100000-r3"
    folder.mkdir(parents=True, exist_ok=True)
    scores, outs = [], []
    for lv, seed, rep, ok in ROLL:
        ep = f"{run}/l{lv}-s{seed}" + (f"-r{rep}" if rep else "")
        scores.append({"episode_id": ep, "success": ok, "level": lv,
                       "step_status": ["pass"] * 7 if ok else ["pass"] * 6 + ["fail"],
                       "failure_kind": None if ok else "L-PLACE-POSE",
                       "scorer_version": "simple-tray@2"})  # fmt: skip
        outs.append({"episode_id": ep, "seed": seed, "level": lv, "repeat": rep})
    (folder / "scores.jsonl").write_text("\n".join(json.dumps(r) for r in scores))
    (folder / "outcomes.jsonl").write_text("\n".join(json.dumps(r) for r in outs))


def _manifest_rows() -> list[dict[str, Any]]:
    rows = []
    for i, (lv, seed, rep, ok) in enumerate(ROLL):
        chunk = f"l{lv}-000" + (f".r{rep}" if rep else "")
        tail = "success" if ok else "failed"
        base = f"{chunk}/attempt-0/data/evals/x/dr-level-{lv}/episode_{i}"
        rows.append({"i": i, "ep": f"M/l{lv}-s{seed}", "level": lv, "seed": seed, "repeat": rep,
                     "success": ok, "failure": None if ok else "L-PLACE-POSE",
                     "left": f"{base}/head_stereo_left_{tail}.mp4",
                     "right": f"{base}/head_stereo_right_{tail}.mp4", "bytes": 10})  # fmt: skip
    return rows


def _videos(fw: ConsolePaths, rows: list[dict[str, Any]] | None = None) -> None:
    f = fw.fw_root / VIDEOS
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(_manifest_rows() if rows is None else rows))


def _block(fw: ConsolePaths, rnd: tasks.Round | None = None) -> dict[str, Any]:
    return jig.build(fw.fw_root, rnd or _round(fw), [], [], {}, STEPS, [])


def test_seed_gives_videos_to_run_m_only(fw: ConsolePaths) -> None:
    man = tasks.load(fw)
    with_videos = [(r.id, x.id) for r in man.rounds for x in r.runs if x.videos]
    assert with_videos == [("tray-jig-r1", "M")]
    assert _round(fw).runs[0].videos == VIDEOS


def test_every_m_rollout_gets_its_video(fw: ConsolePaths) -> None:
    _outcome(fw)
    _videos(fw)
    block = _block(fw)
    got = [(r["level"], r["seed"], r["repeat"], r["video"]) for r in block["rollouts"]]
    assert got == [
        (lv, seed, rep, {"left": f"/evalmedia/M/{i}/left", "right": f"/evalmedia/M/{i}/right"})
        for i, (lv, seed, rep, _) in enumerate(ROLL)
    ]
    trials = [tr for c in block["conditions"] for tr in c["trials"]]
    assert all("video" in tr for tr in trials) and len(trials) == len(ROLL)
    row = block["outcomes"][0]
    assert row["videos"] == {"source": f"fwdata/{VIDEOS}", "rows": 6, "matched": 6}


def test_no_manifest_adds_nothing(fw: ConsolePaths) -> None:
    _outcome(fw)
    block = _block(fw)
    assert block["rollouts"] and not any("video" in r for r in block["rollouts"])
    assert not any("video" in tr for c in block["conditions"] for tr in c["trials"])
    assert block["outcomes"][0]["videos"]["matched"] == 0


def test_a_row_with_another_outcome_or_twice_is_not_used(fw: ConsolePaths) -> None:
    _outcome(fw)
    rows = _manifest_rows()
    rows[0]["success"] = not rows[0]["success"]  # the video of another rollout
    rows.append({**rows[1], "i": 99})  # (level, seed, repeat) of row 1 named twice
    _videos(fw, rows)
    vids = {(r["level"], r["seed"], r["repeat"]): r.get("video") for r in _block(fw)["rollouts"]}
    assert vids[ROLL[0][:3]] is None and vids[ROLL[1][:3]] is None
    assert vids[ROLL[2][:3]] == {"left": "/evalmedia/M/2/left", "right": "/evalmedia/M/2/right"}


def test_a_withheld_run_cannot_declare_videos(fw: ConsolePaths) -> None:
    raw = copy.deepcopy(_round(fw).raw)
    raw["runs"][1]["videos"] = "tray/eval/jig-n-100000-r3/videos.json"  # run N, withhold_runs
    with pytest.raises(tasks.ManifestError, match="withheld"):
        tasks._round(raw, 0)
    raw = copy.deepcopy(_round(fw).raw)
    raw.pop("withhold_runs")
    raw["withhold_eval"] = ["M"]
    with pytest.raises(tasks.ManifestError, match="withheld"):
        tasks._round(raw, 0)
    pair = next(r for r in tasks.load(fw).rounds if "C70_R1" in r.withhold_eval)
    raw = copy.deepcopy(pair.raw)
    next(x for x in raw["runs"] if x["id"] == "C70_R1")["videos"] = VIDEOS
    with pytest.raises(tasks.ManifestError, match="withheld"):
        tasks._round(raw, 0)


def test_hidden_and_held_filters_drop_the_videos_with_the_rollouts(fw: ConsolePaths) -> None:
    _outcome(fw)
    _videos(fw)
    doc = {"jig": _block(fw)}
    assert "/evalmedia/M/" in json.dumps(doc)
    held = withhold.story(doc, {"M"})
    assert "/evalmedia/" not in json.dumps(held)
    hide = hidden.Hidden(ids=frozenset({"M"}))
    assert "/evalmedia/" not in json.dumps(hidden.story(doc, hide))


def test_story_json_carries_the_videos(fw: ConsolePaths, tmp_path: Path) -> None:
    _outcome(fw)
    _videos(fw)
    out = tmp_path / "out"
    story.build(fw, out)
    j = json.loads((out / "story.json").read_text())["jig"]
    assert sum(1 for r in j["rollouts"] if r.get("video")) == len(ROLL)
    assert {r["run"] for r in j["rollouts"]} == {"M"}
