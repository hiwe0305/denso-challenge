"""Does the state keep up with the action? Two faults of a real recorder (DA-56 4.1, D2).

A frozen state: a driver repeats its last reading of a joint group while the group is told to
move. A measured value that moves does not repeat to the last bit, so the run of exactly
equal states is the sign. A group at rest may repeat, so only what comes after its action
has left counts. Every joint of the group has to stand: one finger stopped by the part it
grasps repeats its encoder count while the action closes on, and that is a good demo. So one
dead encoder among moving joints is not found here, and a hand that stands still as a whole
around a part is; the threshold has to come from clean demos with grasps in them.

A late state: the state is stamped some frames after it was measured. Every controller
follows its action with some delay, so the delay is compared with that of clean episodes of
the same robot, group by group: an arm, a hand and a waist answer differently.

Both look only at joints the action and the state share by name (`joints_of`). A distance is
counted as a share of the joint's own range, so it means the same in rad and in metres.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.replay_check.kinematic import Joint
from numpy.typing import NDArray


def longest_freeze(
    frames: EpisodeFrames, joints: Sequence[Joint], min_move: float
) -> tuple[int, str]:
    """The most steps in a row the states of a whole group repeat exactly after the action of
    one of its joints has left, by more than `min_move` of the joint's range, the value it had
    when they stopped; and the group. (0, "") without one. The rest before a command is not
    counted: there the state has nothing to follow."""
    groups: dict[str, list[Joint]] = {}
    for j in joints:
        groups.setdefault(j.group, []).append(j)
    worst, at = 0, ""
    for group, members in groups.items():
        states = frames.states[:, [j.state for j in members]]
        commands = frames.action[:, [j.action for j in members]].astype(np.float64)
        reach = min_move * np.array([j.high - j.low for j in members])
        same = np.concatenate([[False], (np.diff(states, axis=0) == 0).all(axis=1), [False]])
        edges = np.flatnonzero(same[1:] != same[:-1])
        for start, stop in zip(edges[::2], edges[1::2], strict=True):  # rows start..stop equal
            if stop - start <= worst:
                continue
            left = (np.abs(commands[start:stop + 1] - commands[start]) > reach).any(axis=1)
            steps = int(stop - start - left.argmax()) if left.any() else 0
            if steps > worst:
                worst, at = steps, group
    return worst, at


def group_lags(
    frames: EpisodeFrames,
    joints: Sequence[Joint],
    max_lag: int,
    min_move: float,
    min_correlation: float,
) -> dict[str, float]:
    """Frames by which the state of each group comes after its action.

    The lag of a joint is the shift, up to `max_lag` either way, at which the two correlate
    best; of a group, the median over its joints. A joint that hardly moves, or that
    correlates under `min_correlation` at every shift (a flipped one, a blocked one), has no
    lag, and a group of such joints is left out.
    """
    rows = len(frames.action)
    if rows <= 2 * max_lag + 1:
        return {}
    moved = [
        j for j in joints
        if min(np.ptp(frames.action[:, j.action]), np.ptp(frames.states[:, j.state]))
        > min_move * (j.high - j.low)
    ]
    if not moved:
        return {}
    action = frames.action[:, [j.action for j in moved]].astype(np.float64)
    state = frames.states[:, [j.state for j in moved]].astype(np.float64)
    shifts = range(-max_lag, max_lag + 1)
    r = np.array([
        _correlation(action[max(0, -k):rows - max(0, k)], state[max(0, k):rows - max(0, -k)])
        for k in shifts
    ])
    best = r.argmax(axis=0)
    lags: dict[str, list[int]] = {}
    for column, j in enumerate(moved):
        if r[best[column], column] >= min_correlation:
            lags.setdefault(j.group, []).append(shifts[best[column]])
    return {group: float(np.median(found)) for group, found in lags.items()}


def calibrate_lag(
    episodes: Sequence[EpisodeFrames],
    joints: Sequence[Joint],
    groups: Sequence[str],
    max_lag: int,
    min_move: float,
    min_correlation: float,
) -> tuple[dict[str, float | None], dict[str, float | None]]:
    """`lag` and `lag_tolerance` of qa.yaml over clean episodes: the median of each group's
    lag and the largest distance from it. None for a group that never moved enough."""
    per_episode = [group_lags(f, joints, max_lag, min_move, min_correlation) for f in episodes]
    lag: dict[str, float | None] = {}
    tolerance: dict[str, float | None] = {}
    for group in groups:
        found = [lags[group] for lags in per_episode if group in lags]
        lag[group] = float(np.median(found)) if found else None
        tolerance[group] = (
            float(np.abs(np.array(found) - np.median(found)).max()) if found else None
        )
    return lag, tolerance


def _correlation(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
    """Column by column; -1 where a column does not move in this window."""
    x, y = x - x.mean(axis=0), y - y.mean(axis=0)
    spread = np.sqrt((x * x).sum(axis=0) * (y * y).sum(axis=0))
    r: NDArray[np.float64] = np.divide(
        (x * y).sum(axis=0), spread, out=np.full(x.shape[1], -1.0), where=spread > 1e-12)
    return r
