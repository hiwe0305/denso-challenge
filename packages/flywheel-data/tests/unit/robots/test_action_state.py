"""A state that stands still or comes late while the action goes on (DA-56 4.1, AC 7)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest
import yaml
from flywheel.contracts.artifacts import QAReport
from flywheel.data.config import ConfigError, QAConfig, load_qa_config
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.ingest.sources import register_source, to_episode
from flywheel.data.inject.applied import defect_applied
from flywheel.data.inject.config import DataDefectConfig
from flywheel.data.inject.data_defects import DataDefectInjector, EpisodeData, NotApplicable
from flywheel.data.inject.lerobot_copy import data_to_frames, frames_to_data
from flywheel.data.qa.action_state import calibrate_lag, group_lags, longest_freeze
from flywheel.data.qa.checks import run_qa
from flywheel.data.replay_check.kinematic import joints_of
from toy_data import FPS, LEAD, REPO, SPLITS, names, toy, toy_frames, write_toy

QA_TOY = REPO / "configs" / "data" / "qa-toy_wheeled_hand.yaml"
ACTION, STATE = names(toy(), "action"), names(toy(), "state")
JOINTS = joints_of(toy().action, toy().state, 16)


@pytest.fixture(scope="module")
def cfg() -> QAConfig:
    return load_qa_config(QA_TOY, toy().action, SPLITS, toy().state)


@pytest.fixture
def judge(store: Path, cfg: QAConfig):  # type: ignore[no-untyped-def]
    dataset = write_toy(store / "toy", [toy_frames(0)])
    source = register_source(dataset, "robot_teleop", "internal", "internal", robot=toy())

    def of(frames: EpisodeFrames, cfg: QAConfig = cfg) -> QAReport:
        return run_qa(frames, to_episode(toy_frames(0), source, "train"), None, cfg, fps=FPS)

    return of


def failed(report: QAReport) -> set[str]:
    return {c.name for c in report.checks if not c.passed}


def with_states(frames: EpisodeFrames, states: np.ndarray) -> EpisodeFrames:
    return dataclasses.replace(frames, states=states)


def hold(frames: EpisodeFrames, group: str, start: int, count: int) -> EpisodeFrames:
    states = frames.states.copy()
    columns = [j.state for j in JOINTS if j.group == group]
    states[start:start + count, columns] = states[start, columns]
    return with_states(frames, states)


def late(frames: EpisodeFrames, by: int) -> EpisodeFrames:
    rows = np.maximum(np.arange(len(frames.states)) - by, 0)
    return with_states(frames, frames.states[rows])


@pytest.mark.parametrize("index", range(10))
def test_clean_episodes_pass_both_checks(judge, index: int) -> None:  # type: ignore[no-untyped-def]
    report = judge(toy_frames(index))
    names_run = {c.name for c in report.checks}
    assert {"state_frozen", "action_state_lag.arm", "action_state_lag.lift"} <= names_run
    assert not {n for n in failed(report) if n.startswith(("state_frozen", "action_state_lag"))}


@pytest.mark.parametrize("group", ["arm", "lift", "hand"])
def test_a_dead_group_is_found_and_named(judge, group: str) -> None:  # type: ignore[no-untyped-def]
    report = judge(hold(toy_frames(0), group, 40, FPS))
    assert "state_frozen" in failed(report)
    assert any("(D2)" in r and f"({group})" in r for r in report.reasons)
    assert report.decision in ("quarantine", "reject")


def test_a_finger_stopped_by_the_part_is_a_grasp(judge) -> None:  # type: ignore[no-untyped-def]
    """Its encoder repeats one count while the action closes on; the other fingers move."""
    frames = toy_frames(0)
    states = frames.states.copy()
    states[40:136, STATE.index("hand_index")] = np.float32(0.8)
    assert "state_frozen" not in failed(judge(with_states(frames, states)))


def test_a_group_is_frozen_only_while_all_its_joints_stand() -> None:
    frames = toy_frames(0)
    states = frames.states.copy()
    hand = [j for j in JOINTS if j.group == "hand"]
    for late_by, j in enumerate(hand):  # all stand from row 45 to row 69
        states[40 + late_by:70, j.state] = states[40 + late_by, j.state]
    steps, group = longest_freeze(with_states(frames, states), JOINTS, 0.0)
    assert (steps, group) == (23, "hand")  # counted from the first step the action leaves


def test_a_joint_at_rest_is_not_frozen() -> None:
    """The state may repeat as long as it was not asked to move."""
    frames = toy_frames(0)
    action = frames.action.copy()
    action[40:70] = action[40]
    still = dataclasses.replace(hold(frames, "arm", 40, 30), action=action)
    assert longest_freeze(still, JOINTS, 0.01)[0] == 0


def test_a_rest_before_the_first_command_does_not_count() -> None:
    """A gripper at rest repeats its reading; told to close, it answers 4 frames later."""
    frames = toy_frames(0)
    hand = [j.action for j in JOINTS if j.group == "hand"]
    column = [j.state for j in JOINTS if j.group == "hand"]
    action, states = frames.action.copy(), frames.states.copy()
    action[:100, hand] = states[:104, column] = 0.1
    action[100:, hand] = np.linspace(0.3, 1.0, 50)[:, None]
    states[104:, column] = action[100:146, hand]
    answered = dataclasses.replace(frames, action=action, states=states)
    assert longest_freeze(answered, JOINTS, 0.01) == (3, "hand")
    states[104:, column] = 0.1  # it never answers
    assert longest_freeze(with_states(answered, states), JOINTS, 0.01) == (49, "hand")


@pytest.mark.parametrize("by", [3, 5])
def test_a_late_state_is_found_in_every_group(judge, by: int) -> None:  # type: ignore[no-untyped-def]
    found = failed(judge(late(toy_frames(0), by)))
    assert {"action_state_lag.arm", "action_state_lag.hand", "action_state_lag.lift"} <= found
    assert "state_frozen" not in found  # the few rows held at the start are no freeze


def test_the_lag_is_measured_in_frames() -> None:
    assert group_lags(toy_frames(0), JOINTS, 15, 0.01, 0.9) == {"lift": LEAD, "arm": LEAD,
                                                                "hand": LEAD}
    assert set(group_lags(late(toy_frames(0), 4), JOINTS, 15, 0.01, 0.9).values()) == {LEAD + 4}


def test_a_group_that_does_not_follow_has_no_lag() -> None:
    """A flipped joint correlates nowhere; it is for joint_mapping to report, not a lag."""
    frames = toy_frames(0)
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 1, frames.states.shape).astype(np.float32)
    assert group_lags(with_states(frames, noise), JOINTS, 15, 0.01, 0.9) == {}


def test_not_a_number_is_left_to_finite_values(judge) -> None:  # type: ignore[no-untyped-def]
    frames = toy_frames(0)
    states = frames.states.copy()
    states[3, 3] = np.nan
    report = judge(with_states(frames, states))
    assert "finite_values" in failed(report)
    assert not any(c.name.startswith(("state_frozen", "action_state_lag")) for c in report.checks)


def test_calibration_gives_the_middle_and_the_largest_distance() -> None:
    frames = [late(toy_frames(i), i % 3) for i in range(9)]
    lag, tolerance = calibrate_lag(frames, JOINTS, ("lift", "arm", "hand", "other"), 15, 0.01, 0.9,
                                   1.0)
    assert lag == {"lift": LEAD + 1, "arm": LEAD + 1, "hand": LEAD + 1, "other": None}
    assert tolerance == {"lift": 1, "arm": 1, "hand": 1, "other": None}


def test_the_tolerance_sits_at_the_quantile_asked_for() -> None:
    """One odd episode among the clean ones does not set what every other may do."""
    frames = [late(toy_frames(i), 6 if i == 0 else i % 2) for i in range(11)]
    for quantile, tolerance in ((1.0, 5), (0.9, 1)):
        found = calibrate_lag(frames, JOINTS, ("arm",), 15, 0.01, 0.9, quantile)
        assert found == ({"arm": LEAD + 1}, {"arm": tolerance})


@pytest.mark.parametrize("length", [0, 1])
def test_calibration_passes_over_an_episode_with_nothing_in_it(length: int) -> None:
    empty = dataclasses.replace(toy_frames(0), action=toy_frames(0).action[:length],
                                states=toy_frames(0).states[:length])
    assert longest_freeze(empty, JOINTS, 0.01) == (0, "")
    lag, _ = calibrate_lag([empty, toy_frames(0)], JOINTS, ("arm",), 15, 0.01, 0.9, 1.0)
    assert lag == {"arm": LEAD}


def test_a_group_without_a_calibrated_lag_is_left_out(  # type: ignore[no-untyped-def]
    judge, cfg: QAConfig
) -> None:
    some = dataclasses.replace(cfg, lag={**cfg.lag, "hand": None})
    ran = {c.name for c in judge(late(toy_frames(0), 5), some).checks}
    assert "action_state_lag.arm" in ran and "action_state_lag.hand" not in ran


@pytest.mark.parametrize("edit", [
    lambda a: a["lag"].pop("arm"),
    lambda a: a["lag"].update(base_velocity=1),  # no joint of this group has limits
    lambda a: a["lag"].update(arm=None),  # its tolerance is still there
    lambda a: a.pop("max_lag"),
    lambda a: a.pop("lag_quantile"),
])
def test_the_section_names_every_group_of_joints(tmp_path: Path, edit) -> None:  # type: ignore[no-untyped-def]
    data = yaml.safe_load(QA_TOY.read_text())
    edit(data["action_state"])
    path = tmp_path / "qa.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match="action_state"):
        load_qa_config(path, toy().action, SPLITS, toy().state)


# --- injection ------------------------------------------------------------------------


def injected(kind: str, seed: int, episode: EpisodeData, **config: object):  # type: ignore[no-untyped-def]
    injector = DataDefectInjector(DataDefectConfig(**config), rng_seed=seed,  # type: ignore[arg-type]
                                  layout=toy().action, state_layout=toy().state)
    return getattr(injector, f"inject_{kind}")(episode)


@pytest.mark.parametrize("seed", range(8))
def test_an_injected_freeze_is_found(judge, seed: int) -> None:  # type: ignore[no-untyped-def]
    template = toy_frames(seed)
    before = frames_to_data(template, FPS, 1000)
    after, defect = injected("state_frozen", seed, before)
    assert defect.code == "D2" and defect.parameters["frames"] == FPS
    assert defect_applied(before, after, defect)
    assert after.actions == before.actions
    group = defect.parameters["group"]
    touched = {STATE[j] for a, b in zip(after.states, before.states, strict=True)
               for j in range(16) if a[j] != b[j]}
    assert touched and touched <= {j.name for j in JOINTS if j.group == group}
    assert "state_frozen" in failed(judge(data_to_frames(after, template)))


@pytest.mark.parametrize("seed", range(8))
def test_an_injected_lag_is_found(judge, seed: int) -> None:  # type: ignore[no-untyped-def]
    template = toy_frames(seed)
    before = frames_to_data(template, FPS, 1000)
    after, defect = injected("action_state_lag", seed, before)
    assert defect.code == "D2" and 3 <= defect.parameters["lag_frames"] <= 5
    assert defect_applied(before, after, defect)
    assert after.actions == before.actions and len(after.states) == len(before.states)
    assert "action_state_lag.arm" in failed(judge(data_to_frames(after, template)))


def test_neither_goes_into_an_episode_where_nothing_moves() -> None:
    frames = toy_frames(0)
    rest = dataclasses.replace(frames, action=np.repeat(frames.action[:1], 150, axis=0),
                               states=np.repeat(frames.states[:1], 150, axis=0))
    for kind in ("state_frozen", "action_state_lag"):
        with pytest.raises(NotApplicable):
            injected(kind, 0, frames_to_data(rest, FPS, 1000))
