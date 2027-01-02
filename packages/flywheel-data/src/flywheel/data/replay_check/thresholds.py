"""Thresholds of the replay checks: `configs/data/replay.yaml` (DA-17 AC 3).

Every key is required; the file has no defaults here, as qa.yaml has none (design
10: thresholds live in configs/ with a hash). `version` of a loaded file is its
`version` and the first 12 hex of the sha256 of its bytes, like QA's
`threshold_version`.

Kinematic thresholds sit at quantile `kinematic_quantile` of the clean episodes,
dynamic ones at `dynamic_quantile` of the episodes whose replay succeeded (design
6.3: p99). A kinematic failure rejects the episode and a dynamic one only flags
it, which is why the two quantiles are separate keys.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, get_args

import numpy as np
import yaml
from flywheel.contracts.artifacts import ActionDimension, ActionLayout
from flywheel.data.config import (
    ConfigError,
    Embodiment,
    _exact_keys,
    _integer,
    _mapping,
    _number,
    _parse,
    _read,
    _text,
    default_embodiment,
)
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.replay_check.dynamic import ReplayOutcome
from flywheel.data.replay_check.kinematic import (
    ANGLE,
    Joint,
    correlations,
    joints_of,
    past_limits,
    spread_ratios,
    tolerance_key,
    tolerance_of,
)

REPLAY_YAML = Path("configs/data/replay.yaml")
VERSION = "replay-2"
# Not calibrated: clean timestamps sit exactly on frame_index / fps (psi-data e78fb93),
# and half a period is where a stamp starts to name the next frame.
TIMESTAMP_TOLERANCE_FRAMES = 0.5
# A joint's action and state must cover this share of its range for correlation and spread to
# mean anything, and the state is looked for up to this many frames after its action (0.3 s on
# G1; qa.yaml action_state looks as far). Chosen on the tuning half of qa-split.yaml (DA-56).
MIN_MOVE = 0.02
MAX_LAG = 15
# qa.yaml joint_limits: the G1 layout rounds URDF limits to 5-6 digits.
LIMIT_FLOOR = 1e-5
# A joint whose action and state both move in fewer clean episodes gets no
# mapping threshold (psi-data's left hand moves in 2 of 99).
MIN_EPISODES = 10
# A mapping floor never sits above this: a flipped joint correlates negatively, and a
# higher floor only rejects sources that track a little more loosely than the clean
# set (tray S1's right elbow at 0.953 against psi-data's lowest 0.960, 4/11/2026).
MAPPING_CEILING = 0.5
KEYS = ("version", "calibration", "kinematic", "dynamic")
KINEMATIC_KEYS = (
    "quantile",
    "timestamp_tolerance_frames",
    "limit_tolerance",
    "unit_ratio",
    "min_move",
    "max_lag",
    "mapping_correlation",
)
DYNAMIC_KEYS = ("quantile", "state_error", "hand_event_offset_steps")
ARRAYS = ("action", "states")
# The tolerances a file may hold, for the units a dim of the contract may have: always the
# two in rad, the others only on a robot with a joint in that unit (a lift in metres).
UNITS = tuple(u for u in get_args(get_args(ActionDimension.model_fields["unit"].annotation)[0])
              if u != ANGLE)


@dataclass(frozen=True)
class ReplayThresholds:
    """What a kinematic or dynamic replay may show before it is an issue.

    Kinematic: `timestamp_tolerance_frames` |timestamp * fps - frame_index|;
    `limit_tolerance[array]` rad past a joint limit of the action layout, per array
    (action, states), and `[array + "_m"]` metres for a joint in metres, and so
    on for any other unit;
    `unit_ratio[group]` std(action) / std(state) of one joint;
    `mapping_correlation[dim]` the lowest correlation of a joint's action with its
    state, at most MAPPING_CEILING (a joint without an entry is not checked); `min_move`
    the share of its range a joint covers, in both arrays, for the last two to apply, and
    `max_lag` the frames a state may come after its action in the correlation.
    Dynamic: `state_error[group]` largest |replayed - recorded| state, rad;
    `hand_event_offset_steps` |replayed - recorded| step of a hand closing.
    `embodiment_id`: the robot they were calibrated on; a file that names none is from
    before DA-56, when every one was G1's.
    """

    version: str
    kinematic_quantile: float
    timestamp_tolerance_frames: float
    limit_tolerance: Mapping[str, float]
    unit_ratio: Mapping[str, float]
    min_move: float
    max_lag: int
    mapping_correlation: Mapping[str, float]
    dynamic_quantile: float
    state_error: Mapping[str, float]
    hand_event_offset_steps: int
    embodiment_id: str | None = None


def load_thresholds(path: Path = REPLAY_YAML) -> ReplayThresholds:
    """`configs/data/replay.yaml` as ReplayThresholds; a missing or unknown key raises."""
    raw = _read(path)
    data = _mapping(_parse(raw, path), str(path))
    named = ("embodiment_id",) if "embodiment_id" in data else ()
    _exact_keys(data, (*KEYS, *named), str(path))
    kin = _mapping(data["kinematic"], "kinematic")
    _exact_keys(kin, KINEMATIC_KEYS, "kinematic")
    _text(data["calibration"], "calibration")
    limits = _numbers(kin["limit_tolerance"], "kinematic.limit_tolerance")
    pairs = [tuple(tolerance_key(a, u) for a in ARRAYS) for u in UNITS]
    present = [k for pair in pairs if any(k in limits for k in pair) for k in pair]
    _exact_keys(dict(limits), (*ARRAYS, *present), "kinematic.limit_tolerance")
    digest = hashlib.sha256(raw).hexdigest()[:12]
    return ReplayThresholds(
        version=f"{_text(data['version'], 'version')}@{digest}",
        kinematic_quantile=_quantile(kin["quantile"], "kinematic.quantile"),
        timestamp_tolerance_frames=_number(
            kin["timestamp_tolerance_frames"], "kinematic.timestamp_tolerance_frames"
        ),
        limit_tolerance=limits,
        unit_ratio=_numbers(kin["unit_ratio"], "kinematic.unit_ratio"),
        min_move=_number(kin["min_move"], "kinematic.min_move"),
        max_lag=_integer(kin["max_lag"], "kinematic.max_lag"),
        mapping_correlation=_numbers(kin["mapping_correlation"], "kinematic.mapping_correlation"),
        embodiment_id=_robot_of(data),
        **_dynamic(data),
    )


def keep_dynamic(th: ReplayThresholds, path: Path) -> ReplayThresholds:
    """`th` with the dynamic part of the file at `path`, whatever the version of the file: a
    simulator replayed the episodes it came from, and not those `th` was calibrated on."""
    data = _mapping(_parse(_read(path), path), str(path))
    if "dynamic" not in data:
        raise ConfigError(f"{path}: no dynamic thresholds")
    if (robot := _robot_of(data)) != th.embodiment_id:
        raise ConfigError(f"{path} is of {robot}, not of {th.embodiment_id}")
    return replace(th, **_dynamic(data))


def _robot_of(data: dict[str, Any]) -> str:
    if "embodiment_id" in data:
        return _text(data["embodiment_id"], "embodiment_id")
    return default_embodiment().embodiment_id


def _dynamic(data: dict[str, Any]) -> dict[str, Any]:
    dyn = _mapping(data["dynamic"], "dynamic")
    _exact_keys(dyn, DYNAMIC_KEYS, "dynamic")
    return {
        "dynamic_quantile": _quantile(dyn["quantile"], "dynamic.quantile"),
        "state_error": _numbers(dyn["state_error"], "dynamic.state_error"),
        "hand_event_offset_steps": _integer(
            dyn["hand_event_offset_steps"], "dynamic.hand_event_offset_steps"),
    }


def _numbers(value: Any, where: str) -> dict[str, float]:
    mapping = _mapping(value, where)
    return {str(k): _number(v, f"{where}.{k}") for k, v in mapping.items()}


def _quantile(value: Any, where: str) -> float:
    q = _number(value, where)
    if not 0.5 <= q <= 1.0:
        raise ConfigError(f"{where} must lie in [0.5, 1], got {q}")
    return q


def check_fits(th: ReplayThresholds, robot: Embodiment) -> None:
    """Refuse thresholds calibrated on another robot, or that lack what this one needs."""
    if th.embodiment_id != robot.embodiment_id:
        raise ConfigError(f"thresholds {th.version} are of {th.embodiment_id}, not of"
                          f" {robot.embodiment_id}; calibrate them on this robot")
    joints = joints_of(robot.action, robot.state, len(robot.action.dimensions))
    for j in joints:
        for array in ARRAYS:
            tolerance_of(th, array, j)
    known = {j.name for j in joints}
    if strange := [n for n in th.mapping_correlation if n not in known]:
        raise ConfigError(f"thresholds {th.version} name {strange[0]}, not a joint of this robot;"
                          " calibrate them on this robot")


def calibrate(
    outcomes: Sequence[ReplayOutcome] | None,
    quantile: float = 0.99,
    *,
    frames: Sequence[EpisodeFrames],
    layout: ActionLayout,
    state: ActionLayout | None = None,
    kinematic_quantile: float = 1.0,
    embodiment_id: str | None = None,
) -> ReplayThresholds:
    """Thresholds from clean episodes: dynamic ones at `quantile` of the outcomes whose
    replay succeeded, kinematic ones at `kinematic_quantile` of `frames`.

    Without `outcomes` - a robot no simulator replays - the dynamic part stays empty and
    only kinematic reports can be made with the result.
    """
    passed = [o for o in outcomes or () if o.success]
    if (outcomes is not None and not passed) or not frames:
        raise ValueError("calibration needs successful replays and clean frames")
    groups = sorted({g for o in passed for g in o.state_error_by_group})
    offsets = [abs(o.hand_event_offset_steps) for o in passed
               if o.hand_event_offset_steps is not None]
    kin = _kinematic(frames, layout, state, kinematic_quantile)
    return ReplayThresholds(
        version=f"{VERSION}@uncommitted",
        kinematic_quantile=kinematic_quantile,
        timestamp_tolerance_frames=TIMESTAMP_TOLERANCE_FRAMES,
        min_move=MIN_MOVE,
        max_lag=MAX_LAG,
        dynamic_quantile=quantile,
        state_error={
            g: _q([o.state_error_by_group[g] for o in passed if g in o.state_error_by_group],
                  quantile)
            for g in groups
        },
        hand_event_offset_steps=math.ceil(_q(offsets, quantile)) if offsets else 0,
        embodiment_id=embodiment_id,
        **kin,
    )


def _kinematic(
    frames: Sequence[EpisodeFrames], layout: ActionLayout, state: ActionLayout | None, q: float
) -> dict[str, Any]:
    joints = joints_of(layout, state, frames[0].states.shape[1])
    by_unit: dict[str, list[Joint]] = {ANGLE: []}
    for j in joints:
        by_unit.setdefault(j.unit, []).append(j)
    limit = {
        tolerance_key(array, unit): max(
            LIMIT_FLOOR,
            _q([float(past_limits(f, of_unit, array).max(initial=0.0)) for f in frames], q),
        )
        for unit, of_unit in by_unit.items()
        for array in ARRAYS
    }
    group = {j.name: j.group for j in joints}
    ratios: dict[str, list[float]] = {}
    corr: dict[str, list[float]] = {}
    for f in frames:
        by_group: dict[str, float] = {}
        for name, r in spread_ratios(f, by_unit[ANGLE], MIN_MOVE).items():
            by_group[group[name]] = max(by_group.get(group[name], 0.0), r)
        for g, r in by_group.items():
            ratios.setdefault(g, []).append(r)
        for name, c in correlations(f, joints, MIN_MOVE, MAX_LAG).items():
            corr.setdefault(name, []).append(c)
    return {
        "limit_tolerance": limit,
        "unit_ratio": {g: _q(v, q) for g, v in ratios.items()},
        "mapping_correlation": {
            j.name: min(_q(corr[j.name], 1.0 - q), MAPPING_CEILING)
            for j in joints
            if len(corr.get(j.name, ())) >= MIN_EPISODES
        },
    }


def dump_thresholds(th: ReplayThresholds, calibration: str) -> str:
    """replay.yaml text of calibrated thresholds; load_thresholds reads it back."""
    data = {
        "version": th.version.split("@")[0],
        "calibration": calibration,
        **({"embodiment_id": th.embodiment_id} if th.embodiment_id else {}),
        "kinematic": {
            "quantile": th.kinematic_quantile,
            "timestamp_tolerance_frames": th.timestamp_tolerance_frames,
            "limit_tolerance": _rounded(th.limit_tolerance, up=True),
            "unit_ratio": _rounded(th.unit_ratio, up=True),
            "min_move": th.min_move,
            "max_lag": th.max_lag,
            "mapping_correlation": _rounded(th.mapping_correlation, up=False),
        },
        "dynamic": {
            "quantile": th.dynamic_quantile,
            "state_error": _rounded(th.state_error, up=True),
            "hand_event_offset_steps": th.hand_event_offset_steps,
        },
    }
    return str(yaml.safe_dump(data, sort_keys=False, width=100))


def _q(values: Sequence[float], q: float) -> float:
    return float(np.quantile(np.asarray(values, dtype=np.float64), q))


def _rounded(values: Mapping[str, float], *, up: bool) -> dict[str, float]:
    """6 significant digits, rounded away from the clean data so that it still passes:
    up for a ceiling, down for a floor."""
    return {k: _round(v, up) for k, v in values.items()}


def _round(value: float, up: bool) -> float:
    if value == float(f"{value:.6g}"):  # nothing to round, zero included
        return value
    step = 10.0 ** (math.floor(math.log10(abs(value))) - 5)
    out = float(f"{(math.ceil if up else math.floor)(value / step) * step:.6g}")
    if up and out < value:
        out = float(f"{out + step:.6g}")
    if not up and out > value:
        out = float(f"{out - step:.6g}")
    return out
