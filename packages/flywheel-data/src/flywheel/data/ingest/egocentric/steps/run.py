"""Label the steps of every clip of a work directory (design 5).

Every clip is computed before any file is written, so a model that stops answering half way
leaves the old files. `segments.parquet` is only read. What a run may do with a label follows
the task's mode: `shadow` writes the record alone, `assisted` leaves every step to a person
with the label filled in, `auto` accepts the steps that hold every condition. A clip that a
person settled (`step_review.json`) keeps their steps in every mode.
"""

from __future__ import annotations

import json
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from flywheel.data.ingest.egocentric.config import EgoConfig
from flywheel.data.ingest.egocentric.episodes import (
    POSE,
    SEGMENTS,
    bundle_dir,
    read_episodes,
)
from flywheel.data.ingest.egocentric.files import write_text
from flywheel.data.ingest.egocentric.pose import load_pose
from flywheel.data.ingest.egocentric.segments import EgoSegment, read_segment_rows
from flywheel.data.ingest.egocentric.steps import cut
from flywheel.data.ingest.egocentric.steps.ask import BEGINS, ask_label, check_label, shown_frames
from flywheel.data.ingest.egocentric.steps.clips import FramesOf, WorkClips
from flywheel.data.ingest.egocentric.steps.config import Mode, StepsConfig
from flywheel.data.ingest.egocentric.steps.route import (
    STEP_LABELS,
    STEP_REVIEW,
    STEPS,
    Step,
    failed_conditions,
    write_steps,
)
from flywheel.data.ingest.egocentric.steps.sheet import Clip, SheetClip
from flywheel.data.ingest.egocentric.steps.vocab import Vocab, sentence
from flywheel.data.ingest.egocentric.vlm import VisionModel, parse_index
from flywheel.data.qa.egocentric import EgoQAInput, run_ego_qa

Reference = tuple[str, cut.Features, list[int]]  # clip, its motion, where its steps begin


@dataclass(frozen=True)
class Tuning:
    """What the tuning answers fix: the fractions of each task and the clips to align with."""

    fractions: dict[str, tuple[float, ...]]
    references: dict[str, list[Reference]]  # already scaled
    scale: dict[str, cut.Features]  # per task, the spread of each feature


def tuning_for(tasks: Collection[str], answers: Mapping[str, SheetClip], clips: WorkClips,
               vocab: Vocab, cfg: StepsConfig, folder: Path, fingerprint: str) -> Tuning:
    """What the tuning answers give for the tasks of a run. The clips to align with are read
    once, where they are, and kept in `folder` under the settings: a work directory of new
    videos has none of them, and other clips in their place would be another cut than the one
    the gate scored."""
    fractions = {t: f for t, f in cut.fit_fractions(answers.values(), vocab.fixed_order).items()
                 if t in tasks}
    out = Tuning(fractions, {}, {})
    if cfg.cut.evidence != "dtw":
        return out
    for task in sorted(fractions):
        chosen = [a for _, a in sorted(answers.items())
                  if a.clip.task == task][:cfg.cut.dtw_references]
        path = folder / f"{task}-{fingerprint[:16]}.json"
        if all(a.clip.episode_id in clips.bundles for a in chosen):
            raw = [cut.features(clips.video(a.clip.episode_id)) for a in chosen]
            scale = np.concatenate(raw).std(axis=0) + 1e-9
            write_text(path, json.dumps({"scale": scale.tolist(), "references": [
                [a.clip.episode_id, (f / scale).tolist(), [s.start for s in a.steps[1:]]]
                for f, a in zip(raw, chosen)]}) + "\n")
        elif not path.is_file():
            raise ValueError(f"the tuning clips of {task} are not in {clips.work}; run once with"
                             " these settings on the work directory that has them")
        kept = json.loads(path.read_text())
        out.scale[task] = np.array(kept["scale"])
        out.references[task] = [(eid, np.array(f), starts) for eid, f, starts in kept["references"]]
    return out


def label_clip(clip: Clip, *, mode: Mode, tuning: Tuning, segments: Sequence[EgoSegment],
               video: Path, frames_of: FramesOf, qa_ok: bool, vocab: Vocab, cfg: StepsConfig,
               labeler: VisionModel, checker: VisionModel) -> dict[str, Any]:
    """The record of one clip (`step_labels.json`)."""
    began = time.perf_counter()
    task = vocab.tasks[clip.task]
    fractions = tuning.fractions.get(clip.task)
    if fractions is None:  # no fixed order: the rules' cut, and nothing to hold it against
        starts, second = [s.frame_start for s in segments[1:]], None
    else:
        starts = cut.at_fractions(fractions, clip.frames)
        second = _second(clip, starts, tuning, segments, video, frames_of, vocab, cfg, labeler)
    gap = cut.gap_s(starts, second, clip.fps) if fractions is not None else float("inf")
    steps = []
    for i, (start, end) in enumerate(zip([0, *starts], [*starts, clip.frames])):
        shown, inside = shown_frames(start, end, clip.frames, clip.fps, cfg.ask.frames_in_step,
                                     cfg.ask.frames_around)
        images = frames_of(shown)
        seed = f"{cfg.ask.seed}:{clip.episode_id}:{i}"
        asked = ask_label(labeler, images, [f / clip.fps for f in shown], inside, task, vocab,
                          clip.objects, passes=cfg.ask.passes, seed=seed)
        text = sentence(asked.label, vocab) if asked.label.verb in vocab.verbs else None
        verdict = "cannot_tell" if text is None else check_label(
            checker, images[inside[0]:inside[1]], text, task.places, seed)
        failed = failed_conditions(mode=mode, asked=asked, verdict=verdict, gap_s=gap,
                                   max_gap_s=cfg.cut.max_gap_s, task=task, index=i, qa_ok=qa_ok,
                                   objects=clip.objects)
        steps.append({"start": start, "end": end, **asked.to_json(), "sentence": text,
                      "verdict": verdict, "failed": failed})
    return {"episode_id": clip.episode_id, "task": clip.task, "frames": clip.frames,
            "fps": clip.fps, "mode": mode, "second_starts": second,
            "gap_s": None if gap == float("inf") else gap, "qa_ok": qa_ok,
            "seconds": round(time.perf_counter() - began, 3), "steps": steps}


def _second(clip: Clip, starts: list[int], tuning: Tuning, segments: Sequence[EgoSegment],
            video: Path, frames_of: FramesOf, vocab: Vocab, cfg: StepsConfig,
            model: VisionModel) -> list[int] | None:
    evidence = cfg.cut.evidence
    if evidence == "dtw":
        moved = cut.features(video) / tuning.scale[clip.task]
        others = [(motion, begins) for eid, motion, begins in tuning.references[clip.task]
                  if eid != clip.episode_id]  # a clip aligned with itself gives its own answer
        return cut.transfer(moved, others, cfg.cut.position_weight)
    if evidence == "rule":
        return cut.rule_starts(segments)
    sequence = vocab.tasks[clip.task].sequence
    if evidence == "none" or sequence is None:
        return None
    shown = sorted({int(round(x)) for x in np.linspace(0, clip.frames - 1, 16)})
    images, found = frames_of(shown), []
    for label in sequence[1:len(starts) + 1]:
        prompt = BEGINS.format(n=len(shown), sentence=sentence(label, vocab))
        choice = parse_index(model.complete(prompt, images), len(shown))
        if choice is None or choice in (0, len(shown) - 1):  # an edge is no answer (segments.py)
            return None
        found.append(shown[choice])
    return found


def checks_before_labels(clips: WorkClips, cfg: EgoConfig) -> dict[str, bool]:
    """Whether QA's checks of the video and the pose let each clip through. QA also judges the
    segments, which would judge the cut by itself; one whole-clip segment settled by a person
    takes those checks out (the form QA gives the tray clips since 9/11/2026)."""
    passed = {}
    for episode in read_episodes(clips.work):
        bundle = clips.bundles[episode.episode_id]
        sentence_ = bundle.instruction or "clip"
        report = run_ego_qa(EgoQAInput(
            episode=episode, pose=load_pose(bundle_dir(clips.work, episode.episode_id) / POSE),
            segments=[EgoSegment(0, bundle.frames, "whole", sentence_, "human")],
            unresolved_share=0.0, video_frames=bundle.video_frames, instruction=sentence_,
            intrinsic=np.array(bundle.intrinsic, dtype=np.float64),
            image_size=bundle.image_size, fps=bundle.fps, gate_passed=True), cfg)
        passed[episode.episode_id] = report.decision not in ("quarantine", "reject")
    return passed


def label_work(clips: WorkClips, ids: Sequence[str], modes: Mapping[str, Mode], tuning: Tuning,
               vocab: Vocab, cfg: StepsConfig, ego: EgoConfig, labeler: VisionModel,
               checker: VisionModel, fingerprint: str) -> dict[str, dict[str, Any]]:
    """Label the clips `ids` and write their files; returns the records. `modes` are the
    allowed ones (`gate.allowed_mode`), and `fingerprint` ties a record to its settings."""
    qa_ok = checks_before_labels(clips, ego)
    records = {}
    for eid in ids:
        clip = clips.clip(eid)
        if clip.task not in vocab.tasks:
            raise ValueError(f"{eid}: task {clip.task!r} is not in {vocab.version}")
        records[eid] = {"fingerprint": fingerprint, **label_clip(
            clip, mode=modes.get(clip.task, "shadow"), tuning=tuning,
            segments=read_segment_rows(bundle_dir(clips.work, eid) / SEGMENTS),
            video=clips.video(eid), frames_of=clips.frames_of(eid, cfg.max_image_side_px),
            qa_ok=qa_ok[eid], vocab=vocab, cfg=cfg, labeler=labeler, checker=checker)}
    for eid, record in records.items():
        folder = bundle_dir(clips.work, eid)
        write_text(folder / STEP_LABELS, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
        if (folder / STEP_REVIEW).exists():
            continue  # a person settled this clip; only the record of the run is new
        if record["mode"] == "shadow":
            (folder / STEPS).unlink(missing_ok=True)  # left by a run in a higher mode
        else:
            write_steps(folder / STEPS, to_steps(record), record["fps"])
    return records


def to_steps(record: Mapping[str, Any]) -> list[Step]:
    return [Step(s["start"], s["end"], s["label"]["verb"], s["sentence"] or "unknown step",
                 "model", "pending" if s["failed"] else "auto") for s in record["steps"]]


def read_record(work: Path, eid: str) -> dict[str, Any]:
    path = bundle_dir(work, eid) / STEP_LABELS
    if not path.is_file():
        raise FileNotFoundError(f"{path}: run `fw egocentric steps run` first")
    record: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return record
