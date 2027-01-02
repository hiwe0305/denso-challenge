"""Configuration of the data lane."""

from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from flywheel.contracts.artifacts import ActionLayout

# 03 section 8.1: $FW_ROOT, by default ./fwdata, holds sources, releases and runs.
DEFAULT_STORE = Path("fwdata")


def store_root() -> Path:
    """The store root: $FW_ROOT when set, else ./fwdata, as an absolute path."""
    return Path(os.environ.get("FW_ROOT") or DEFAULT_STORE).resolve()


# --- QA thresholds: configs/data/qa.yaml (DA-03 AC 3) ---------------------------------
#
# Every key is required and no key has a default here: a threshold the file does not
# name is an error, not a value the code guesses (spec 4.4, design 10: thresholds live
# in configs/ with a hash). `threshold_version` of every QAReport is the file's
# `version` and the first 12 hex of the sha256 of the bytes that were parsed.

QADecision = Literal["pass", "flag", "quarantine", "reject"]
FAIL_ACTIONS = ("flag", "quarantine", "reject")
D_CODES = tuple(f"D{i}" for i in range(1, 9))
WHEN_MISSING = ("skip", "flag")
LINEAGE_FIELDS = ("source_id", "license", "seed", "generator_version", "parent_id")
# Checks run on every episode; a source adds its own from `source_checks`.
COMMON_CHECKS = (
    "timestamp_monotonic",
    "timestamp_step",
    "frame_index_contiguous",
    "image_state_sync",
    "finite_values",
    "joint_limits",
    "action_jump",
    "state_frozen",
    "lineage",
    "replay_kinematic",
    "replay_dynamic",
    "split_seed",
    "duplicate_episode",
)
SOURCE_CHECKS = ("video_rows_match", "task_instruction", "task_success", "replay_success",
                 "action_state_lag", "task_listed")
# Checks with one threshold per action group, each in a section of its own.
GROUP_CHECKS = ("action_jump", "action_state_lag")
# What a kinematic replay can find (replay_check.kinematic), each judged as a check of its own
# under the D-code of its cause (design 10, 2/1/2027).
KINEMATIC_ISSUES = ("timestamp_offset", "joint_limit", "unit_deg_rad", "joint_mapping")
REPLAY_CHECKS = ("replay_kinematic", "replay_dynamic", "task_success", "replay_success")
DATASET_CHECKS = ("stats_json", "episodes_stats")


class ConfigError(ValueError):
    """A QA config that is missing a key, has an unknown one, or a value of the wrong kind."""


@dataclass(frozen=True)
class CheckRule:
    code: str  # design 10 D-code; "" when `codes` has one per issue
    threshold: float  # fails when the measured value is above it; unused by GROUP_CHECKS
    on_fail: QADecision
    when_missing: str | None = None  # replay checks: "skip" or "flag" without a ReplayReport
    codes: dict[str, str] = field(default_factory=dict)  # replay_kinematic: issue -> D-code


@dataclass(frozen=True)
class QAConfig:
    version: str
    sha256: str  # of the qa.yaml bytes parsed
    min_frames: int
    checks: dict[str, CheckRule]  # every name of COMMON_CHECKS, SOURCE_CHECKS, DATASET_CHECKS
    action_jump: dict[str, float]  # action group -> largest |a[t+1] - a[t]| of a clean demo
    action_jump_quantile: float
    action_jump_calibration: str  # where the action_jump thresholds were measured
    action_jump_wrapped: tuple[str, ...]  # groups that are angles: jumps go the short way
    min_move: float  # share of its range a joint must move to be compared with its state
    max_lag: int  # largest lag looked for, frames
    min_correlation: float  # a joint under it at every lag has none
    lag: dict[str, float | None]  # group of joints -> frames of a clean demo, None: unknown
    lag_tolerance: dict[str, float | None]  # at lag_quantile of the distances of clean demos
    lag_quantile: float
    source_checks: dict[str, tuple[str, ...]]  # source_detail -> extra checks
    task_instructions: dict[str, tuple[str, ...]]  # source_detail -> sentences it may hold
    lineage_required: dict[str, tuple[str, ...]]  # source_detail -> fields an episode needs
    groups: tuple[str, ...]  # action group of each dim, from the ActionLayout
    limits: tuple[tuple[float, float] | None, ...]  # per dim, None: the layout has none
    units: tuple[str | None, ...]  # per dim, as the layout declares them
    train_seeds: tuple[int, int]  # [start, stop) of the train range of the SplitPlan
    action: ActionLayout
    state: ActionLayout | None  # None: states are paired with the action by index

    @property
    def threshold_version(self) -> str:
        return f"{self.version}@{self.sha256[:12]}"


def load_qa_config(
    path: Path, layout: ActionLayout, split_plan: Path, state: ActionLayout | None = None
) -> QAConfig:
    """Read qa.yaml; the action layout gives groups and joint limits, the state layout which
    state measures which joint, the SplitPlan the train seed range
    (configs/splits/default.yaml)."""
    raw = _read(path)
    data = _mapping(_parse(raw, path), str(path))
    _exact_keys(data, ("version", "min_frames", "checks", "action_jump", "action_state",
                       "source_checks", "task_instructions", "lineage_required"), str(path))
    checks_raw = _mapping(data["checks"], "checks")
    _exact_keys(checks_raw, (*COMMON_CHECKS, *SOURCE_CHECKS, *DATASET_CHECKS), "checks")
    checks = {name: _rule(name, value) for name, value in checks_raw.items()}
    jump = _mapping(data["action_jump"], "action_jump")
    _exact_keys(jump, ("quantile", "calibration", "wrapped", "thresholds"), "action_jump")
    groups = tuple(dim.group for dim in layout.dimensions)
    thresholds = _mapping(jump["thresholds"], "action_jump.thresholds")
    _exact_keys(thresholds, tuple(dict.fromkeys(groups)), "action_jump.thresholds")
    follow = _mapping(data["action_state"], "action_state")
    _exact_keys(follow, ("calibration", "min_move", "max_lag", "min_correlation",
                         "lag_quantile", "lag", "lag_tolerance"), "action_state")
    _text(follow["calibration"], "action_state.calibration")
    jointed = tuple(dict.fromkeys(d.group for d in layout.dimensions
                                  if d.limit_low is not None and not d.masked))
    lag, tolerance = (_lags(follow[k], jointed, f"action_state.{k}")
                      for k in ("lag", "lag_tolerance"))
    if odd := [g for g in jointed if (lag[g] is None) != (tolerance[g] is None)]:
        raise ConfigError(f"action_state: {odd[0]} has a lag or a lag_tolerance, not both")
    sources = _mapping(data["source_checks"], "source_checks")
    tasks = _mapping(data["task_instructions"], "task_instructions")
    _exact_keys(tasks, tuple(sources), "task_instructions")
    lineage = _mapping(data["lineage_required"], "lineage_required")
    _exact_keys(lineage, tuple(sources), "lineage_required")
    return QAConfig(
        version=_text(data["version"], "version"),
        sha256=hashlib.sha256(raw).hexdigest(),
        min_frames=_integer(data["min_frames"], "min_frames"),
        checks=checks,
        action_jump={g: _number(v, f"action_jump.thresholds.{g}") for g, v in thresholds.items()},
        action_jump_quantile=_number(jump["quantile"], "action_jump.quantile"),
        action_jump_calibration=_text(jump["calibration"], "action_jump.calibration"),
        action_jump_wrapped=_names(jump["wrapped"], groups, "action_jump.wrapped"),
        min_move=_number(follow["min_move"], "action_state.min_move"),
        max_lag=_integer(follow["max_lag"], "action_state.max_lag"),
        min_correlation=_number(follow["min_correlation"], "action_state.min_correlation"),
        lag=lag,
        lag_tolerance=tolerance,
        lag_quantile=_number(follow["lag_quantile"], "action_state.lag_quantile"),
        source_checks={s: _names(v, SOURCE_CHECKS, f"source_checks.{s}")
                       for s, v in sources.items()},
        task_instructions={s: _sentences(v, f"task_instructions.{s}") for s, v in tasks.items()},
        lineage_required={s: _names(v, LINEAGE_FIELDS, f"lineage_required.{s}")
                          for s, v in lineage.items()},
        groups=groups,
        limits=tuple(
            None if d.limit_low is None or d.limit_high is None else (d.limit_low, d.limit_high)
            for d in layout.dimensions
        ),
        units=tuple(d.unit for d in layout.dimensions),
        train_seeds=load_train_seeds(split_plan),
        action=layout,
        state=state,
    )


def load_layout(embodiment: Path) -> ActionLayout:
    """The `action_layout` of an embodiment config (configs/embodiments/g1.yaml)."""
    data = _mapping(_parse(_read(embodiment), embodiment), str(embodiment))
    if "action_layout" not in data:
        raise ConfigError(f"{embodiment}: no action_layout")
    return ActionLayout.model_validate(data["action_layout"])


# --- Robots: configs/embodiments/<robot>.yaml (DA-56) ---------------------------------

G1 = Path(__file__).resolve().parents[5] / "configs" / "embodiments" / "g1.yaml"
# Columns of LeRobot v2.1 that are not the robot's: a robot column cannot take their name.
RESERVED_COLUMNS = ("timestamp", "frame_index", "episode_index", "index", "next.done",
                    "task_index")


@dataclass(frozen=True)
class Embodiment:
    """What the lane knows of a robot: its two arrays, dim by dim, and where they are stored.

    Action and state are paired by dimension name. A file without `state_layout` names no
    state dim, and its states are paired with the action by index, as far as they go.
    """

    embodiment_id: str  # what the robot's Episodes carry
    action: ActionLayout
    state: ActionLayout | None
    states_column: str = "states"
    action_column: str = "action"


def load_embodiment(path: Path) -> Embodiment:
    """An embodiment file; one the checks could not work with raises ConfigError.

    Every dim that is not masked declares its unit, since limits alone do not make an
    angle. A state dim of the same name as an action dim has the same unit, and when
    states are named at least one joint (an action dim with limits) is among them.
    """
    data = _mapping(_parse(_read(path), path), str(path))
    action = load_layout(path)
    _check_units(action, f"{path}: action_layout")
    state = None
    if "state_layout" in data:
        state = ActionLayout.model_validate(data["state_layout"])
        _check_units(state, f"{path}: state_layout")
        units = {d.name: d.unit for d in state.dimensions}
        for d in action.dimensions:
            if units.get(d.name, d.unit) != d.unit:
                raise ConfigError(f"{path}: {d.name} is in {d.unit!r} in the action and"
                                  f" {units[d.name]!r} in the state")
        if not any(d.limit_low is not None and d.name in units for d in action.dimensions):
            raise ConfigError(f"{path}: state_layout names no joint of the action_layout, so"
                              " no action could be checked against its state")
    columns = _mapping(data.get("columns", {"states": "states", "action": "action"}), "columns")
    _exact_keys(columns, ("states", "action"), f"{path}: columns")
    names = [_text(columns[k], f"{path}: columns.{k}") for k in ("states", "action")]
    if names[0] == names[1]:
        raise ConfigError(f"{path}: states and action are the same column {names[0]!r}")
    if taken := [n for n in names if n in RESERVED_COLUMNS]:
        raise ConfigError(f"{path}: column {taken[0]!r} belongs to LeRobot, not to the robot")
    return Embodiment(_text(data.get("embodiment_id"), f"{path}: embodiment_id"), action, state,
                      *names)


@lru_cache(maxsize=1)
def default_embodiment() -> Embodiment:
    """The robot of every dataset before DA-56, used where a caller names none: G1."""
    return load_embodiment(G1)


def _check_units(layout: ActionLayout, where: str) -> None:
    undeclared = [d.name for d in layout.dimensions if d.unit is None and not d.masked]
    if undeclared:
        raise ConfigError(f"{where}: no unit declared for {', '.join(undeclared)}")


def load_train_seeds(split_plan: Path) -> tuple[int, int]:
    """[start, stop) of the train seed range of a SplitPlan."""
    data = _mapping(_parse(_read(split_plan), split_plan), str(split_plan))
    try:
        train = data["seed_ranges"]["train"]
        return int(train["start"]), int(train["stop"])
    except (KeyError, TypeError) as error:
        raise ConfigError(f"{split_plan}: no seed_ranges.train start and stop") from error


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise ConfigError(f"{path}: cannot be read: {error}") from error


def _parse(raw: bytes, path: Path) -> Any:
    try:
        return yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as error:
        raise ConfigError(f"{path}: not YAML: {error}") from error


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping, got {type(value).__name__}")
    return value


def _exact_keys(data: dict[str, Any], expected: tuple[str, ...], where: str) -> None:
    missing = [k for k in expected if k not in data]
    unknown = [k for k in data if k not in expected]
    if missing or unknown:
        raise ConfigError(f"{where}: missing {missing}, unknown {unknown}")


def _rule(name: str, value: Any) -> CheckRule:
    rule = _mapping(value, f"checks.{name}")
    by_group = name in GROUP_CHECKS
    by_issue = name == "replay_kinematic"
    keys = ("codes" if by_issue else "code", "on_fail") + (() if by_group else ("threshold",))
    keys += ("when_missing",) if name in REPLAY_CHECKS else ()
    _exact_keys(rule, keys, f"checks.{name}")
    codes: dict[str, str] = {}
    if by_issue:
        given = _mapping(rule["codes"], f"checks.{name}.codes")
        _exact_keys(given, KINEMATIC_ISSUES, f"checks.{name}.codes")
        codes = {issue: _d_code(given[issue], f"checks.{name}.codes.{issue}")
                 for issue in KINEMATIC_ISSUES}
    code = "" if by_issue else _d_code(rule["code"], f"checks.{name}.code")
    action = rule["on_fail"]
    if action not in FAIL_ACTIONS:
        raise ConfigError(f"checks.{name}.on_fail {action!r} is not one of {FAIL_ACTIONS}")
    missing = rule.get("when_missing")
    if name in REPLAY_CHECKS and missing not in WHEN_MISSING:
        raise ConfigError(f"checks.{name}.when_missing {missing!r} is not one of {WHEN_MISSING}")
    where = f"checks.{name}.threshold"
    threshold = 0.0 if by_group else _number(rule["threshold"], where)
    return CheckRule(code, threshold, cast(QADecision, action), missing, codes)


def _d_code(value: Any, where: str) -> str:
    code = _text(value, where)
    if code not in D_CODES:
        raise ConfigError(f"{where} {code!r} is not one of {D_CODES} (design 10)")
    return code


def _names(value: Any, allowed: tuple[str, ...], where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where} must be a list of names")
    unknown = [v for v in value if v not in allowed]
    if unknown:
        raise ConfigError(f"{where}: {unknown} not among {allowed}")
    return tuple(value)


def _lags(value: Any, groups: tuple[str, ...], where: str) -> dict[str, float | None]:
    """Frames per group of joints; null where the clean episodes did not show any."""
    mapping = _mapping(value, where)
    _exact_keys(mapping, groups, where)
    return {g: None if v is None else _number(v, f"{where}.{g}") for g, v in mapping.items()}


def one_line(sentence: str) -> str:
    """A task sentence with its spaces evened out: psi-data's start with one."""
    return " ".join(sentence.split())


def _sentences(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"{where} must list at least one task sentence")
    return tuple(one_line(_text(v, where)) for v in value)


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where} must be a non-empty string")
    return value


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigError(f"{where} must be a finite number, got {value!r}")
    return float(value)


def _integer(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where} must be an integer, got {value!r}")
    return value
