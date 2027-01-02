"""The kinematic replay of many episodes, as `replay_check reports` and `fw data qa` run it."""

from __future__ import annotations

from collections.abc import Iterable

from flywheel.contracts.artifacts import ReplayReport
from flywheel.data.config import Embodiment
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.replay_check.kinematic import check_kinematic, unchecked
from flywheel.data.replay_check.thresholds import ReplayThresholds


def kinematic_reports(
    episodes: Iterable[tuple[str, EpisodeFrames]],
    robot: Embodiment,
    th: ReplayThresholds,
    *,
    fps: float,
) -> tuple[dict[str, ReplayReport], list[str]]:
    """The ReplayReport of each (episode_id, frames), and a line for each reason joints were
    passed over: a joint nobody checked must not read as one that is fine."""
    reports: dict[str, ReplayReport] = {}
    passed_over: dict[str, dict[str, None]] = {}  # reason -> names, in order
    for episode_id, frames in episodes:
        width = frames.states.shape[1]
        for reason, names in unchecked(robot.action, robot.state, width, th).items():
            passed_over.setdefault(reason, {}).update(dict.fromkeys(names))
        reports[episode_id] = check_kinematic(
            frames, robot.action, th, episode_id=episode_id, fps=fps, state=robot.state)
    return reports, [f"{reason} {', '.join(names)}: not checked"
                     for reason, names in passed_over.items()]
