"""LeRobot episodes are read and written by the robot's file, not by G1's widths (3.2)."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from flywheel.data.ingest.lerobot import (
    EpisodeFrames,
    LeRobotFormatError,
    iter_episodes,
    write_episode,
)
from toy_data import names, toy, toy_frames, write_toy


def same(a: EpisodeFrames, b: EpisodeFrames) -> None:
    for field in dataclasses.fields(EpisodeFrames):
        x, y = getattr(a, field.name), getattr(b, field.name)
        if isinstance(x, np.ndarray):
            np.testing.assert_array_equal(x, y)
            assert x.dtype == y.dtype
        else:
            assert x == y, field.name


def parquet(root: Path, index: int = 0) -> Path:
    return root / "data" / "chunk-000" / f"episode_{index:06d}.parquet"


def test_reads_the_columns_and_widths_of_the_robot(tmp_path: Path) -> None:
    written = [toy_frames(0), toy_frames(1, length=40)]
    root = write_toy(tmp_path / "toy", written)
    read = list(iter_episodes(root, toy()))
    assert read[0].states.shape == (150, 16) and read[1].action.shape == (40, 16)
    for a, b in zip(written, read, strict=True):
        same(a, b)


def test_a_dataset_read_as_another_robot_is_refused(tmp_path: Path) -> None:
    root = write_toy(tmp_path / "toy", [toy_frames(0)])
    with pytest.raises(LeRobotFormatError, match="column 'states' missing"):
        list(iter_episodes(root))


def test_a_width_the_layout_does_not_have_names_the_column(tmp_path: Path) -> None:
    robot = toy()
    short = dataclasses.replace(robot, action=robot.action.model_copy(
        update={"dimensions": robot.action.dimensions[:-1]}))
    root = write_toy(tmp_path / "toy", [toy_frames(0)])
    with pytest.raises(LeRobotFormatError, match=r"'action' has width \[16\], expected 15"):
        list(iter_episodes(root, short))


def test_writes_the_columns_of_the_robot_and_keeps_the_others(tmp_path: Path) -> None:
    root = write_toy(tmp_path / "toy", [toy_frames(0), toy_frames(1)])
    before = pq.read_schema(parquet(root, 1))
    changed = dataclasses.replace(toy_frames(1), states=toy_frames(1).states * np.float32(0.5))
    write_episode(root, changed, toy())
    assert pq.read_schema(parquet(root, 1)).names[: len(before.names)] == before.names
    assert "states" not in pq.read_schema(parquet(root, 1)).names
    first, second = iter_episodes(root, toy())
    same(first, toy_frames(0))
    same(second, changed)


def test_refuses_to_write_frames_of_another_width(tmp_path: Path) -> None:
    root = write_toy(tmp_path / "toy", [toy_frames(0)])
    bad = dataclasses.replace(toy_frames(0), states=np.zeros((150, 32), dtype=np.float32))
    with pytest.raises(LeRobotFormatError, match=r"'observation.state'.*\(150, 16\)"):
        write_episode(root, bad, toy())


def test_states_nobody_named_may_be_narrower_than_the_action_but_not_wider(
    tmp_path: Path,
) -> None:
    unnamed = dataclasses.replace(toy(), state=None)
    frames = [dataclasses.replace(f, states=f.states[:, :9]) for f in map(toy_frames, range(2))]
    root = write_toy(tmp_path / "toy", [toy_frames(0), toy_frames(1)])
    for f in frames:
        replace_states(root, f)
    assert [f.states.shape for f in iter_episodes(root, unnamed)] == [(150, 9)] * 2
    narrow = dataclasses.replace(unnamed, action=toy().action.model_copy(
        update={"dimensions": toy().action.dimensions[:8]}))
    with pytest.raises(LeRobotFormatError, match="wider than the 8 action dims"):
        list(iter_episodes(root, narrow))


def replace_states(root: Path, frames: EpisodeFrames) -> None:
    path = parquet(root, frames.episode_index)
    table = pq.read_table(path)
    at = table.column_names.index("observation.state")
    column = pa.array(frames.states.tolist(), pa.list_(pa.float32()))
    pq.write_table(table.set_column(at, "observation.state", column), path)


def declare(root: Path, **declared: Any) -> Path:
    """Write the names of the columns into info.json, as a recorder does."""
    path = root / "meta" / "info.json"
    info = json.loads(path.read_text())
    for column, value in declared.items():
        info["features"][column.replace("__", ".")]["names"] = value
    path.write_text(json.dumps(info))
    return root


@pytest.mark.parametrize("wrap", [lambda n: n, lambda n: {"motors": n}])
def test_a_dataset_whose_names_stand_in_another_order_is_refused(
    tmp_path: Path, wrap: Callable[[list[str]], Any]
) -> None:
    """The dataset knows its own columns better than the robot's file does."""
    swapped = names(toy(), "action")
    swapped[1], swapped[5] = swapped[5], swapped[1]
    root = declare(write_toy(tmp_path / "toy", [toy_frames(0)]), action=wrap(swapped))
    with pytest.raises(LeRobotFormatError, match=f"{swapped[1]}.*column 1"):
        list(iter_episodes(root, toy()))


def test_names_that_agree_or_say_nothing_are_accepted(tmp_path: Path) -> None:
    root = write_toy(tmp_path / "toy", [toy_frames(0)])
    declare(root, action=names(toy(), "action"), observation__state=names(toy(), "state"))
    assert len(list(iter_episodes(root, toy()))) == 1
    declare(root, action=None, observation__state=[f"motor_{i}" for i in range(16)])
    assert len(list(iter_episodes(root, toy()))) == 1
