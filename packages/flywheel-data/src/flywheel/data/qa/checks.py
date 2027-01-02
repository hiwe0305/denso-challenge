"""Tier 4 (QA) of the robot sources: one QAReport per episode (DA-03 AC 3).

The checks are the rows of spec 4.4, each split into what one number can say, plus
the source checks of design 6.3. Every check carries the D-code of design 10 its
failure belongs to, and every threshold and every action on failure comes from
`configs/data/qa.yaml` (`flywheel.data.config.load_qa_config`), never from here.

    timestamp_monotonic     D2  steps where timestamp does not increase
    timestamp_step          D2  largest |dt * fps - 1|, in control periods
    frame_index_contiguous  D2  rows whose frame_index is not 0, 1, ..., T-1
    image_state_sync        D2  largest |video frames - rows| over the cameras
    finite_values           D1  NaN or Inf values in timestamp, states, action
    joint_limits            D3  largest step past a joint limit of the action layout
                                (rad, or m for a linear joint)
    action_jump.<group>     D3  largest |a[t+1] - a[t]| of the group, against a clean demo
    state_frozen            D2  most steps in a row a joint's state repeats exactly once
                                its action has left (flywheel.data.qa.action_state)
    lineage                 D6  lineage fields the source needs that the episode lacks
    replay_kinematic.<issue>    issues of that kind in a kinematic ReplayReport (DA-17), under
                                the code of their cause (`codes` of qa.yaml): D2 for
                                timestamp_offset, D3 for joint_limit and unit_deg_rad, D7
                                for joint_mapping
    replay_dynamic          D7  issues of a dynamic ReplayReport
    split_seed              D5  1 when the condition seed lies outside the train range
    duplicate_episode       D5  1 when an earlier episode of the source has the same states
                                and action (flywheel.data.qa.duplicates)
  by source (`source_checks` of qa.yaml):
    video_rows_match        D2  psi-data: largest |video frames - rows|, exactly 0
    task_instruction        D6  psi-data: 1 when the episode has no task sentence
    task_listed             D6  1 when the sentence is not one the source declares
                                (`task_instructions` of qa.yaml). Two declared sentences
                                swapped between episodes are not seen
    task_success            D6  0 when a replay of the episode succeeded, 1 when it failed
    action_state_lag.<group> D2 |frames the state comes after the action - those of a clean
                                demo| of the group's joints
    replay_success          D8  generated: the same, for the rollout replayed in sim

Design 10 has no code for missing lineage; D6 (wrong labels) is the nearest, since
lineage is what the episode's metadata says about itself.

The decision is the worst action of the failed checks: reject over quarantine over
flag over pass. Each failed check gives a reason with its code, value and
threshold. A replay check without a ReplayReport does what its `when_missing`
says: `skip` leaves it out of the report, `flag` fails it. `fw data qa` runs the
kinematic replay itself, so only a robot without thresholds misses it. An episode of fewer
than `min_frames` frames is rejected with that reason and no other check runs;
nothing raises on data. Checks that need finite numbers are left out when
`finite_values` has already rejected the episode.

`dataset_checks` covers D4, which belongs to a dataset, not to an episode: the
stats files a LeRobot dataset ships against stats recomputed from its own
parquet. The recompute is SIMPLE's `stats_block` in float32 and in float64, as the
export checklist runs it (`PRECISIONS`): SIMPLE computes `states` in float64 and
`action` in float32, and a float32-only recompute put psi-data e78fb93 3.63e-4 and
tray S1 7.67e-4 off their right `states` stats (docs/g0/export-v21.md section 4,
finding 2).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from flywheel.contracts.artifacts import Episode, QACheck, QAReport, ReplayReport
from flywheel.data.config import (
    Embodiment,
    QAConfig,
    QADecision,
    default_embodiment,
    one_line,
)
from flywheel.data.export.checklist import PRECISIONS
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.ingest.sources import EpisodeLineage
from flywheel.data.inject.stats import stats_block
from flywheel.data.qa.action_state import group_lags, longest_freeze
from flywheel.data.replay_check.kinematic import joints_of
from numpy.typing import NDArray

SEVERITY: dict[str, int] = {"pass": 0, "flag": 1, "quarantine": 2, "reject": 3}
STATS = ("mean", "std", "min", "max")
DESCRIBE = {
    "timestamp_monotonic": "steps where timestamp does not increase",
    "timestamp_step": "largest |dt*fps - 1| in control periods",
    "frame_index_contiguous": "rows whose frame_index is not 0..T-1",
    "image_state_sync": "largest |video frames - rows|",
    "finite_values": "NaN or Inf values",
    "joint_limits": "largest step past a joint limit ({unit})",
    "action_jump": "largest |a[t+1] - a[t]|",
    "state_frozen": "steps the state repeats exactly once the action has left",
    "action_state_lag": "|frames of lag - clean lag|",
    "lineage": "missing lineage fields",
    "replay_kinematic": "kinematic replay issues",
    "replay_dynamic": "dynamic replay issues",
    "split_seed": "condition seed outside the train range",
    "duplicate_episode": "same states and action as an earlier episode",
    "video_rows_match": "largest |video frames - rows|",
    "task_instruction": "episode without a task sentence",
    "task_listed": "task sentence the source does not declare",
    "task_success": "replay of the episode failed",
    "replay_success": "replayed rollout failed",
    "stats_json": "largest |shipped - recomputed| in meta/stats.json",
    "episodes_stats": "largest |shipped - recomputed| in meta/episodes_stats.jsonl",
}


@dataclass(frozen=True)
class Outcome:
    """One check as run: the contract's QACheck and why it failed, if it did."""

    check: QACheck
    action: QADecision
    reason: str | None


def run_qa(
    frames: EpisodeFrames,
    episode: Episode,
    replay: ReplayReport | Sequence[ReplayReport] | None,
    cfg: QAConfig,
    *,
    fps: float,
    lineage: EpisodeLineage | None = None,
    first: Mapping[int, int] | None = None,
    no_replay: str = "",
) -> QAReport:
    """The QAReport of one episode. `fps` is the dataset's (meta/info.json); `lineage`
    is what ingest read from the episode's flywheel block (SourceRecord.lineage); `first`
    is `first_of_each` over the episodes of the source, and without it the report holds no
    `duplicate_episode`, since one episode cannot tell. `no_replay` says why there is no
    kinematic replay, for the reason of the episode it flags."""
    reports = [replay] if isinstance(replay, ReplayReport) else list(replay or [])
    for report in reports:
        if report.episode_id != episode.episode_id:
            raise ValueError(
                f"ReplayReport of {report.episode_id} given for episode {episode.episode_id}"
            )
    rows = len(frames.timestamp)
    if rows < cfg.min_frames:
        check = QACheck(name="min_frames", value=rows, threshold=cfg.min_frames, passed=False)
        reason = f"min_frames: episode has {rows} frame(s), QA needs at least {cfg.min_frames}"
        return _report(episode, cfg, [Outcome(check, "reject", reason)])
    source = episode.meta.source_detail or episode.source_kind
    if source not in cfg.source_checks:
        raise ValueError(f"qa.yaml has no source_checks for {source!r}")
    outcomes = _common(frames, episode, reports, cfg, fps, lineage, source, no_replay)
    if first is not None:
        original = first[frames.episode_index]
        outcomes.append(_judge("duplicate_episode", int(original != frames.episode_index), cfg,
                               detail=f"episode {original}"))
    for name in cfg.source_checks[source]:
        outcomes += _source_check(name, source, frames, reports, cfg)
    return _report(episode, cfg, outcomes)


def episode_action_jumps(
    frames: EpisodeFrames, groups: Sequence[str], wrapped: Sequence[str] = ()
) -> dict[str, float]:
    """Largest |a[t+1] - a[t]| of each action group in one episode (0 under 2 frames).

    A group in `wrapped` is an angle (G1's target heading): its step is taken the
    short way round the circle, so a heading crossing +-pi is no jump.
    """
    steps = np.diff(frames.action.astype(np.float64), axis=0)
    angles = [dim for dim, group in enumerate(groups) if group in wrapped]
    steps[:, angles] = (steps[:, angles] + np.pi) % (2 * np.pi) - np.pi
    steps = np.abs(steps)
    largest = steps.max(axis=0) if len(steps) else np.zeros(len(groups))
    jumps: dict[str, float] = {}
    for dim, group in enumerate(groups):
        jumps[group] = max(jumps.get(group, 0.0), float(largest[dim]))
    return jumps


def calibrate_action_jump(
    episodes: Sequence[EpisodeFrames],
    groups: Sequence[str],
    quantile: float,
    wrapped: Sequence[str] = (),
) -> dict[str, float]:
    """The `action_jump.thresholds` of qa.yaml: per group, the `quantile` over clean demos
    of each episode's largest jump (spec 4.4: p99.9 of the teleop demos)."""
    if not episodes:
        raise ValueError("calibration needs at least one episode")
    per_episode = [episode_action_jumps(f, groups, wrapped) for f in episodes]
    return {
        group: float(np.quantile([jumps[group] for jumps in per_episode], quantile))
        for group in dict.fromkeys(groups)
    }


@dataclass(frozen=True)
class DatasetFinding:
    """A D4 check of a whole dataset, with the feature and statistic that is worst."""

    check: QACheck
    code: str
    detail: str


def dataset_checks(
    root: Path,
    episodes: Sequence[EpisodeFrames],
    cfg: QAConfig,
    *,
    robot: Embodiment | None = None,
) -> list[DatasetFinding]:
    """The stats files the dataset at root ships, against stats of its own frames (D4).

    One finding per file and feature, under the column names of `robot` (G1 without one):
    `stats_json.states` and `stats_json.action` over all frames, `episodes_stats.action`
    and `episodes_stats.timestamp` over the episodes (the worst one named). Mean, std, min
    and max only, since quantiles depend on the method. Each statistic is recomputed with
    SIMPLE's `stats_block` in float32 and in float64 and compared with the nearer one,
    since SIMPLE accumulates `states` in float64 and `action` in float32; the detail names
    the precision of the worst gap. A file the dataset does not ship, or a feature it
    leaves out, is not checked.
    """
    robot = robot or default_embodiment()
    findings: list[DatasetFinding] = []
    if not episodes:
        return findings
    stats_path = root / "meta" / "stats.json"
    if stats_path.is_file():
        shipped = json.loads(stats_path.read_text())
        for feature, arrays in (
            (robot.states_column, [f.states for f in episodes]),
            (robot.action_column, [f.action for f in episodes]),
        ):
            if isinstance(shipped.get(feature), dict):
                values = np.concatenate(arrays)
                findings.append(
                    _stats_finding("stats_json", feature, {"": (shipped[feature], values)}, cfg)
                )
    rows_path = root / "meta" / "episodes_stats.jsonl"
    if rows_path.is_file():
        rows = {
            int(r["episode_index"]): r["stats"]
            for r in (json.loads(line) for line in rows_path.read_text().splitlines()
                      if line.strip())
        }
        for feature, array in ((robot.action_column, "action"), ("timestamp", "timestamp")):
            pairs = {
                f"episode {f.episode_index} ": (rows[f.episode_index][feature], getattr(f, array))
                for f in episodes
                if isinstance(rows.get(f.episode_index, {}).get(feature), dict)
            }
            if pairs:
                findings.append(_stats_finding("episodes_stats", feature, pairs, cfg))
    return findings


def _common(
    frames: EpisodeFrames,
    episode: Episode,
    reports: list[ReplayReport],
    cfg: QAConfig,
    fps: float,
    lineage: EpisodeLineage | None,
    source: str,
    no_replay: str,
) -> list[Outcome]:
    rows = len(frames.timestamp)
    arrays = (frames.timestamp, frames.states, frames.action)
    bad = int(sum(int((~np.isfinite(a)).sum()) for a in arrays))
    outcomes = [_judge("finite_values", bad, cfg)]
    if np.isfinite(frames.timestamp).all():
        steps = np.diff(frames.timestamp)
        outcomes.append(_judge("timestamp_monotonic", int((steps <= 0).sum()), cfg))
        outcomes.append(_judge("timestamp_step", float(np.abs(steps * fps - 1.0).max()), cfg))
    off = int((frames.frame_index != np.arange(rows)).sum())
    outcomes.append(_judge("frame_index_contiguous", off, cfg))
    if frames.video_frames:
        gap = max(abs(count - rows) for count in frames.video_frames.values())
        outcomes.append(_judge("image_state_sync", gap, cfg))
    if np.isfinite(frames.action).all():
        past, unit = _past_limits(frames.action, cfg)
        outcomes.append(_judge("joint_limits", past, cfg, unit=unit))
        jumps = episode_action_jumps(frames, cfg.groups, cfg.action_jump_wrapped)
        for group, value in jumps.items():
            outcomes.append(
                _judge("action_jump", value, cfg, f"action_jump.{group}", cfg.action_jump[group])
            )
    if np.isfinite(frames.action).all() and np.isfinite(frames.states).all():
        joints = joints_of(cfg.action, cfg.state, frames.states.shape[1])
        steps_held, held = longest_freeze(frames, joints, cfg.min_move)
        outcomes.append(_judge("state_frozen", steps_held, cfg, detail=held))
    missing = _missing_lineage(episode, lineage, cfg.lineage_required[source])
    outcomes.append(_judge("lineage", len(missing), cfg, detail=", ".join(missing)))
    for mode in ("kinematic", "dynamic"):
        name = f"replay_{mode}"
        of_mode = [r for r in reports if r.mode == mode]
        if of_mode and mode == "kinematic":
            outcomes += _kinematic_checks(of_mode, cfg)
        elif of_mode:
            issues = sum(len(r.issues) for r in of_mode)
            codes = sorted({i.code for r in of_mode for i in r.issues})
            outcomes.append(_judge(name, issues, cfg, detail=", ".join(codes)))
        else:
            outcomes += _missing_replay(name, cfg, no_replay if mode == "kinematic" else "")
    if lineage is not None and lineage.seed is not None:
        start, stop = cfg.train_seeds
        outside = not start <= lineage.seed < stop
        detail = f"seed {lineage.seed}, train [{start}, {stop})"
        outcomes.append(_judge("split_seed", int(outside), cfg, detail=detail))
    return outcomes


def _kinematic_checks(reports: list[ReplayReport], cfg: QAConfig) -> list[Outcome]:
    name = "replay_kinematic"
    found = Counter(i.code for r in reports for i in r.issues)
    codes = cfg.checks[name].codes
    if unknown := [issue for issue in found if issue not in codes]:
        raise ValueError(f"issue {unknown[0]!r} of a ReplayReport has no code in checks.{name}")
    return [_judge(name, found[issue], cfg, f"{name}.{issue}", code=code)
            for issue, code in codes.items()]


def _source_check(
    name: str, source: str, frames: EpisodeFrames, reports: list[ReplayReport], cfg: QAConfig
) -> list[Outcome]:
    rows = len(frames.timestamp)
    if name == "video_rows_match":
        counts = frames.video_frames.values()
        gap = max((abs(c - rows) for c in counts), default=rows)
        return [_judge(name, gap, cfg, detail=f"{dict(frames.video_frames)} for {rows} rows")]
    if name == "task_instruction":
        return [_judge(name, int(not frames.task.strip()), cfg)]
    if name == "task_listed":
        sentence = one_line(frames.task)
        if not sentence:  # task_instruction's to report
            return []
        return [_judge(name, int(sentence not in cfg.task_instructions[source]), cfg,
                       detail=f"{sentence!r} is not in task_instructions.{source}")]
    if name == "action_state_lag":
        return _lag_checks(frames, cfg)
    # task_success, replay_success: the outcome of a replay that says whether it succeeded.
    known = [r.sim_success for r in reports if r.sim_success is not None]
    if not known:
        return _missing_replay(name, cfg)
    return [_judge(name, int(not all(known)), cfg)]


def _lag_checks(frames: EpisodeFrames, cfg: QAConfig) -> list[Outcome]:
    if not (np.isfinite(frames.action).all() and np.isfinite(frames.states).all()):
        return []
    joints = joints_of(cfg.action, cfg.state, frames.states.shape[1])
    found = group_lags(frames, joints, cfg.max_lag, cfg.min_move, cfg.min_correlation)
    outcomes = []
    for group, frames_late in found.items():
        clean, tolerance = cfg.lag[group], cfg.lag_tolerance[group]
        if clean is not None and tolerance is not None:
            outcomes.append(_judge(
                "action_state_lag", abs(frames_late - clean), cfg, f"action_state_lag.{group}",
                tolerance, detail=f"{frames_late:g} frames, clean {clean:g}"))
    return outcomes


def _missing_replay(name: str, cfg: QAConfig, why: str = "") -> list[Outcome]:
    rule = cfg.checks[name]
    if rule.when_missing == "skip":
        return []
    check = QACheck(name=name, value=1, threshold=rule.threshold, passed=False)
    # No code: nothing was found wrong, and readers of QAReports count a code as a defect.
    reason = f"{name}: no ReplayReport for the episode"
    return [Outcome(check, "flag", f"{reason}: {why}" if why else reason)]


def _judge(
    rule_name: str,
    value: float,
    cfg: QAConfig,
    name: str | None = None,
    threshold: float | None = None,
    detail: str = "",
    unit: str = "",
    code: str | None = None,
) -> Outcome:
    rule = cfg.checks[rule_name]
    limit = rule.threshold if threshold is None else threshold
    check = QACheck(name=name or rule_name, value=value, threshold=limit, passed=value <= limit)
    if check.passed:
        return Outcome(check, "pass", None)
    what = DESCRIBE[rule_name].format(unit=unit)
    reason = f"{check.name} ({code or rule.code}): {what} = {value:g} > {limit:g}"
    return Outcome(check, rule.on_fail, f"{reason} ({detail})" if detail else reason)


def _past_limits(action: NDArray[np.float32], cfg: QAConfig) -> tuple[float, str]:
    """The largest step past a limit, and the unit of the dimension that takes it."""
    worst, unit = 0.0, "rad"
    for dim, limit in enumerate(cfg.limits):
        if limit is None:
            continue
        low, high = limit
        values = action[:, dim].astype(np.float64)
        past = max(float(np.max(low - values)), float(np.max(values - high)))
        if past > worst:
            worst, unit = past, cfg.units[dim] or "unit not declared"
    return worst, unit


def _missing_lineage(
    episode: Episode, lineage: EpisodeLineage | None, required: Sequence[str]
) -> list[str]:
    have = {
        "source_id": episode.source_id,
        "license": episode.license.strip() or None,
        "seed": None if lineage is None else lineage.seed,
        "generator_version": None if lineage is None else lineage.generator_version,
        "parent_id": episode.parent_id,
    }
    return [name for name in required if have[name] is None]


def _report(episode: Episode, cfg: QAConfig, outcomes: list[Outcome]) -> QAReport:
    actions: list[QADecision] = [o.action for o in outcomes]
    decision: QADecision = max(actions, key=SEVERITY.__getitem__, default="pass")
    key = hashlib.sha256(f"{episode.episode_id}|{cfg.threshold_version}".encode()).hexdigest()
    return QAReport(
        report_id=f"qa_{key[:16]}",
        episode_id=episode.episode_id,
        threshold_version=cfg.threshold_version,
        decision=decision,
        reasons=[o.reason for o in outcomes if o.reason is not None],
        checks=[o.check for o in outcomes],
    )


def _stats_finding(
    name: str,
    feature: str,
    pairs: dict[str, tuple[dict[str, Any], NDArray[Any]]],
    cfg: QAConfig,
) -> DatasetFinding:
    """The largest |shipped - recomputed| over `pairs` (where -> shipped block, values).

    Each statistic counts at the precision of `PRECISIONS` whose recompute is nearer.
    """
    worst, at = 0.0, "every value equal"
    for where, (block, values) in pairs.items():
        data = np.asarray(values).reshape(len(values), -1)
        mine = {kind: stats_block(data.astype(dtype)) for kind, dtype in PRECISIONS.items()}
        for stat in STATS:
            if stat not in block:
                continue
            theirs = np.asarray(block[stat], dtype=np.float64).reshape(-1)
            if theirs.shape != (data.shape[1],):
                worst, at = float("inf"), f"{where}{feature}.{stat} shape {theirs.shape}"
                continue
            gaps = {
                kind: np.abs(theirs - np.asarray(recomputed[stat], dtype=np.float64))
                for kind, recomputed in mine.items()
            }
            kind = min(gaps, key=lambda k: float(gaps[k].max()))
            gap = gaps[kind]
            if float(gap.max()) > worst:
                worst = float(gap.max())
                at = (f"{where}{feature}.{stat}[{int(gap.argmax())}]"
                      f" (nearest the {kind} recompute)")
    rule = cfg.checks[name]
    value = worst if np.isfinite(worst) else 1e300  # QACheck holds finite numbers only
    passed = value <= rule.threshold
    check = QACheck(name=f"{name}.{feature}", value=value, threshold=rule.threshold,
                    passed=passed)
    return DatasetFinding(check, rule.code, f"{DESCRIBE[name]}: {worst:g} at {at}")
