"""Fixtures of the scorer tests; the task and its signals are in `helpers_two_table`."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from flywheel.contracts import ScorerParams
from helpers_two_table import BY_STEP, Signals, TwoTableTask, build_rows

MakeRows = Callable[..., list[dict[str, object]]]


@pytest.fixture
def make_rows() -> MakeRows:
    return build_rows


@pytest.fixture
def sig() -> Signals:
    return Signals()


@pytest.fixture
def rows() -> list[dict[str, object]]:
    return build_rows()


@pytest.fixture
def task() -> TwoTableTask:
    return TwoTableTask()


@pytest.fixture
def step_signals() -> dict[str, tuple[str, ...]]:
    return dict(BY_STEP)


@pytest.fixture
def params() -> ScorerParams:
    # The numbers of `configs/eval/scorer/two-table.yaml`, so a test that
    # evaluates the task by hand judges it against the shipped thresholds and
    # not against looser ones of its own (review of 3/11/2026, point 8).
    return ScorerParams(
        thresholds={"r_reach": 0.08, "h_grasp": 0.03, "h_place": 0.02, "T_stable": 0.5}
    )
