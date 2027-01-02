"""The stats files are written and checked under the robot's own column names (3.2)."""

from __future__ import annotations

import json
from pathlib import Path

from flywheel.data.config import load_layout, load_qa_config
from flywheel.data.ingest.lerobot import iter_episodes
from flywheel.data.inject.stats import write_stats
from flywheel.data.qa.checks import dataset_checks
from toy_data import G1_YAML, REPO, SPLITS, toy, toy_frames, write_toy


def test_wrong_state_stats_of_another_robot_are_found(tmp_path: Path) -> None:
    root = write_toy(tmp_path / "toy", [toy_frames(0), toy_frames(1)])
    write_stats(root, robot=toy())
    shipped = json.loads((root / "meta" / "stats.json").read_text())
    assert len(shipped["observation.state"]["mean"]) == 16 and "states" not in shipped

    cfg = load_qa_config(REPO / "configs/data/qa.yaml", load_layout(G1_YAML), SPLITS)
    frames = list(iter_episodes(root, toy()))
    found = {f.check.name: f.check.passed for f in dataset_checks(root, frames, cfg, robot=toy())}
    assert found == {"stats_json.observation.state": True, "stats_json.action": True,
                     "episodes_stats.action": True, "episodes_stats.timestamp": True}

    shipped["observation.state"]["mean"][3] += 0.1
    (root / "meta" / "stats.json").write_text(json.dumps(shipped))
    found = {f.check.name: f.check.passed for f in dataset_checks(root, frames, cfg, robot=toy())}
    assert found["stats_json.observation.state"] is False
