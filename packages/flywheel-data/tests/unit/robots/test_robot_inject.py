"""Defects go into the dims their unit allows, on any robot (3.5)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from flywheel.contracts.artifacts import ActionLayout
from flywheel.data.config import load_embodiment
from flywheel.data.ingest.lerobot import iter_episodes
from flywheel.data.inject.applied import defect_applied
from flywheel.data.inject.build import main
from flywheel.data.inject.data_defects import DataDefectInjector, NotApplicable
from flywheel.data.inject.lerobot_copy import clean_copy, frames_to_data, inject_copy
from toy_data import FPS, G1_YAML, TOY_YAML, names, toy, toy_frames, write_toy

ACTION = names(toy(), "action")
ROTATING = {n for n in ACTION if n.startswith(("arm_", "hand_"))}


def hit(kind: str, layout: ActionLayout | None = None) -> set[str]:
    """The dims 200 seeds put this defect in."""
    episode = frames_to_data(toy_frames(0, length=12), FPS, 1000)
    found = set()
    for seed in range(200):
        injector = DataDefectInjector(rng_seed=seed, layout=layout or toy().action)
        after, defect = getattr(injector, f"inject_{kind}")(episode)
        assert defect_applied(episode, after, defect)
        found.add(ACTION[int(defect.parameters["dimension"])])
    return found


def test_each_kind_reaches_the_dims_its_unit_allows_and_no_other() -> None:
    assert hit("unit_deg_rad") == ROTATING  # no lift, no base speed in rad/s
    assert hit("joint_jump") == ROTATING  # its size is in rad
    assert hit("joint_limit_exceeded") == ROTATING | {"lift"}
    assert hit("action_sign_flip") == set(ACTION)


def test_a_lift_goes_past_its_own_limit_in_metres() -> None:
    episode = frames_to_data(toy_frames(0, length=12), FPS, 1000)
    lift = toy().action.dimensions[ACTION.index("lift")]
    only = ActionLayout(dimensions=[
        d if d.name == "lift" else d.model_copy(update={"masked": True})
        for d in toy().action.dimensions])
    _, defect = DataDefectInjector(layout=only).inject_joint_limit_exceeded(episode)
    assert defect.parameters["exceeded_value"] == pytest.approx(0.5)  # 25 % of 0.4 m over
    assert defect.parameters["limit_high"] == lift.limit_high
    with pytest.raises(NotApplicable):
        DataDefectInjector(layout=only).inject_unit_deg_rad(episode)


def test_g1_keeps_the_dims_of_design_9_2() -> None:
    from flywheel.data.inject.data_defects import angle_dims, limited_dims, turning_joints

    g1 = load_embodiment(G1_YAML).action
    assert turning_joints(g1) == limited_dims(g1) == tuple(range(31))
    assert angle_dims(g1) == (*range(31), 35)


def test_both_copies_of_another_robots_dataset(tmp_path: Path) -> None:
    source = write_toy(tmp_path / "toy", [toy_frames(i, length=30) for i in range(40)])
    manifest = inject_copy(source, tmp_path / "a", robot=toy())
    clean_copy(source, tmp_path / "b", robot=toy())
    assert len(manifest.defects) == 33
    before = {f.episode_index: f for f in iter_episodes(source, toy())}
    bad = {int(d.target_ref.removeprefix("episode_")) for d in manifest.defects}
    for after in iter_episodes(tmp_path / "a", toy()):
        if after.episode_index not in bad:
            assert (after.action == before[after.episode_index].action).all()
    for after in iter_episodes(tmp_path / "b", toy()):
        assert (after.states == before[after.episode_index].states).all()


def test_the_build_command_takes_the_robots_file(tmp_path: Path) -> None:
    source = write_toy(tmp_path / "toy", [toy_frames(i, length=30) for i in range(40)])
    assert main(["--source", str(source), "--out", str(tmp_path / "bench"),
                 "--layout", str(TOY_YAML), "--store", str(tmp_path)]) == 0
    copies = sorted((tmp_path / "bench" / "copies").iterdir())
    assert len(copies) == 2
    assert all(len(list(iter_episodes(c, toy()))) == 40 for c in copies)
    assert yaml.safe_load(TOY_YAML.read_text())["embodiment_id"] == toy().embodiment_id
