"""Clean episodes of the made-up robot toy_wheeled_hand, and its dataset on disk (DA-56).

The joints and the lift move on slow sines inside their limits; the action leads the state
by LEAD frames. The base is driven by velocities and its state is the pose they add up to.
The dataset is written with pyarrow here, not with the lane's own writer, so a mistake in
the writer cannot hide one in the reader.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from flywheel.data.config import Embodiment, load_embodiment
from flywheel.data.ingest.lerobot import EpisodeFrames

REPO = Path(__file__).resolve().parents[5]
TOY_YAML = REPO / "configs" / "embodiments" / "toy_wheeled_hand.yaml"
G1_YAML = REPO / "configs" / "embodiments" / "g1.yaml"
SPLITS = REPO / "configs" / "splits" / "default.yaml"
FPS = 30
LEAD = 2
CAMERA = "observation.images.head"
TASK = "pick up the part and put it in the bin."


def toy() -> Embodiment:
    return load_embodiment(TOY_YAML)


def names(robot: Embodiment, array: str) -> list[str]:
    layout = robot.action if array == "action" else robot.state
    assert layout is not None
    return [d.name for d in layout.dimensions]


def toy_frames(
    index: int, length: int = 150, robot: Embodiment | None = None, task: str = TASK
) -> EpisodeFrames:
    """A clean episode, its columns in the order `robot` declares."""
    robot = robot or toy()
    rng = np.random.default_rng(index)
    t = np.arange(length + LEAD) / FPS
    action: dict[str, np.ndarray] = {}
    state: dict[str, np.ndarray] = {}
    for d in sorted(robot.action.dimensions, key=lambda d: d.name):  # not by column order
        if d.limit_low is None or d.limit_high is None:
            continue
        mid, half = (d.limit_low + d.limit_high) / 2, (d.limit_high - d.limit_low) / 2
        wave = np.sin(2 * math.pi * rng.uniform(0.2, 0.4) * t + rng.uniform(0, 2 * math.pi))
        path = mid + 0.4 * half * wave
        state[d.name], action[d.name] = path[:length], path[LEAD:]
    for axis in ("x", "y", "yaw"):
        speed = 0.2 * np.sin(2 * math.pi * 0.1 * t[:length] + rng.uniform(0, 2 * math.pi))
        action[f"base.v{axis}"], state[f"base.{axis}"] = speed, np.cumsum(speed) / FPS
    frame_index = np.arange(length, dtype=np.int64)
    return EpisodeFrames(
        episode_index=index,
        task=task,
        timestamp=frame_index / FPS,
        frame_index=frame_index,
        states=np.stack([state[n] for n in names(robot, "state")], axis=1).astype(np.float32),
        action=np.stack([action[n] for n in names(robot, "action")], axis=1).astype(np.float32),
        video_frames={CAMERA: length},
    )


def write_toy(
    root: Path, episodes: Sequence[EpisodeFrames], robot: Embodiment | None = None
) -> Path:
    robot = robot or toy()
    scalars = {"timestamp": "float32", "frame_index": "int64", "episode_index": "int64",
               "index": "int64", "task_index": "int64"}
    info = {
        "codebase_version": "v2.1",
        "robot_type": "toy_wheeled_hand",
        "total_episodes": len(episodes),
        "total_frames": sum(len(e.timestamp) for e in episodes),
        "chunks_size": 1000,
        "fps": FPS,
        "data_path": "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet",
        "video_path":
            "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4",
        "features": {
            CAMERA: {"dtype": "video", "shape": [480, 640, 3]},
            robot.states_column: {"dtype": "float32", "shape": [episodes[0].states.shape[1]]},
            robot.action_column: {"dtype": "float32", "shape": [episodes[0].action.shape[1]]},
            **{k: {"dtype": v, "shape": [1]} for k, v in scalars.items()},
        },
    }
    (root / "meta").mkdir(parents=True)
    (root / "data" / "chunk-000").mkdir(parents=True)
    (root / "meta" / "info.json").write_text(json.dumps(info))
    tasks = list(dict.fromkeys(e.task for e in episodes))
    (root / "meta" / "tasks.jsonl").write_text(
        "".join(json.dumps({"task_index": i, "task": t}) + "\n" for i, t in enumerate(tasks)))
    rows, start = [], 0
    for e in episodes:
        length = len(e.timestamp)
        rows.append({"episode_index": e.episode_index, "tasks": [e.task], "length": length,
                     "dataset_from_index": start, "dataset_to_index": start + length - 1})
        table = pa.table({
            robot.states_column: _vectors(e.states),
            robot.action_column: _vectors(e.action),
            "timestamp": pa.array(e.timestamp, pa.float64()),
            "frame_index": pa.array(e.frame_index),
            "episode_index": pa.array(np.full(length, e.episode_index)),
            "index": pa.array(np.arange(start, start + length)),
            "task_index": pa.array(np.full(length, tasks.index(e.task))),
        })
        pq.write_table(table, root / "data/chunk-000" / f"episode_{e.episode_index:06d}.parquet")
        stub_mp4(root / "videos/chunk-000" / CAMERA / f"episode_{e.episode_index:06d}.mp4", length)
        start += length
    (root / "meta" / "episodes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return root


def _vectors(values: np.ndarray) -> pa.Array:
    return pa.array(values.tolist(), pa.list_(pa.float32(), values.shape[1]))


def _box(kind: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def stub_mp4(path: Path, frames: int) -> None:
    """An mp4 that holds only its frame count, which is all the reader looks at."""
    hdlr = _box(b"hdlr", bytes(8) + b"vide" + bytes(13))
    stsz = _box(b"stsz", bytes(4) + struct.pack(">II", 0, frames) + bytes(4 * frames))
    trak = _box(b"trak", _box(b"mdia", hdlr + _box(b"minf", _box(b"stbl", stsz))))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_box(b"ftyp", b"isom" + bytes(4)) + _box(b"moov", trak))
