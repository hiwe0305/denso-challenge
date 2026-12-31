"""DA-59 task 5: the six conditions, the files of a run, and what a run never touches."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from ego_data import make_videos
from flywheel.data.annotate.deid.gate import DeidBlocked
from flywheel.data.ingest.egocentric import api
from flywheel.data.ingest.egocentric.config import EgoConfig
from flywheel.data.ingest.egocentric.episodes import SEGMENTS, bundle_dir
from flywheel.data.ingest.egocentric.steps.ask import Asked
from flywheel.data.ingest.egocentric.steps.clips import WorkClips, open_work
from flywheel.data.ingest.egocentric.steps.config import Mode, StepsConfig, load_steps_config
from flywheel.data.ingest.egocentric.steps.route import (
    STEP_LABELS,
    STEP_REVIEW,
    STEPS,
    Step,
    failed_conditions,
    read_steps,
)
from flywheel.data.ingest.egocentric.steps.run import (
    Tuning,
    checks_before_labels,
    label_work,
    tuning_for,
)
from flywheel.data.ingest.egocentric.steps.sheet import SheetClip, SheetStep
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel, load_vocab
from flywheel.data.ingest.egocentric.video_source import register_videos

ROOT = Path(__file__).parents[5]
VOCAB = load_vocab(ROOT / "configs/data/label-vocab.yaml")
BASE = load_steps_config(ROOT / "configs/data/egocentric-steps.yaml")
CFG = replace(BASE, cut=replace(BASE.cut, evidence="none"))
TRAY = VOCAB.tasks["two_table"]
CARRY = StepLabel("carry", "tray", "both", "table A", "table B")
SURE = Asked(CARRY, {"verb": True, "object": True}, [])


@pytest.mark.parametrize(("change", "failed"), [
    ({}, []),
    ({"mode": "assisted"}, ["mode"]),
    ({"asked": Asked(CARRY, {"verb": True, "object": False}, [])}, ["sure"]),
    ({"asked": Asked(replace(CARRY, source="not_visible"), {"verb": True}, [])}, ["sure"]),
    ({"asked": replace(SURE, label=replace(CARRY, object="banana"))}, ["sure"]),
    ({"asked": replace(SURE, label=replace(CARRY, object="cup"))}, []),
    ({"verdict": "cannot_tell"}, ["checker"]),
    ({"gap_s": 0.6}, ["boundary"]),
    ({"gap_s": float("inf")}, ["boundary"]),
    ({"index": 0}, ["order"]),
    ({"index": 3}, ["order"]),
    ({"qa_ok": False}, ["qa"]),
])
def test_each_condition_alone_keeps_a_step_for_a_person(
    change: dict[str, Any], failed: list[str],
) -> None:
    held: dict[str, Any] = {"mode": "auto", "asked": SURE, "verdict": "correct", "gap_s": 0.1,
                            "max_gap_s": 0.5, "task": TRAY, "index": 1, "qa_ok": True,
                            "objects": ("cup",)}
    assert failed_conditions(**{**held, **change}) == failed


@dataclass
class Script:
    """Answers each question by what the option texts say; `verbs` in the order of steps."""

    verbs: Sequence[str]
    name: str = "script"
    calls: int = 0
    stop_after: int | None = None

    def complete(self, prompt: str, images: Sequence[bytes]) -> str:
        if self.stop_after is not None and self.calls >= self.stop_after:
            raise ConnectionError("the model stopped answering")
        self.calls += 1
        verb = VOCAB.verbs[self.verbs[self._step(prompt)]].definition
        wanted = [verb, "cup", "both hands together"]
        wanted += ["table B", "table A"] if "ends up" in prompt else ["table A", "table B"]
        wanted += ["every part of the sentence is right"]
        for text in wanted:
            for line in prompt.splitlines():
                if line[1:3] == ". " and line[3:].split(": ")[0] == text:
                    return line[0]
        return "?"

    def _step(self, prompt: str) -> int:
        times = prompt.split("taken at ")
        if len(times) == 1:
            return 0
        first = int(prompt.split("Images ")[1].split()[0]) - 1
        start = float(times[1].split(" seconds")[0].split(", ")[first])
        return 0 if start < 1.0 else 1 if start < 3.0 else 2


@pytest.fixture
def clips(tray_work: Path) -> WorkClips:
    return open_work(tray_work)


TUNING = Tuning({"two_table": (0.25, 0.75)}, {}, {})
VERBS = ("reach", "carry", "place")


def run(clips: WorkClips, cfg: EgoConfig, mode: Mode, labeler: Script | None = None,
        steps: StepsConfig = CFG) -> dict[str, dict[str, Any]]:
    return label_work(clips, sorted(clips.bundles), {"two_table": mode}, TUNING, VOCAB, steps,
                      cfg, labeler or Script(VERBS), Script(VERBS), "mark")


def test_shadow_writes_the_record_and_no_steps(clips: WorkClips, cfg: EgoConfig) -> None:
    eid = next(iter(clips.bundles))
    folder = bundle_dir(clips.work, eid)
    before = (folder / SEGMENTS).read_bytes()
    record = run(clips, cfg, "shadow")[eid]
    assert not (folder / STEPS).exists()
    assert json.loads((folder / STEP_LABELS).read_text()) == record
    assert [s["label"]["verb"] for s in record["steps"]] == list(VERBS)
    assert (folder / SEGMENTS).read_bytes() == before


def test_assisted_fills_the_label_in_and_leaves_every_step_open(
    clips: WorkClips, cfg: EgoConfig,
) -> None:
    eid = next(iter(clips.bundles))
    run(clips, cfg, "assisted")
    steps = read_steps(bundle_dir(clips.work, eid) / STEPS)
    assert [(s.frame_start, s.frame_end, s.route) for s in steps] == [
        (0, 38, "pending"), (38, 112, "pending"), (112, 150, "pending")]
    assert steps[1].description == "Carry the cup from table A to table B with both hands."


def test_a_run_that_stops_half_way_leaves_the_old_files(clips: WorkClips, cfg: EgoConfig) -> None:
    eid = next(iter(clips.bundles))
    run(clips, cfg, "assisted")
    folder = bundle_dir(clips.work, eid)
    before = [(folder / name).read_bytes() for name in (STEPS, STEP_LABELS)]
    with pytest.raises(ConnectionError):
        run(clips, cfg, "assisted", Script(("carry", "carry", "carry"), stop_after=20))
    assert [(folder / name).read_bytes() for name in (STEPS, STEP_LABELS)] == before


def test_a_clip_that_is_not_blurred_stops_before_a_model_is_asked(
    tmp_path: Path, store: Path, cfg: EgoConfig,
) -> None:
    root = make_videos(tmp_path / "raw")
    work = tmp_path / "raw-work"
    api.ingest(register_videos(root, cfg), work, cfg, store)
    with pytest.raises(DeidBlocked):
        open_work(work)


def test_a_moved_source_is_read_from_its_new_place_and_still_checked(
    tmp_path: Path, clips: WorkClips,
) -> None:
    old = Path(clips.source.root)
    new = tmp_path / "elsewhere"
    old.rename(new)
    eid = next(iter(clips.bundles))
    moved = open_work(clips.work, new)
    assert moved.video(eid).is_file() and len(moved.frames_of(eid, 64)([0, 5])) == 2
    copy = new / next(iter(clips.source.deid_copies))
    copy.write_bytes(copy.read_bytes() + b"\0")
    with pytest.raises(DeidBlocked):
        open_work(clips.work, new)


def test_checks_before_labels_do_not_judge_the_segments(clips: WorkClips, cfg: EgoConfig) -> None:
    (bundle_dir(clips.work, next(iter(clips.bundles))) / SEGMENTS).unlink()
    strict = replace(cfg, qa={**cfg.qa, "hand_out_of_frame": replace(
        cfg.qa["hand_out_of_frame"], threshold=-1.0, on_fail="reject")})
    loose = replace(cfg, qa={k: replace(r, on_fail="flag") if k not in (
        "segments", "segment_count", "segment_ambiguous") else r for k, r in cfg.qa.items()})
    assert set(checks_before_labels(clips, loose).values()) == {True}
    assert set(checks_before_labels(clips, strict).values()) == {False}


def test_a_later_run_keeps_what_a_person_settled(clips: WorkClips, cfg: EgoConfig) -> None:
    folder = bundle_dir(clips.work, next(iter(clips.bundles)))
    run(clips, cfg, "assisted")
    (folder / STEP_REVIEW).write_text(json.dumps({"export": "e", "release": None, "steps": [
        {"start": 0, "end": 150, "label": asdict(CARRY), "sentence": "Carry it.",
         "route": "reviewed"}]}))
    for mode in ("assisted", "shadow"):  # the table of the first run is still the model's
        run(clips, cfg, mode)  # type: ignore[arg-type]
        assert read_steps(folder / STEPS) == [
            Step(0, 150, "carry", "Carry it.", "human", "reviewed")]


def test_going_back_to_shadow_takes_the_models_steps_away(
    clips: WorkClips, cfg: EgoConfig,
) -> None:
    folder = bundle_dir(clips.work, next(iter(clips.bundles)))
    run(clips, cfg, "assisted")
    assert (folder / STEPS).exists()
    run(clips, cfg, "shadow")
    assert not (folder / STEPS).exists()


def test_tuning_is_kept_for_a_work_directory_without_the_tuning_clips(
    clips: WorkClips, tmp_path: Path,
) -> None:
    eid = next(iter(clips.bundles))
    answers = {eid: SheetClip(clips.clip(eid), tuple(
        SheetStep(s, label) for s, label in zip((0, 38, 112), TRAY.sequence or ())))}
    elsewhere = replace(clips, bundles={})

    def fit(where: WorkClips, mark: str = "m") -> Tuning:
        return tuning_for({"two_table"}, answers, where, VOCAB, BASE, tmp_path / "t", mark)

    with pytest.raises(ValueError, match="tuning clips"):
        fit(elsewhere)
    here = fit(clips)
    kept = fit(elsewhere)
    assert kept.fractions == here.fractions == {"two_table": (38 / 150, 112 / 150)}
    for a, b in zip(kept.references["two_table"], here.references["two_table"], strict=True):
        assert a[0] == b[0] == eid and a[2] == b[2] == [38, 112]
        assert np.allclose(a[1], b[1])
    with pytest.raises(ValueError, match="tuning clips"):
        fit(elsewhere, "other settings")


def test_a_tuning_clip_is_not_aligned_with_itself(clips: WorkClips, cfg: EgoConfig,
                                                  tmp_path: Path) -> None:
    eid = next(iter(clips.bundles))
    answers = {eid: SheetClip(clips.clip(eid), tuple(
        SheetStep(s, label) for s, label in zip((0, 38, 112), TRAY.sequence or ())))}
    tuning = tuning_for({"two_table"}, answers, clips, VOCAB, BASE, tmp_path, "m")
    record = label_work(clips, [eid], {"two_table": "shadow"}, tuning, VOCAB, BASE, cfg,
                        Script(VERBS), Script(VERBS), "m")[eid]
    assert record["second_starts"] is None and record["gap_s"] is None
    assert record["seconds"] > 0
    motion = tuning.references["two_table"][0][1]
    other = replace(tuning, references={"two_table": [("ep_tuning", motion, [38, 112])]})
    record = label_work(clips, [eid], {"two_table": "shadow"}, other, VOCAB, BASE, cfg,
                        Script(VERBS), Script(VERBS), "m")[eid]
    assert record["second_starts"] == [38, 112] and record["gap_s"] == 0.0
