"""An embodiment file names every dimension, its unit and the columns (DA-56 task 3.1)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from flywheel.data.config import ConfigError, default_embodiment, load_embodiment
from toy_data import G1_YAML, TOY_YAML


@pytest.fixture
def edited(tmp_path: Path) -> Callable[[Callable[[dict[str, Any]], object]], Path]:
    """The toy robot's file with one thing changed."""

    def write(change: Callable[[dict[str, Any]], object]) -> Path:
        data = yaml.safe_load(TOY_YAML.read_text())
        change(data)
        path = tmp_path / "robot.yaml"
        path.write_text(yaml.safe_dump(data))
        return path

    return write


def dims(data: dict[str, Any], key: str = "action_layout") -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = data[key]["dimensions"]
    return found


def test_the_toy_robot_differs_from_g1_where_the_code_assumed_g1() -> None:
    toy = load_embodiment(TOY_YAML)
    assert toy.state is not None
    assert (len(toy.action.dimensions), len(toy.state.dimensions)) == (16, 16)
    assert toy.embodiment_id == "toy_wheeled_hand@1"
    assert (toy.states_column, toy.action_column) == ("observation.state", "action")
    lift = toy.action.dimensions[3]
    assert lift.unit == "m" and lift.limit_low is not None
    action = [d.name for d in toy.action.dimensions]
    state = [d.name for d in toy.state.dimensions]
    assert action.index("arm_elbow") != state.index("arm_elbow")


def test_g1_is_the_default_and_keeps_its_widths_and_id() -> None:
    g1 = load_embodiment(G1_YAML)
    assert default_embodiment() == g1
    assert g1.state is not None
    assert (len(g1.action.dimensions), len(g1.state.dimensions)) == (36, 32)
    assert g1.embodiment_id == "g1_sonic_dwbc@1"
    assert (g1.states_column, g1.action_column) == ("states", "action")
    angles = [i for i, d in enumerate(g1.action.dimensions) if d.unit == "rad"]
    assert angles == [*range(31), 35]
    assert [d.name for d in g1.state.dimensions] == [d.name for d in g1.action.dimensions[:32]]


def test_a_file_without_state_layout_and_columns_reads_as_before(
    edited: Callable[..., Path]
) -> None:
    robot = load_embodiment(edited(lambda d: (d.pop("state_layout"), d.pop("columns"))))
    assert robot.state is None
    assert (robot.states_column, robot.action_column) == ("states", "action")


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d.pop("embodiment_id"), "embodiment_id"),
        (lambda d: dims(d)[5].pop("unit"), "unit.*arm_shoulder"),
        (lambda d: dims(d, "state_layout")[3].pop("unit"), "state_layout.*unit.*lift"),
        (lambda d: dims(d, "state_layout")[3].update(unit="rad"), "lift.*'m'.*'rad'"),
        (lambda d: d.update(columns={"states": "timestamp", "action": "action"}), "timestamp"),
        (lambda d: d.update(columns={"states": "action", "action": "action"}), "same column"),
        (lambda d: d.update(columns={"states": "s"}), "columns: missing"),
    ],
)
def test_a_file_that_cannot_be_checked_is_refused(
    edited: Callable[..., Path], change: Callable[[dict[str, Any]], object], message: str
) -> None:
    with pytest.raises(ConfigError, match=message):
        load_embodiment(edited(change))


def test_state_names_that_match_no_joint_are_refused(edited: Callable[..., Path]) -> None:
    """Names that pair nothing would switch every action-state check off in silence."""

    def rename(data: dict[str, Any]) -> None:
        for d in dims(data, "state_layout"):
            d["name"] = "measured_" + d["name"]

    with pytest.raises(ConfigError, match="no joint"):
        load_embodiment(edited(rename))
