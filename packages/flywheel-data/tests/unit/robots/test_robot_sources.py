"""A real robot's teleop is registered under the id of its embodiment file (3.3, AC 9)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click import unstyle
from flywheel.data.cli import app
from flywheel.data.ingest.lerobot import iter_episodes
from flywheel.data.ingest.sources import dump_source, load_source, register_source, to_episode
from toy_data import G1_YAML, REPO, SPLITS, TOY_YAML, toy, toy_frames, write_toy
from typer.testing import CliRunner

QA_TOY = REPO / "configs" / "data" / "qa-toy_wheeled_hand.yaml"
REPLAY_TOY = QA_TOY.with_name("replay-toy_wheeled_hand.yaml")
TELEOP = ["--source-detail", "robot_teleop", "--license", "internal"]


@pytest.fixture
def dataset(store: Path) -> Path:
    return write_toy(store / "toy", [toy_frames(i) for i in range(3)])


def run(*args: object, code: int = 0) -> str:
    result = CliRunner().invoke(app, [str(a) for a in args])
    assert result.exit_code == code, result.output
    return unstyle(result.output)  # CI colours the usage errors


def test_an_episode_carries_the_robot_and_the_class_it_was_given(dataset: Path) -> None:
    source = register_source(dataset, "robot_teleop", "internal", "restricted", robot=toy())
    frames = next(iter_episodes(dataset, toy()))
    episode = to_episode(frames, source, "train")
    assert episode.embodiment_id == "toy_wheeled_hand@1"
    assert episode.meta.source_detail == "robot_teleop"
    assert (episode.source_kind, episode.action_quality) == ("teleop", "measured")
    assert (episode.operator_kind, episode.is_root) == ("human", True)
    assert episode.data_class == "restricted"
    assert load_source(dump_source(source)) == source


def test_teleop_of_a_real_robot_needs_the_robots_file(dataset: Path) -> None:
    with pytest.raises(ValueError, match="robot_teleop.*embodiment file"):
        register_source(dataset, "robot_teleop", "internal", "internal")


def test_a_g1_source_is_not_registered_as_another_robot(dataset: Path) -> None:
    with pytest.raises(ValueError, match="psi_data.*g1_sonic_dwbc@1.*toy_wheeled_hand@1"):
        register_source(dataset, "psi_data", "unknown", "public", robot=toy())


def test_a_source_file_from_before_the_robot_was_recorded_still_loads(dataset: Path) -> None:
    source = register_source(dataset, "psi_data", "unknown", "public")
    old = json.loads(dump_source(source))
    del old["embodiment_id"]
    assert load_source(json.dumps(old)) == source


def test_ingest_without_a_data_class_writes_nothing(dataset: Path, store: Path) -> None:
    output = run("ingest", dataset, *TELEOP, "--layout", TOY_YAML, code=2)
    assert "data-class" in output
    assert not (store / "pipeline").exists()


def test_a_dataset_ingest_cannot_read_is_refused_in_one_line(dataset: Path, store: Path) -> None:
    args = [*TELEOP, "--data-class", "internal", "--layout", TOY_YAML]
    info = dataset / "meta" / "info.json"
    info.write_text(info.read_text().replace('"v2.1"', '"v3.0"'))
    assert "codebase_version 'v3.0', expected 'v2.1'" in run("ingest", dataset, *args, code=2)
    assert "no LeRobot info.json" in run("ingest", store / "typo", *args, code=2)


def test_the_four_commands_on_another_robot(dataset: Path, store: Path) -> None:
    output = run("ingest", dataset, *TELEOP, "--data-class", "internal", "--layout", TOY_YAML)
    work = Path(output.split("work: ")[1].split()[0])
    config = ["--config", QA_TOY, "--split-plan", SPLITS]
    assert "{'pass': 3, 'flag': 0, 'quarantine': 0, 'reject': 0}" in run(
        "qa", work, *config, "--layout", TOY_YAML, "--replay-config", REPLAY_TOY)
    run("release", work, "--name", "toy", "--split-plan", SPLITS)
    release = json.loads((store / "releases" / "toy" / "release.json").read_text())
    assert release["embodiment_id"] == "toy_wheeled_hand@1"
    run("report", work)
    assert "robot_teleop" in (work / "report" / "index.html").read_text()


def test_qa_with_the_file_of_another_robot_is_refused(dataset: Path) -> None:
    output = run("ingest", dataset, *TELEOP, "--data-class", "internal", "--layout", TOY_YAML)
    work = Path(output.split("work: ")[1].split()[0])
    output = run("qa", work, "--config", QA_TOY, "--split-plan", SPLITS, "--layout", G1_YAML,
                 code=2)
    assert "toy_wheeled_hand@1" in output and "g1_sonic_dwbc@1" in output
    assert not (work / "qa").exists()


def test_a_lift_past_its_limit_is_reported_in_metres(store: Path) -> None:
    frames = toy_frames(0)
    frames.action[40, 3] = 0.55  # lift, limit 0.4 m
    dataset = write_toy(store / "toy", [frames, toy_frames(1)])
    output = run("ingest", dataset, *TELEOP, "--data-class", "internal", "--layout", TOY_YAML)
    work = Path(output.split("work: ")[1].split()[0])
    run("qa", work, "--config", QA_TOY, "--split-plan", SPLITS, "--layout", TOY_YAML)
    first = json.loads((work / "qa" / "reports.jsonl").read_text().splitlines()[0])
    assert first["decision"] == "reject"
    assert "past a joint limit (m) = 0.15" in " ".join(first["reasons"])
