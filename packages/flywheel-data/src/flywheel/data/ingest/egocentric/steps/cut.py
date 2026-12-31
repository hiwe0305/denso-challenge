"""Where the steps of a clip begin: fixed fractions, held against a second source.

On the team's tray clips the fixed fractions (each start as a share of the clip, median of
the tuning answers) beat every other way tried (design 2.1), because the clips are trimmed
alike. That fails silently once people film differently, so a second source looks at the
clip itself; when the two are more than `max_gap_s` apart a person decides. The second
source moves no start (design 5.2, 4). Evidence is one of

    dtw    the clip's motion aligned with that of tuning clips, their starts carried over
    rule   the dwell rules of `segments.py`
    model  the labelling model names the image where a step begins

A task without a fixed order of steps has no fractions: its cut is `segments.parquet` and
its steps always go to a person.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from pathlib import Path

import numpy as np
from flywheel.data.ingest.egocentric.segments import EgoSegment
from flywheel.data.ingest.egocentric.steps.sheet import SheetClip
from flywheel.data.ingest.egocentric.video import motion_features
from numpy.typing import NDArray

Features = NDArray[np.float64]
SMOOTH_FRAMES = 5


def fit_fractions(answers: Iterable[SheetClip],
                  fixed: Collection[str]) -> dict[str, tuple[float, ...]]:
    """Median share of the clip at which each step after the first begins, for the tasks
    `fixed`, those with one order of steps, whose answers all have the same number of steps."""
    shares: dict[str, list[list[float]]] = defaultdict(list)
    for item in answers:
        if item.clip.task not in fixed:
            continue
        shares[item.clip.task].append([s.start / item.clip.frames for s in item.steps[1:]])
    return {task: tuple(float(x) for x in np.median(np.array(rows), axis=0))
            for task, rows in shares.items() if len({len(r) for r in rows}) == 1}


def at_fractions(fractions: Sequence[float], frames: int) -> list[int]:
    """The starts in a clip of `frames`; every step keeps at least one frame."""
    if frames <= len(fractions):
        raise ValueError(f"{len(fractions) + 1} steps do not fit in {frames} frames")
    starts: list[int] = []
    for i, share in enumerate(fractions):
        low = starts[-1] + 1 if starts else 1
        starts.append(min(max(round(share * frames), low), frames - len(fractions) + i))
    return starts


def gap_s(starts: Sequence[int], other: Sequence[int] | None, fps: float) -> float:
    """The largest distance between two cuts; infinite when the other found another number
    of steps, or none."""
    if other is None or len(other) != len(starts):
        return float("inf")
    return max((abs(a - b) / fps for a, b in zip(starts, other)), default=0.0)


def rule_starts(segments: Sequence[EgoSegment]) -> list[int] | None:
    """Starts of carry and place out of the six rule steps of the two-table layout."""
    first = {s.step_id: s.frame_start for s in reversed(segments)}
    carry = min((first[k] for k in ("walk", "arrive") if k in first), default=None)
    place = first.get("place")
    if carry is None or place is None or not 0 < carry < place:
        return None
    return [carry, place]


def features(video: Path) -> Features:
    """Camera motion and change per frame, smoothed; the columns have no common scale."""
    raw = motion_features(video)
    kernel = np.ones(SMOOTH_FRAMES) / SMOOTH_FRAMES
    pad = SMOOTH_FRAMES // 2
    return np.stack([np.convolve(np.pad(column, pad, mode="edge"), kernel, "valid")
                     for column in raw.T], axis=1)


def align(clip: Features, reference: Features, position_weight: float) -> list[tuple[int, int]]:
    """Dynamic time warping path of (clip frame, reference frame), both ends included."""
    n, m = len(clip), len(reference)
    cost = ((clip[:, None] - reference[None]) ** 2).sum(axis=2)
    cost += position_weight * (np.linspace(0, 1, n)[:, None] - np.linspace(0, 1, m)[None]) ** 2
    total = np.full((n + 1, m + 1), np.inf)
    total[0, 0] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            total[i, j] = cost[i - 1, j - 1] + min(total[i - 1, j - 1], total[i - 1, j],
                                                   total[i, j - 1])
    i, j, path = n, m, []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        step = int(np.argmin([total[i - 1, j - 1], total[i - 1, j], total[i, j - 1]]))
        i, j = i - (step != 2), j - (step != 1)
    return path[::-1]


def transfer(clip: Features, references: Sequence[tuple[Features, Sequence[int]]],
             position_weight: float) -> list[int] | None:
    """Median over the references of where each of their starts lands in `clip`."""
    landed = []
    for reference, starts in references:
        path = align(clip, reference, position_weight)
        landed.append([float(np.median([a for a, b in path if b == start])) for start in starts])
    if not landed or len({len(row) for row in landed}) != 1:
        return None
    return [round(float(x)) for x in np.median(np.array(landed), axis=0)]
