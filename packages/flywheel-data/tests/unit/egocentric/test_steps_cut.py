"""DA-59 task 3: where the steps begin, from fixed fractions and from a second source."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from flywheel.data.ingest.egocentric.steps.cut import (
    align,
    at_fractions,
    fit_fractions,
    gap_s,
    transfer,
)
from flywheel.data.ingest.egocentric.steps.sheet import Clip, SheetClip, SheetStep
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel

LABEL = StepLabel("reach", "tray", "both", "table A")


def clip(eid: str, frames: int, *starts: int, task: str = "two_table") -> SheetClip:
    return SheetClip(Clip(eid, task, frames, 30.0, ("tray",)),
                     tuple(SheetStep(s, LABEL) for s in (0, *starts)))


def test_clips_cut_alike_give_their_marks_back() -> None:
    answers = [clip("a", 100, 20, 80), clip("b", 50, 10, 40), clip("c", 200, 40, 160)]
    fractions = fit_fractions(answers, {"two_table"})
    assert fractions == {"two_table": pytest.approx((0.2, 0.8))}
    assert at_fractions(fractions["two_table"], 70) == [14, 56]


def test_only_a_task_with_a_fixed_order_and_clips_of_as_many_steps_has_fractions() -> None:
    assert fit_fractions([clip("a", 100, 20, 80), clip("b", 100, 20)], {"two_table"}) == {}
    one = [clip("a", 100, 20, 80, task="basic_pick_place")]
    assert fit_fractions(one, {"two_table"}) == {}


def test_starts_stay_inside_a_very_short_clip_and_in_order() -> None:
    assert at_fractions((0.1, 0.12), 4) == [1, 2]
    with pytest.raises(ValueError, match="2 frames"):
        at_fractions((0.1, 0.5), 2)


def ramp(frames: int, lift: int, place: int) -> np.ndarray:
    out = np.zeros((frames, 2))
    out[lift:, 0] = 1.0
    out[place:, 1] = 1.0
    return out


def test_warping_carries_the_marks_to_a_clip_with_another_rhythm() -> None:
    path = align(ramp(60, 30, 50), ramp(100, 20, 80), 0.1)
    assert path[0] == (0, 0) and path[-1] == (59, 99)
    references = [(ramp(100, 20, 80), [20, 80]), (ramp(80, 16, 64), [16, 64])]
    assert transfer(ramp(60, 30, 50), references, 0.1) == pytest.approx([30, 50], abs=1)
    assert transfer(ramp(60, 30, 50), [], 0.1) is None


def test_a_source_that_found_nothing_disagrees() -> None:
    assert gap_s([10, 50], None, 30.0) == float("inf")
    assert gap_s([10, 50], [10], 30.0) == float("inf")
    assert gap_s([10, 50], [13, 44], 30.0) == pytest.approx(0.2)
    assert gap_s([], [], 30.0) == 0.0


def test_replace_keeps_the_clip_equal() -> None:
    assert replace(clip("a", 10, 3), release=5).spans == [(0, 3), (3, 10)]
