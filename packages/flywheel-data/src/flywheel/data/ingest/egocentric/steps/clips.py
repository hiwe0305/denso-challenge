"""The clips of one egocentric work directory, opened behind the de-identification gate.

`root` points at the source's folder when the work directory was copied from another
machine (records hold absolute paths). Only the place changes: every hash of the record is
still checked, so a moved folder with other videos is refused.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from flywheel.data.ingest.egocentric import api
from flywheel.data.ingest.egocentric.episodes import Bundle, read_bundle, read_episodes
from flywheel.data.ingest.egocentric.source import EgoSourceRecord
from flywheel.data.ingest.egocentric.steps.sheet import Clip
from flywheel.data.ingest.egocentric.video import numbered_copy

FramesOf = Callable[[Sequence[int]], list[bytes]]


@dataclass(frozen=True)
class WorkClips:
    work: Path
    source: EgoSourceRecord
    bundles: dict[str, Bundle]  # episode id -> bundle, every one behind an open gate

    def clip(self, eid: str) -> Clip:
        b = self.bundles[eid]
        return Clip(eid, b.task, b.frames, b.fps, b.objects)

    def frames_of(self, eid: str, max_side: int) -> FramesOf:
        return api.frames_reader(self.bundles[eid], max_side, self.source)

    def video(self, eid: str) -> Path:
        return api.video_of(self.bundles[eid], self.source)


def open_work(work: Path, root: Path | None = None) -> WorkClips:
    """Gate every episode and check the files before anything reads a frame."""
    recorded = api.read_source(work)
    source = recorded if root is None else replace(recorded, root=str(root.resolve()))
    on_disk = api.deid_hashes(source)
    bundles = {}
    for episode in read_episodes(work):
        api.require_gate(episode, source, on_disk)
        bundle = read_bundle(work, episode.episode_id)
        if root is not None:
            relative = Path(bundle.mp4).relative_to(recorded.root)
            bundle = replace(bundle, mp4=str(source.path(relative.as_posix())))
        bundles[episode.episode_id] = bundle
    api.check_unchanged(source)
    return WorkClips(work, source, bundles)


def write_numbered(clips: WorkClips, ids: Sequence[str], out: Path, slow_down: int) -> None:
    for eid in ids:
        numbered_copy(clips.video(eid), out / f"{eid}.mp4", clips.bundles[eid].fps / slow_down)
