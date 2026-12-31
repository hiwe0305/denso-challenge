"""Fixtures of the egocentric tests: a store with a small EgoDex-like sample."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from ego_data import (
    FRAMES,
    NoFaces,
    config_for,
    make_egodex,
    make_videos,
    pin_videos,
    synthetic_pose,
)
from flywheel.data.ingest.egocentric import api
from flywheel.data.ingest.egocentric.config import EgoConfig, load_config
from flywheel.data.ingest.egocentric.episodes import POSE, bundle_dir, read_bundle
from flywheel.data.ingest.egocentric.pose import save_pose
from flywheel.data.ingest.egocentric.video_source import register_videos


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "store"
    pin_videos(monkeypatch, make_egodex(root))
    monkeypatch.setenv("FW_ROOT", str(root))
    return root


@pytest.fixture
def config_path(tmp_path: Path, store: Path) -> Path:
    return config_for(tmp_path)


@pytest.fixture
def cfg(config_path: Path) -> EgoConfig:
    return load_config(config_path)


@pytest.fixture
def tray_work(tmp_path: Path, store: Path, cfg: EgoConfig) -> Path:
    """A work directory of one recording of the team, blurred, posed and cut."""
    work = tmp_path / "tray"
    record = register_videos(make_videos(tmp_path / "recordings", frames=FRAMES), cfg)
    episodes = api.ingest(record, work, cfg, store)
    api.deid(work, NoFaces(), cfg.deid.params, {"name": "none"})
    for episode in episodes:
        bundle = read_bundle(work, episode.episode_id)
        save_pose(synthetic_pose(), bundle_dir(work, episode.episode_id) / POSE,
                  np.array(bundle.intrinsic, dtype=np.float32))
    api.annotate(work, cfg)
    return work
