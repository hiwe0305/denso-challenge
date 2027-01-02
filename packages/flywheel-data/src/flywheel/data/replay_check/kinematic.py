"""Kinematic replay of one episode: the recorded frames checked as joint positions (DA-17 AC 1).

Design 6.3 sets `qpos` from the recorded state frame by frame. What that shows
without a renderer is read here straight from `EpisodeFrames`, on CPU, in the
lane (03 section 7.3; no MuJoCo):

    timestamp_offset  |timestamp * fps - frame_index| above tolerance: the state
                      clock moved against the video, whose frame k is at k / fps
    joint_limit       action or state past a joint limit of the action layout
    unit_deg_rad      a joint in degrees: a value past 2 pi that fits the limits once
                      divided by 180 / pi, or an action that moves `unit_ratio` times
                      more than its state. Only dims declared in rad: a lift in metres
                      has limits too and is never an angle
    joint_mapping     a joint's action that its state does not follow: correlation under
                      `mapping_correlation` at every lag of the state from 0 to `max_lag`
                      frames (a sign flip turns it negative). Without the lag a good
                      joint on a fast task reads as one that does not follow

The last two look at a joint only when its action and its state both cover `min_move` of its
range: what a joint at rest does is sensor noise and the controller's dead band (DA-56:
thresholds without this rejected 372 of 487 clean psi-data episodes of other tasks). Each
kind has the D-code of its cause in qa.yaml (design 10, 2/1/2027).

A joint that jumps between two frames (D3) is not a replay issue: design 6.3 lists
none for the kinematic mode, and QA's `action_jump` flags it.

The joints are the action dimensions with limits that the states hold under the same
name (`state_layout` of the embodiment file; DA-56), whatever column each stands in.
A file without a state layout pairs them by index, as before DA-56. On G1 they are
action 0-30 (hands, arms, waist; DA-01); 31-35 are WBC commands and not joints.

Every issue lists its frames by `frame_index`; `joint_mapping` is a property
of the whole episode and lists none. Self-collision (story AC 1) needs the
robot's geometry, so it is left to the adapter and not checked here.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from flywheel.contracts.artifacts import ActionLayout, ReplayIssue, ReplayReport
from flywheel.data.config import ConfigError
from flywheel.data.ingest.lerobot import EpisodeFrames
from numpy.typing import NDArray

if TYPE_CHECKING:
    from flywheel.data.replay_check.thresholds import ReplayThresholds

DEG_PER_RAD = 180.0 / math.pi
FULL_TURN = 2.0 * math.pi
ANGLE = "rad"


@dataclass(frozen=True)
class Joint:
    """An action dimension with limits and the state column that measures it."""

    name: str
    group: str
    unit: str
    action: int  # column of the action
    state: int  # column of the states
    low: float
    high: float

    def column(self, array: str) -> int:
        return self.action if array == "action" else self.state


def joint_dims(layout: ActionLayout, state_width: int) -> list[int]:
    """Action dimensions that are joints the states hold at the same index."""
    return [
        i
        for i, d in enumerate(layout.dimensions)
        if i < state_width and not d.masked and d.limit_low is not None
    ]


def joints_of(layout: ActionLayout, state: ActionLayout | None, state_width: int) -> list[Joint]:
    """The joints both arrays hold: paired by name, or by index without a state layout."""
    if state is None:
        pairs = {i: i for i in joint_dims(layout, state_width)}
    else:
        at = {d.name: i for i, d in enumerate(state.dimensions) if not d.masked}
        pairs = {
            i: at[layout.dimensions[i].name]
            for i in joint_dims(layout, len(layout.dimensions))
            if layout.dimensions[i].name in at
        }
    joints = []
    for i, column in pairs.items():
        d = layout.dimensions[i]
        if d.unit is None:
            raise ConfigError(f"joint {d.name} declares no unit in the action_layout")
        assert d.limit_low is not None and d.limit_high is not None
        joints.append(Joint(d.name, d.group, d.unit, i, column, d.limit_low, d.limit_high))
    return joints


def check_kinematic(
    frames: EpisodeFrames,
    layout: ActionLayout,
    th: ReplayThresholds,
    *,
    episode_id: str,
    fps: float,
    state: ActionLayout | None = None,
) -> ReplayReport:
    """The kinematic ReplayReport of one episode; an episode under 2 frames has no issue
    here (QA rejects it by `min_frames`). `state` names the state columns."""
    issues: list[ReplayIssue] = []
    if len(frames.timestamp) >= 2:
        issues += _timestamp(frames, fps, th)
        joints = joints_of(layout, state, frames.states.shape[1])
        for array in ("action", "states"):
            issues += _limits(frames, joints, array, th)
        issues += _units(frames, [j for j in joints if j.unit == ANGLE], th)
        issues += _mapping(frames, joints, th)
    return ReplayReport(episode_id=episode_id, mode="kinematic", issues=issues)


def moving(frames: EpisodeFrames, joints: Sequence[Joint], min_move: float) -> list[Joint]:
    """The joints whose action and state both cover more than `min_move` of their range."""
    if not len(frames.action):
        return []
    return [
        j for j in joints
        if min(np.ptp(frames.action[:, j.action]), np.ptp(frames.states[:, j.state]))
        > min_move * (j.high - j.low)
    ]


def lag_correlations(
    frames: EpisodeFrames, joints: Sequence[Joint], lags: Sequence[int]
) -> NDArray[np.float64]:
    """(len(lags), len(joints)): correlation of each action with its state `lag` frames later;
    -1 where either does not move in the rows that are left."""
    rows = len(frames.action)
    action = _columns(frames, joints, "action")
    state = _columns(frames, joints, "states")
    return np.array([
        _correlation(action[max(0, -k):rows - max(0, k)], state[max(0, k):rows - max(0, -k)])
        for k in lags
    ])


def correlations(
    frames: EpisodeFrames, joints: list[Joint], min_move: float, max_lag: int
) -> dict[str, float]:
    """The best correlation of each moving joint's action with its state, 0 to `max_lag`
    frames later, as far as half the episode leaves frames to compare."""
    moved = moving(frames, joints, min_move)
    if not moved:
        return {}
    lags = range(min(max_lag, len(frames.action) // 2) + 1)
    best = lag_correlations(frames, moved, lags).max(axis=0)
    return {j.name: float(r) for j, r in zip(moved, best, strict=True)}


def spread_ratios(
    frames: EpisodeFrames, joints: list[Joint], min_move: float
) -> dict[str, float]:
    """std(action) / std(state) of each moving joint."""
    moved = moving(frames, joints, min_move)
    action = _columns(frames, moved, "action").std(axis=0)
    state = _columns(frames, moved, "states").std(axis=0)
    return {j.name: float(a / s) for j, a, s in zip(moved, action, state, strict=True)}


def past_limits(frames: EpisodeFrames, joints: list[Joint], array: str) -> NDArray[np.float64]:
    """(T, len(joints)) past the layout limits in the joint's unit, 0 inside them."""
    return _past(_columns(frames, joints, array), joints)


def tolerance_key(array: str, unit: str) -> str:
    """The `limit_tolerance` key of a joint: a tolerance in rad says nothing of metres."""
    return array if unit == ANGLE else f"{array}_{unit}"


def tolerance_of(th: ReplayThresholds, array: str, joint: Joint) -> float:
    key = tolerance_key(array, joint.unit)
    if key not in th.limit_tolerance:
        raise ConfigError(f"thresholds {th.version} have no limit_tolerance.{key}, which"
                          f" {joint.name} needs; calibrate them on this robot")
    return th.limit_tolerance[key]


def unchecked(
    layout: ActionLayout, state: ActionLayout | None, state_width: int, th: ReplayThresholds
) -> dict[str, list[str]]:
    """What `check_kinematic` passes over, by reason: joints no state column measures, and
    those too still in the calibration set to have a threshold. Empty: it checks them all."""
    joints = joints_of(layout, state, state_width)
    measured = {j.name for j in joints}
    every = [layout.dimensions[i].name for i in joint_dims(layout, len(layout.dimensions))]
    still = dict.fromkeys(j.group for j in joints if j.unit == ANGLE)
    found = {
        "no state of": [n for n in every if n not in measured],
        "no mapping_correlation for":
            [j.name for j in joints if j.name not in th.mapping_correlation],
        "no unit_ratio for": [g for g in still if g not in th.unit_ratio],
    }
    return {reason: names for reason, names in found.items() if names}


def _timestamp(frames: EpisodeFrames, fps: float, th: ReplayThresholds) -> list[ReplayIssue]:
    off = np.abs(frames.timestamp * fps - frames.frame_index)
    bad = ~(off <= th.timestamp_tolerance_frames)  # NaN counts as off
    if not bad.any():
        return []
    worst = float(np.nanmax(off)) if np.isfinite(off).any() else math.nan
    detail = (
        f"timestamp off frame_index/fps by up to {worst:.3g} frames at {int(bad.sum())}"
        f" frames (tolerance {th.timestamp_tolerance_frames})"
    )
    return [_issue("timestamp_offset", frames, bad, detail)]


def _limits(
    frames: EpisodeFrames, joints: list[Joint], array: str, th: ReplayThresholds
) -> list[ReplayIssue]:
    issues = []
    for unit in dict.fromkeys(j.unit for j in joints):
        of_unit = [j for j in joints if j.unit == unit]
        tolerance = tolerance_of(th, array, of_unit[0])
        past = past_limits(frames, of_unit, array)
        bad = past > tolerance
        if bad.any():
            named = [f"{of_unit[j].name} by {past[:, j].max():.3g}"
                     for j in np.flatnonzero(bad.any(axis=0))]
            detail = f"{array} past the joint limits (tolerance {tolerance} {unit}): "
            issues.append(
                _issue("joint_limit", frames, bad.any(axis=1), detail + ", ".join(named)))
    return issues


def _units(
    frames: EpisodeFrames, angles: list[Joint], th: ReplayThresholds
) -> list[ReplayIssue]:
    if not angles:
        return []
    issues = []
    for array in ("action", "states"):
        x = _columns(frames, angles, array)
        fits = _past(x / DEG_PER_RAD, angles).max(axis=0) <= th.limit_tolerance[array]
        turned = (np.abs(x) > FULL_TURN).any(axis=0) & fits
        if turned.any():
            names = [angles[j].name for j in np.flatnonzero(turned)]
            rows = (np.abs(x[:, turned]) > FULL_TURN).any(axis=1)
            detail = f"{array} past 2 pi rad, inside the limits in degrees: {', '.join(names)}"
            issues.append(_issue("unit_deg_rad", frames, rows, detail))
    group = {j.name: j.group for j in angles}
    ratios = spread_ratios(frames, angles, th.min_move)
    high = {n: r for n, r in ratios.items() if r > th.unit_ratio.get(group[n], math.inf)}
    if high:
        named = [f"{name} {r:.3g}x" for name, r in high.items()]
        detail = "action moves more than its state by std(action)/std(state): " + ", ".join(named)
        issues.append(ReplayIssue(code="unit_deg_rad", frames=[], detail=detail))
    return issues


def _mapping(
    frames: EpisodeFrames, joints: list[Joint], th: ReplayThresholds
) -> list[ReplayIssue]:
    low = {}
    for name, r in correlations(frames, joints, th.min_move, th.max_lag).items():
        if name in th.mapping_correlation and not r >= th.mapping_correlation[name]:
            low[name] = (r, th.mapping_correlation[name])
    if not low:
        return []
    named = [f"{name} {r:.3g} (min {floor:.3g})" for name, (r, floor) in low.items()]
    detail = "state does not follow its action, correlation: " + ", ".join(named)
    return [ReplayIssue(code="joint_mapping", frames=[], detail=detail)]


def _issue(
    code: str, frames: EpisodeFrames, rows: NDArray[np.bool_] | np.bool_, detail: str
) -> ReplayIssue:
    picked = frames.frame_index[np.asarray(rows, dtype=bool)]
    return ReplayIssue(code=code, frames=[int(f) for f in picked], detail=detail)


def _columns(
    frames: EpisodeFrames, joints: Sequence[Joint], array: str
) -> NDArray[np.float64]:
    values = frames.action if array == "action" else frames.states
    return values[:, [j.column(array) for j in joints]].astype(np.float64)


def _correlation(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
    """Column by column; -1 where a column does not move in this window."""
    x, y = x - x.mean(axis=0), y - y.mean(axis=0)
    spread = np.sqrt((x * x).sum(axis=0) * (y * y).sum(axis=0))
    r: NDArray[np.float64] = np.divide(
        (x * y).sum(axis=0), spread, out=np.full(x.shape[1], -1.0), where=spread > 1e-12)
    return r


def _past(x: NDArray[np.float64], joints: list[Joint]) -> NDArray[np.float64]:
    low = np.array([j.low for j in joints], dtype=np.float64)
    high = np.array([j.high for j in joints], dtype=np.float64)
    past: NDArray[np.float64] = np.maximum(np.maximum(low - x, x - high), 0.0)
    return past
