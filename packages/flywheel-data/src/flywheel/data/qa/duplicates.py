"""The same demonstration stored twice (DA-56 4.2, D5).

Two episodes are one when their states and actions are equal to the last bit. Names, task
sentences, timestamps and videos are not compared: a copy under another label is still a
copy. An episode cut, resampled or recorded again is not found; near copies are another
problem. Only the episodes of one source are compared with each other.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from flywheel.data.ingest.lerobot import EpisodeFrames


def first_of_each(episodes: Sequence[EpisodeFrames]) -> dict[int, int]:
    """episode_index -> the smallest episode_index with the same states and action."""
    first: dict[str, int] = {}
    found = {}
    for f in sorted(episodes, key=lambda f: f.episode_index):
        found[f.episode_index] = (
            first.setdefault(_content(f), f.episode_index) if len(f.action) else f.episode_index
        )
    return found


def _content(frames: EpisodeFrames) -> str:
    digest = hashlib.sha256()
    for array in (frames.states, frames.action):
        digest.update(f"{array.shape}{array.dtype}".encode())
        digest.update(array.tobytes())
    return digest.hexdigest()
