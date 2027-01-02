"""Action and state are paired by name and judged in their unit (3.4, AC 4 and 5)."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from flywheel.contracts.artifacts import ActionLayout, ReplayReport
from flywheel.data.cli import app as data_app
from flywheel.data.config import ConfigError, Embodiment, load_embodiment
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.replay_check.cli import app
from flywheel.data.replay_check.kinematic import DEG_PER_RAD, check_kinematic
from flywheel.data.replay_check.thresholds import ReplayThresholds, calibrate, load_thresholds
from toy_data import FPS, G1_YAML, REPO, TOY_YAML, names, toy, toy_frames, write_toy
from typer.testing import CliRunner

REPLAY_TOY = REPO / "configs" / "data" / "replay-toy_wheeled_hand.yaml"
ACTION = names(toy(), "action")


@pytest.fixture(scope="module")
def th() -> ReplayThresholds:
    return load_thresholds(REPLAY_TOY)


def check(
    frames: EpisodeFrames, th: ReplayThresholds, robot: Embodiment | None = None
) -> ReplayReport:
    robot = robot or toy()
    return check_kinematic(
        frames, robot.action, th, episode_id="ep_1", fps=FPS, state=robot.state)


def with_action(frames: EpisodeFrames, name: str, scale: float) -> EpisodeFrames:
    action = frames.action.copy()
    action[:, ACTION.index(name)] *= scale
    return dataclasses.replace(frames, action=action)


def codes(report: ReplayReport) -> list[str]:
    return [i.code for i in report.issues]


@pytest.mark.parametrize("index", range(20))
def test_a_clean_episode_has_no_issue(th: ReplayThresholds, index: int) -> None:
    assert check(toy_frames(index), th).issues == []


def test_pairing_by_index_would_fail_this_robot(th: ReplayThresholds) -> None:
    """Why the state layout exists: read by index, the hand stands where the arm should."""
    by_index = check(toy_frames(0), th, dataclasses.replace(toy(), state=None))
    assert "joint_mapping" in codes(by_index)


def test_the_order_of_the_state_columns_does_not_matter(th: ReplayThresholds) -> None:
    robot = toy()
    assert robot.state is not None
    order = np.random.default_rng(3).permutation(16)
    shuffled = dataclasses.replace(
        robot, state=ActionLayout(dimensions=[robot.state.dimensions[i] for i in order]))
    for change in (lambda f: f, lambda f: with_action(f, "arm_elbow", -1.0)):
        frames = change(toy_frames(1))
        moved = dataclasses.replace(frames, states=frames.states[:, order])
        assert check(moved, th, shuffled) == check(frames, th)


@pytest.mark.parametrize("name", ["arm_elbow", "arm_wrist_2"])
def test_a_flipped_joint_is_named(th: ReplayThresholds, name: str) -> None:
    report = check(with_action(toy_frames(0), name, -1.0), th)
    assert codes(report) == ["joint_mapping"]
    assert name in report.issues[0].detail
    assert not any(other in report.issues[0].detail for other in ACTION if other != name)


@pytest.mark.parametrize("name", [n for n in ACTION if n.startswith(("arm_", "hand_"))])
def test_a_joint_in_degrees_is_a_unit_issue(th: ReplayThresholds, name: str) -> None:
    report = check(with_action(toy_frames(0), name, DEG_PER_RAD), th)
    unit = [i for i in report.issues if i.code == "unit_deg_rad"]
    assert unit and name in unit[0].detail


@pytest.mark.parametrize("scale", [DEG_PER_RAD, 100.0, 1000.0])
def test_a_lift_is_never_in_degrees(th: ReplayThresholds, scale: float) -> None:
    found = codes(check(with_action(toy_frames(0), "lift", scale), th))
    assert "unit_deg_rad" not in found and "joint_limit" in found


def test_a_lift_is_held_to_metres_not_to_the_tolerance_of_the_joints(
    th: ReplayThresholds,
) -> None:
    loose = dataclasses.replace(th, limit_tolerance={**th.limit_tolerance, "action": 0.2})
    frames = toy_frames(0)
    frames.action[10:13, ACTION.index("lift")] = 0.5  # 0.1 m past the limit
    report = check(frames, loose)
    limit = next(i for i in report.issues if i.code == "joint_limit")
    assert limit.frames == [10, 11, 12]
    assert "lift by 0.1" in limit.detail and " m" in limit.detail


def test_thresholds_without_metres_do_not_judge_a_robot_with_a_lift(
    th: ReplayThresholds,
) -> None:
    only_rad = {k: v for k, v in th.limit_tolerance.items() if not k.endswith("_m")}
    with pytest.raises(ConfigError, match="action_m.*lift"):
        check(toy_frames(0), dataclasses.replace(th, limit_tolerance=only_rad))


def test_g1_reads_the_same_by_name_and_by_index() -> None:
    g1 = load_embodiment(G1_YAML)
    assert g1.state is not None
    rng = np.random.default_rng(0)
    frames = dataclasses.replace(
        toy_frames(0),
        states=rng.normal(0, 1, (150, 32)).astype(np.float32),
        action=rng.normal(0, 1, (150, 36)).astype(np.float32))
    g1_th = load_thresholds(REPO / "configs/data/replay.yaml")
    by_name, by_index = (
        check_kinematic(frames, g1.action, g1_th, episode_id="e", fps=FPS, state=state)
        for state in (g1.state, None))
    assert by_name == by_index and by_name.issues


def test_calibration_needs_no_simulator() -> None:
    """A real robot has no dynamic replay to calibrate on."""
    robot = toy()
    frames = [toy_frames(i) for i in range(12)]
    th = calibrate(None, frames=frames, layout=robot.action, state=robot.state)
    assert set(th.limit_tolerance) == {"action", "states", "action_m", "states_m"}
    assert set(th.unit_ratio) == {"arm", "hand"}  # no angle, no ratio: not the lift
    assert "lift" in th.mapping_correlation
    assert th.state_error == {}


def ingest(store: Path) -> Path:
    return ingest_as(write_toy(store / "toy", [toy_frames(i) for i in range(12)]), TOY_YAML)


def ingest_as(dataset: Path, robot: Path) -> Path:
    result = CliRunner().invoke(data_app, [
        "ingest", str(dataset), "--source-detail", "robot_teleop", "--license", "internal",
        "--data-class", "internal", "--layout", str(robot)])
    assert result.exit_code == 0, result.output
    return Path(result.output.split("work: ")[1].split()[0])


def run(*args: object, code: int = 0) -> str:
    result = CliRunner().invoke(app, [str(a) for a in args])
    assert result.exit_code == code, result.output
    return result.output


def test_calibrate_then_report_on_another_robot(store: Path) -> None:
    work, out = ingest(store), store / "replay.yaml"
    run("calibrate", store / "toy", "--calibration", "toy", "--out", out, "--layout", TOY_YAML)
    assert yaml.safe_load(out.read_text())["dynamic"]["state_error"] == {}
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", TOY_YAML)
    assert "12 episodes" in told and "kinematic 0" in told
    assert len(list((store / "r").glob("*.kinematic.json"))) == 12


def test_reports_refuse_the_files_of_another_robot(store: Path) -> None:
    work = ingest(store)
    told = run("reports", work, "--out", store / "a", "--config", REPLAY_TOY, code=2)
    assert "toy_wheeled_hand@1" in told and "g1_sonic_dwbc@1" in told
    told = run("reports", work, "--out", store / "b", "--layout", TOY_YAML,
               "--config", REPO / "configs/data/replay.yaml", code=2)
    assert "g1_sonic_dwbc@1" in told and "toy_wheeled_hand@1" in told


def test_outcomes_need_thresholds_that_were_calibrated_on_replays(store: Path) -> None:
    work, outcomes = ingest(store), store / "replay_outcomes.jsonl"
    outcomes.write_text(json.dumps({
        "episode_index": 0, "success": True, "state_error_by_group": {"arm": 9.0},
        "hand_event_offset_steps": 0}) + "\n")
    told = run("reports", work, "--out", store / "r", "--layout", TOY_YAML,
               "--config", REPLAY_TOY, "--outcomes", outcomes, code=2)
    assert "no dynamic threshold" in told


def test_a_joint_without_a_state_is_said_to_be_unchecked(store: Path) -> None:
    work = ingest(store)
    data = yaml.safe_load(TOY_YAML.read_text())
    data["state_layout"]["dimensions"][4]["name"] = "hand_thumb_spin"  # was hand_thumb_rotate
    renamed = store / "robot.yaml"
    renamed.write_text(yaml.safe_dump(data))
    out = store / "replay.yaml"
    run("calibrate", store / "toy", "--calibration", "toy", "--out", out, "--layout", renamed)
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", renamed)
    assert "no state of hand_thumb_rotate: not checked" in told


def edited(path: Path, change: Callable[[dict[str, Any]], object]) -> Path:
    data = yaml.safe_load(TOY_YAML.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data))
    return path


@pytest.mark.parametrize("unit", ["none", "m/s", "rad/s"])
def test_a_joint_in_any_unit_of_the_contract_is_calibrated_and_checked(
    store: Path, unit: str
) -> None:
    def regrip(data: dict[str, Any]) -> None:
        for layout in ("action_layout", "state_layout"):
            for d in data[layout]["dimensions"]:
                if d["name"] == "hand_little":
                    d["unit"] = unit

    robot, out = edited(store / "robot.yaml", regrip), store / "replay.yaml"
    work = ingest(store)
    told = run("reports", work, "--out", store / "a", "--config", REPLAY_TOY, "--layout", robot,
               code=2)
    assert "hand_little" in told and "calibrate" in told
    run("calibrate", store / "toy", "--calibration", "toy", "--out", out, "--layout", robot)
    assert f"action_{unit}" in yaml.safe_load(out.read_text())["kinematic"]["limit_tolerance"]
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", robot)
    assert "kinematic 0" in told


def test_joints_the_thresholds_leave_out_are_named(store: Path) -> None:
    work, out = ingest(store), store / "replay.yaml"
    data = yaml.safe_load(REPLAY_TOY.read_text())
    del data["kinematic"]["mapping_correlation"]["arm_elbow"]
    del data["kinematic"]["unit_ratio"]["hand"]
    out.write_text(yaml.safe_dump(data))
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", TOY_YAML)
    assert "no mapping_correlation for arm_elbow: not checked" in told
    assert "no unit_ratio for hand: not checked" in told
    told = run("reports", work, "--out", store / "s", "--config", REPLAY_TOY,
               "--layout", TOY_YAML)
    assert "not checked" not in told


def test_thresholds_say_whose_they_are(store: Path) -> None:
    """Another robot with the same joint names is still another robot."""
    work, out = ingest(store), store / "replay.yaml"
    twin = edited(store / "twin.yaml", lambda d: d.update(embodiment_id="toy_twin@1"))
    run("calibrate", store / "toy", "--calibration", "twin", "--out", out, "--layout", twin)
    assert load_thresholds(out).embodiment_id == "toy_twin@1"
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", TOY_YAML,
               code=2)
    assert "toy_twin@1" in told and "toy_wheeled_hand@1" in told


def test_a_thresholds_file_that_names_no_robot_is_g1s(store: Path) -> None:
    work, out = ingest(store), store / "replay.yaml"
    data = yaml.safe_load(REPLAY_TOY.read_text())
    data.pop("embodiment_id", None)
    out.write_text(yaml.safe_dump(data))
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", TOY_YAML,
               code=2)
    assert "g1_sonic_dwbc@1" in told
    assert load_thresholds(REPO / "configs/data/replay.yaml").embodiment_id == "g1_sonic_dwbc@1"


def test_states_narrower_than_the_action_leave_joints_named_as_unchecked(store: Path) -> None:
    """Without a state_layout only the states that are there are paired, by index."""
    robot = edited(store / "robot.yaml", lambda d: d.pop("state_layout"))
    short = [dataclasses.replace(f, states=f.states[:, :9]) for f in map(toy_frames, range(12))]
    dataset = write_toy(store / "toy", short)
    out = store / "replay.yaml"
    work = ingest_as(dataset, robot)
    run("calibrate", dataset, "--calibration", "toy", "--out", out, "--layout", robot)
    told = run("reports", work, "--out", store / "r", "--config", out, "--layout", robot)
    lost = [d.name for d in toy().action.dimensions[9:] if d.limit_low is not None]
    assert lost and f"no state of {', '.join(lost)}: not checked" in told


@pytest.mark.parametrize("layout", [TOY_YAML, G1_YAML])
def test_only_a_full_calibration_of_g1_goes_to_the_default_file(
    store: Path, monkeypatch: pytest.MonkeyPatch, layout: Path
) -> None:
    """replay.yaml is G1's, dynamic part included: nothing else replaces it unasked."""
    ingest(store)
    (store / "configs/data").mkdir(parents=True)
    kept = store / "configs/data/replay.yaml"
    kept.write_text("kept")
    monkeypatch.chdir(store)
    told = run("calibrate", store / "toy", "--calibration", "x", "--layout", layout, code=2)
    assert "--out" in told and kept.read_text() == "kept"
