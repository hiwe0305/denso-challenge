"""The CSV sheet people fill: one row per step, starts as frame numbers.

The same format serves three uses: the answers of two annotators (`gold`), their agreed
sheet, and the review of steps the models left open (`steps review`). A step ends where the
next one starts and the last one at the end of the clip, so only starts are written. Frame
numbers are read off the numbered copy of the video (`numbered_copy`).

A blank sheet carries only what identifies the clip: no model suggestion and no earlier mark
(design 6.1). `read_sheet` refuses a sheet with the row that is wrong rather than guess.
"""

from __future__ import annotations

import csv
import random
from collections.abc import Collection, Mapping, Sequence
from dataclasses import astuple, dataclass
from pathlib import Path

from flywheel.data.ingest.egocentric.files import replacing
from flywheel.data.ingest.egocentric.steps.vocab import FIELDS, NOT_APPLICABLE, StepLabel, Vocab

COLUMNS = ("episode_id", "task", "frames", "fps", "objects", "step", "start_frame", *FIELDS,
           "release_frame")
# Of a review sheet: why a step is open, the person's mark, and which export it belongs to.
REVIEW_COLUMNS = ("note", "seen", "export")


@dataclass(frozen=True)
class Clip:
    episode_id: str
    task: str
    frames: int
    fps: float
    objects: tuple[str, ...]


@dataclass(frozen=True)
class SheetStep:
    start: int
    label: StepLabel


@dataclass(frozen=True)
class SheetClip:
    clip: Clip
    steps: tuple[SheetStep, ...]
    release: int | None = None  # when the hands let go; kept, not scored (design 5.1)

    @property
    def spans(self) -> list[tuple[int, int]]:
        starts = [s.start for s in self.steps]
        return list(zip(starts, [*starts[1:], self.clip.frames]))


def choose(ids: Sequence[str], tune: int, score: int, seed: int) -> dict[str, str]:
    """`tune` and `score` clips drawn once; the order of `ids` does not matter."""
    if tune + score > len(ids):
        raise ValueError(f"{tune + score} clips asked for, the source has {len(ids)}")
    drawn = random.Random(seed).sample(sorted(ids), tune + score)
    return {eid: "tune" if i < tune else "score" for i, eid in enumerate(drawn)}


def write_sheet(path: Path, clips: Sequence[Clip | SheetClip], vocab: Vocab,
                blank_steps: int, notes: Mapping[str, Sequence[str]] | None = None,
                export: str = "") -> None:
    """`notes` (per clip, one per step) makes it a review sheet with REVIEW_COLUMNS."""
    columns = COLUMNS if notes is None else (*COLUMNS, *REVIEW_COLUMNS)
    rows = []
    for item in clips:
        clip = item if isinstance(item, Clip) else item.clip
        steps = () if isinstance(item, Clip) else item.steps
        release = None if isinstance(item, Clip) else item.release
        sequence = vocab.tasks[clip.task].sequence
        count = max(len(steps), len(sequence) if sequence else blank_steps)
        for i in range(count):
            row = dict.fromkeys(columns, "")
            row.update(episode_id=clip.episode_id, task=clip.task, frames=str(clip.frames),
                       fps=f"{clip.fps:g}", objects="|".join(clip.objects), step=str(i + 1))
            if notes is not None:
                row["export"] = export
            if i < len(steps):
                row.update(zip(FIELDS, astuple(steps[i].label)))
                row["start_frame"] = str(steps[i].start)
                if notes is not None:
                    row["note"] = notes[clip.episode_id][i]
                if i == len(steps) - 1 and release is not None:
                    row["release_frame"] = str(release)
            rows.append(row)
    with replacing(path) as temporary, temporary.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, columns)
        writer.writeheader()
        writer.writerows(rows)


def seen_clips(path: Path) -> dict[str, str]:
    """The clips a person marked in `seen`, on any of their rows, with their export."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return {row["episode_id"].strip(): (row.get("export") or "").strip()
                for row in csv.DictReader(handle)
                if (row.get("seen") or "").strip()}


def read_sheet(path: Path, vocab: Vocab,
               only: Collection[str] | None = None) -> dict[str, SheetClip]:
    """Every clip of the sheet, or those of `only`. A row with no answer at all is a spare one."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if missing := [c for c in COLUMNS if c not in (reader.fieldnames or ())]:
            raise ValueError(f"{path}: no column {', '.join(missing)}")
        rows = [(n, {k: (row[k] or "").strip() for k in COLUMNS})
                for n, row in enumerate(reader, start=2)
                if only is None or (row["episode_id"] or "").strip() in only]
    clips: dict[str, Clip] = {}
    steps: dict[str, list[SheetStep]] = {}
    releases: dict[str, int] = {}
    for number, row in rows:
        where = f"{path.name} row {number} ({row['episode_id']})"
        if row["task"] not in vocab.tasks:
            raise ValueError(f"{where}: task {row['task']!r} is not in the vocabulary")
        clip = Clip(row["episode_id"], row["task"], _integer(row["frames"], "frames", where),
                    float(row["fps"]), tuple(o for o in row["objects"].split("|") if o))
        if clips.setdefault(clip.episode_id, clip) != clip:
            raise ValueError(f"{where}: task, frames, fps or objects differ from the rows above")
        taken = steps.setdefault(clip.episode_id, [])
        if row["release_frame"]:
            releases[clip.episode_id] = _integer(row["release_frame"], "release_frame", where)
        if not any(row[name] for name in ("start_frame", *FIELDS)):
            continue
        taken.append(_step(row, clip, taken, vocab, where))
    for eid, found in steps.items():
        if not found:
            raise ValueError(f"{path.name}: {eid} has no step filled in")
    return {eid: SheetClip(clip, tuple(steps[eid]), releases.get(eid))
            for eid, clip in clips.items()}


def _step(row: dict[str, str], clip: Clip, before: list[SheetStep], vocab: Vocab,
          where: str) -> SheetStep:
    start = _integer(row["start_frame"], "start_frame", where)
    if not 0 <= start < clip.frames:
        raise ValueError(f"{where}: start_frame {start} is outside 0..{clip.frames - 1}")
    if not before and start != 0:
        raise ValueError(f"{where}: the first step starts at frame 0, not {start}")
    if before and start <= before[-1].start:
        raise ValueError(f"{where}: start_frame {start} does not come after the step before")
    label = StepLabel(row["verb"], row["object"], row["hand"],
                      row["source"] or NOT_APPLICABLE, row["target"] or NOT_APPLICABLE)
    if problems := vocab.problems(label, clip.task, clip.objects):
        raise ValueError(f"{where}: {'; '.join(problems)}")
    return SheetStep(start, label)


def _integer(text: str, name: str, where: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise ValueError(f"{where}: {name} {text!r} is not a whole number") from None
