"""Data defect injection logic for robot episodes (Design 27/10/2026 section 9.2)."""

import copy
import math
import random
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field

from flywheel.contracts.artifacts import ActionLayout, Defect, EpisodeMetadata
from flywheel.data.config import default_embodiment
from flywheel.data.inject.codes import DATA_DEFECT_CODES
from flywheel.data.inject.config import DataDefectConfig
from flywheel.data.replay_check.kinematic import Joint, joints_of

Parameters = dict[str, bool | float | int | str]


def limited_dims(layout: ActionLayout) -> tuple[int, ...]:
    """Action dims with limits, whatever they are measured in: G1's 0-30 and a lift."""
    return tuple(i for i, d in enumerate(layout.dimensions) if d.limit_low is not None)


def angle_dims(layout: ActionLayout) -> tuple[int, ...]:
    """Action dims in rad: what degrees could be mistaken for. G1's 0-30 and heading 35."""
    return tuple(i for i, d in enumerate(layout.dimensions) if d.unit == "rad")


def turning_joints(layout: ActionLayout) -> tuple[int, ...]:
    """Joints that turn: a `joint_jump` is so many rad, which means nothing on a lift."""
    angles = set(angle_dims(layout))
    return tuple(i for i in limited_dims(layout) if i in angles)


# A joint is told to move when its action covers this share of its range: under it, a state
# that stands still or comes late is no fault anyone could see.
MOVE = 0.01


class NotApplicable(ValueError):
    """The episode has nothing this defect kind can change; pick another episode."""


@dataclass
class EpisodeData:
    episode_id: str
    timestamps_state: list[float]
    timestamps_image: list[float]
    states: list[list[float]]
    actions: list[list[float]]
    images: list[str] = field(default_factory=list)
    instruction: str = "pick object from table 1 and place on table 2"
    sim_success: bool = True
    seed: int | None = 1000  # condition seed; psi-data records none
    meta: EpisodeMetadata = field(default_factory=EpisodeMetadata)


# Per-frame lists of an episode: one entry per parquet row in LeRobot, where images
# live in the video and a frame is a row (DA-03 reader).
FRAME_FIELDS = ("timestamps_state", "timestamps_image", "states", "actions", "images")


def _keep_frames(ep: EpisodeData, keep: list[int]) -> None:
    for name in FRAME_FIELDS:
        values = getattr(ep, name)
        setattr(ep, name, [values[i] for i in keep])


def _join(values: list[int]) -> str:
    """Encode an index list as a scalar, since contract parameters hold scalars only."""
    return ",".join(str(v) for v in values)


def _defect(ep: EpisodeData, kind: str, parameters: Parameters) -> Defect:
    """Build the manifest entry for a defect injected into `ep`.

    The design code goes in `code`; the kind stays in `parameters["kind"]`. Nothing is
    written on the episode: the answer lives only in the DefectManifest (design 9.2).
    """
    code = DATA_DEFECT_CODES[kind]
    return Defect(target_ref=ep.episode_id, code=code, parameters={"kind": kind, **parameters})


class DataDefectInjector:
    """Injects the 13 data defects of DATA_DEFECT_CODES into episodes.

    An injector raises NotApplicable instead of listing a defect it cannot apply.
    """

    def __init__(
        self,
        config: DataDefectConfig | None = None,
        rng_seed: int = 42,
        layout: ActionLayout | None = None,
        state_layout: ActionLayout | None = None,
    ):
        self.config = config or DataDefectConfig()
        self.rng = random.Random(rng_seed)
        # With a layout, action defects skip masked dims and dims the layout does not name.
        self.layout = layout
        # Which dims are joints or angles comes from a layout in any case: G1's without one.
        self.dims = layout or default_embodiment().action
        # Names the state columns; without one they stand under the index of their action.
        self.state_layout = state_layout

    def _limits(self, dim: int) -> tuple[float, float] | None:
        """Joint limits of an action dim: from the layout, else +-pi without a layout."""
        if self.layout is None:
            return (-math.pi, math.pi)
        d = self.layout.dimensions[dim]
        if d.limit_low is None or d.limit_high is None:
            return None
        return (d.limit_low, d.limit_high)

    def _choose_dim(
        self,
        ep: EpisodeData,
        dims: tuple[int, ...],
        kind: str,
        qualifies: Callable[[int, list[float]], bool] = lambda dim, col: True,
    ) -> int:
        """Pick one action dim among `dims` that exists and qualifies on this episode."""
        width = len(ep.actions[0]) if ep.actions else 0
        if self.layout is not None:
            named = self.layout.dimensions
            width = min(width, len(named))
            dims = tuple(d for d in dims if d < width and not named[d].masked)
        eligible = [d for d in dims if d < width and qualifies(d, [a[d] for a in ep.actions])]
        if not eligible:
            raise NotApplicable(f"{kind}: no eligible action dimension")
        return self.rng.choice(eligible)

    def inject_drop_frames(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        # A dropped frame is a missing row: every per-frame list loses it.
        rate = self.config.drop_frames_rate
        count = len(ep.images)
        dropped = [i for i in range(1, count) if self.rng.random() < rate]
        if not dropped:
            if count <= 2:
                raise NotApplicable("drop_frames needs more than two images")
            dropped = [1]
        new_ep = copy.deepcopy(ep)
        _keep_frames(new_ep, [i for i in range(count) if i not in set(dropped)])
        return new_ep, _defect(
            new_ep,
            "drop_frames",
            {"dropped_count": len(dropped), "indices": _join(dropped[:5])},
        )

    def inject_timestamp_sync_offset(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        # Image times are fixed by the video; the state timestamp column moves.
        if not ep.timestamps_state:
            raise NotApplicable("timestamp_sync_offset needs state timestamps")
        new_ep = copy.deepcopy(ep)
        offset = self.config.timestamp_offset_seconds
        new_ep.timestamps_state = [ts + offset for ts in new_ep.timestamps_state]
        return new_ep, _defect(
            new_ep,
            "timestamp_sync_offset",
            {"offset_seconds": offset},
        )

    def inject_joint_jump(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        dim = self._choose_dim(ep, turning_joints(self.dims), "joint_jump")
        new_ep = copy.deepcopy(ep)
        mag = self.config.joint_jump_magnitude
        step = len(new_ep.actions) // 2
        new_ep.actions[step][dim] += mag
        return new_ep, _defect(
            new_ep,
            "joint_jump",
            {"step": step, "dimension": dim, "magnitude": mag},
        )

    def inject_joint_limit_exceeded(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        dim = self._choose_dim(
            ep,
            limited_dims(self.dims),
            "joint_limit_exceeded",
            lambda d, col: self._limits(d) is not None,
        )
        low, high = self._limits(dim) or (-math.pi, math.pi)
        # Past the high limit by (factor - 1) of the joint range.
        exceeded = high + (self.config.joint_limit_excess_factor - 1) * (high - low)
        new_ep = copy.deepcopy(ep)
        for a in new_ep.actions:
            a[dim] = exceeded
        return new_ep, _defect(
            new_ep,
            "joint_limit_exceeded",
            {"dimension": dim, "limit_low": low, "limit_high": high, "exceeded_value": exceeded},
        )

    def inject_nan_values(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        width = len(ep.actions[0]) if ep.actions else 0
        dim = self._choose_dim(
            ep, tuple(range(width)), "nan_values", lambda d, col: not math.isnan(col[len(col) // 2])
        )
        new_ep = copy.deepcopy(ep)
        step = len(new_ep.actions) // 2
        new_ep.actions[step][dim] = float("nan")
        return new_ep, _defect(
            new_ep,
            "nan_values",
            {"step": step, "dimension": dim, "type": "nan"},
        )

    def inject_unit_deg_rad(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        # Scaling a dim that is all zero changes nothing, so only nonzero angle dims qualify.
        dim = self._choose_dim(
            ep,
            angle_dims(self.dims),
            "unit_deg_rad",
            lambda d, col: any(v != 0 for v in col),
        )
        new_ep = copy.deepcopy(ep)
        scale = self.config.unit_deg_rad_scale
        for a in new_ep.actions:
            a[dim] *= scale
        return new_ep, _defect(
            new_ep,
            "unit_deg_rad",
            {"dimension": dim, "scale": scale},
        )

    def inject_action_sign_flip(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        width = len(ep.actions[0]) if ep.actions else 0
        dim = self._choose_dim(
            ep, tuple(range(width)), "action_sign_flip", lambda d, col: statistics.pstdev(col) > 0
        )
        new_ep = copy.deepcopy(ep)
        for a in new_ep.actions:
            a[dim] = -a[dim]
        return new_ep, _defect(
            new_ep,
            "action_sign_flip",
            {"dimension": dim},
        )

    def inject_corrupted_success_label(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        # Design 9.2: a broken episode still labelled a success. The robot halts at the
        # cut, action and state held to the end, before the task can finish; the episode
        # keeps its length (and its video's frame count) and its success label. psi-data's
        # teleop demos are all labelled successful by being in the authors' set.
        if ep.sim_success is not True:
            raise NotApplicable("corrupted_success_label needs an episode labelled a success")
        count = len(ep.actions)
        kept = max(1, math.floor(count * self.config.success_label_keep_fraction))
        if kept >= count:
            raise NotApplicable("corrupted_success_label: episode too short to halt")
        new_ep = copy.deepcopy(ep)
        for name in ("actions", "states"):
            values = getattr(new_ep, name)
            setattr(new_ep, name, values[:kept] + [list(values[kept - 1])] * (count - kept))
        if (new_ep.actions, new_ep.states) == (ep.actions, ep.states):
            raise NotApplicable("corrupted_success_label: the robot does not move after the cut")
        return new_ep, _defect(
            new_ep,
            "corrupted_success_label",
            {"label": "success", "frozen_from": kept, "frames": count},
        )

    def inject_wrong_task_instruction(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        if ep.instruction == self.config.corrupted_prompt:
            raise NotApplicable("wrong_task_instruction: episode already has the wrong prompt")
        new_ep = copy.deepcopy(ep)
        new_ep.instruction = self.config.corrupted_prompt
        return new_ep, _defect(
            new_ep,
            "wrong_task_instruction",
            {"instruction": self.config.corrupted_prompt},
        )

    def inject_duplicate_episode(
        self, ep: EpisodeData, dup_id: str | None = None
    ) -> tuple[EpisodeData, Defect]:
        new_ep = copy.deepcopy(ep)
        new_ep.episode_id = dup_id or f"{ep.episode_id}_dup"
        return new_ep, _defect(
            new_ep,
            "duplicate_episode",
            {"original_id": ep.episode_id},
        )

    def inject_holdout_seed_leak(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        low, high = self.config.holdout_seed_range
        if ep.seed is not None and low <= ep.seed <= high:
            raise NotApplicable("holdout_seed_leak: seed is already in the holdout range")
        new_ep = copy.deepcopy(ep)
        leaked_seed = self.rng.randint(low, high)
        new_ep.seed = leaked_seed
        return new_ep, _defect(
            new_ep,
            "holdout_seed_leak",
            {"leaked_seed": leaked_seed, "holdout_low": low, "holdout_high": high},
        )

    def _joints(self, ep: EpisodeData) -> list[Joint]:
        width = len(ep.states[0]) if ep.states else 0
        return joints_of(self.dims, self.state_layout, width)

    def inject_state_frozen(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        # A driver repeats its last reading: the states of one group hold for a while and
        # the action goes on. The window is one in which that group was told to move.
        rows = len(ep.states)
        if rows < 3:
            raise NotApplicable("state_frozen: episode too short")
        step = statistics.median(
            b - a for a, b in zip(ep.timestamps_state, ep.timestamps_state[1:], strict=False))
        frames = round(self.config.state_frozen_seconds / step) if step > 0 else rows
        frames = min(max(2, frames), rows)
        groups: dict[str, list[Joint]] = {}
        for j in self._joints(ep):
            groups.setdefault(j.group, []).append(j)
        windows = [
            (group, start)
            for group, joints in groups.items()
            for start in range(0, rows - frames + 1, max(1, frames // 4))
            if any(_covers(ep.actions, j.action, start, frames) > MOVE * (j.high - j.low)
                   and _covers(ep.states, j.state, start, frames) > 0 for j in joints)
        ]
        if not windows:
            raise NotApplicable("state_frozen: no group is told to move for long enough")
        group, start = self.rng.choice(windows)
        new_ep = copy.deepcopy(ep)
        for row in new_ep.states[start + 1:start + frames]:
            for j in groups[group]:
                row[j.state] = ep.states[start][j.state]
        return new_ep, _defect(
            new_ep, "state_frozen", {"group": group, "start": start, "frames": frames})

    def inject_action_state_lag(self, ep: EpisodeData) -> tuple[EpisodeData, Defect]:
        # Every state is stamped some frames late; the first reading stands until then.
        low, high = self.config.state_lag_frames
        by, rows = self.rng.randint(low, high), len(ep.states)
        if not any(min(_covers(ep.actions, j.action, 0, rows), _covers(ep.states, j.state, 0, rows))
                   > MOVE * (j.high - j.low) for j in self._joints(ep)):
            raise NotApplicable("action_state_lag: no joint moves")
        new_ep = copy.deepcopy(ep)
        new_ep.states = [list(ep.states[max(0, i - by)]) for i in range(rows)]
        return new_ep, _defect(new_ep, "action_state_lag", {"lag_frames": by})


def _covers(rows: list[list[float]], dim: int, start: int, count: int) -> float:
    column = [row[dim] for row in rows[start:start + count]]
    return max(column) - min(column)
