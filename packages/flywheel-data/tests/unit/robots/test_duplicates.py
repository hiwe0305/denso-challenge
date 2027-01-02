"""An episode recorded once counts once (DA-56 4.2, AC 7)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest
from flywheel.data.cli import app
from flywheel.data.ingest.lerobot import EpisodeFrames
from flywheel.data.qa.duplicates import first_of_each
from toy_data import REPO, SPLITS, TOY_YAML, toy_frames, write_toy
from typer.testing import CliRunner

QA_TOY = REPO / "configs" / "data" / "qa-toy_wheeled_hand.yaml"
REPLAY_TOY = QA_TOY.with_name("replay-toy_wheeled_hand.yaml")


def copy_as(frames: EpisodeFrames, index: int, **changes: object) -> EpisodeFrames:
    return dataclasses.replace(frames, episode_index=index, **changes)  # type: ignore[arg-type]


def test_every_later_copy_points_at_the_first() -> None:
    a, b = toy_frames(0), toy_frames(1)
    assert first_of_each([a, b, copy_as(a, 2), copy_as(a, 3)]) == {0: 0, 1: 1, 2: 0, 3: 0}


def test_the_order_given_does_not_matter() -> None:
    a = toy_frames(0)
    assert first_of_each([copy_as(a, 7), copy_as(a, 2)]) == {2: 2, 7: 2}


def test_only_states_and_action_make_a_copy() -> None:
    """A new name, sentence or clock does not make a new demonstration."""
    a = toy_frames(0)
    relabelled = copy_as(a, 1, task="something else", timestamp=a.timestamp + 1.0)
    assert first_of_each([a, relabelled])[1] == 0


@pytest.mark.parametrize("array", ["states", "action"])
def test_one_changed_value_is_another_episode(array: str) -> None:
    a = toy_frames(0)
    values = getattr(a, array).copy()
    values[70, 5] += 1e-5
    assert first_of_each([a, copy_as(a, 1, **{array: values})])[1] == 1


def test_the_same_numbers_in_another_shape_are_another_episode() -> None:
    a = toy_frames(0, length=32)
    turned = copy_as(a, 1, states=a.states.reshape(16, 32), action=a.action.reshape(16, 32))
    assert first_of_each([a, turned])[1] == 1


def test_empty_episodes_are_not_copies_of_each_other() -> None:
    """min_frames rejects them, which says more."""
    none = np.zeros((0, 16), dtype=np.float32)
    empty = [copy_as(toy_frames(0), i, states=none, action=none) for i in range(2)]
    assert first_of_each(empty) == {0: 0, 1: 1}


def test_qa_keeps_the_first_and_rejects_the_copy(store: Path) -> None:
    episodes = [toy_frames(0), toy_frames(1), copy_as(toy_frames(0), 2)]
    dataset = write_toy(store / "toy", episodes)

    def run(*args: object) -> str:
        result = CliRunner().invoke(app, [str(a) for a in args])
        assert result.exit_code == 0, result.output
        return result.output

    output = run("ingest", dataset, "--source-detail", "robot_teleop", "--license", "internal",
                 "--data-class", "internal", "--layout", TOY_YAML)
    work = Path(output.split("work: ")[1].split()[0])
    run("qa", work, "--config", QA_TOY, "--layout", TOY_YAML, "--split-plan", SPLITS,
        "--replay-config", REPLAY_TOY)
    ids = {i: e for e, i in json.loads((work / "episode_index.json").read_text()).items()}
    reports = {r["episode_id"]: r for r in map(
        json.loads, (work / "qa" / "reports.jsonl").read_text().splitlines())}
    failed = {i: [c["name"] for c in reports[ids[i]]["checks"] if not c["passed"]] for i in ids}
    assert failed[2] == ["duplicate_episode"] and "duplicate_episode" not in failed[0]
    assert reports[ids[2]]["decision"] == "reject"
    assert "(D5)" in reports[ids[2]]["reasons"][0] and "episode 0" in reports[ids[2]]["reasons"][0]
