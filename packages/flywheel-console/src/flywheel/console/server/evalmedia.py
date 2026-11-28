"""``/evalmedia/<run>/<i>/<left|right>``: the eval videos of a run, read-only, by whitelist.

A run serves videos only when the **seed** manifest gives it a ``videos`` key (``seed/tasks.yaml``,
design 2026-11-29 §7, V1: run M only) and no round lists it under ``withhold_runs`` or
``withhold_eval``. The file is the ``left`` or ``right`` path of the manifest row whose ``i`` is
asked, resolved inside the manifest's own folder; the URL never names a path. Anything else is
not found: an unknown or hidden run, an ``i`` not listed (or listed twice), another side, a path
that leaves the folder or a file that is gone.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from flywheel.console.index import jig
from flywheel.console.paths import PathDenied, guard

PREFIX = jig.EVALMEDIA + "/"
SIDES = ("left", "right")

_rows_cache: dict[Path, tuple[tuple[int, int], dict[int, dict[str, Any]]]] = {}


def _hidden(manifest: Any) -> set[str]:
    """Run ids no round presents (``withhold_runs``) or whose result a round holds back
    (``withhold_eval``), across every round: a run id hidden anywhere serves nothing."""
    out: set[str] = set()
    for r in manifest.rounds:
        out.update(str(x) for x in r.withhold_runs)
        out.update(str(x) for x in r.withhold_eval)
    return out


def _videos_file(manifest: Any, run_id: str) -> str | None:
    """The ``videos`` path of a shown run with that id; None if no such run declares one."""
    if run_id in _hidden(manifest):
        return None
    for rnd in manifest.rounds:
        for run in rnd.shown_runs:
            if run.id == run_id and run.videos:
                return str(run.videos)
    return None


def _by_i(file: Path) -> dict[int, dict[str, Any]]:
    """Manifest rows keyed ``i`` (an ``i`` listed twice is dropped), read again on change."""
    st = file.stat()
    key = (st.st_mtime_ns, st.st_size)
    hit = _rows_cache.get(file)
    if hit is None or hit[0] != key:
        rows = jig.video_rows(file)
        twice = Counter(r["i"] for r in rows)
        hit = (key, {int(r["i"]): r for r in rows if twice[r["i"]] == 1})
        _rows_cache[file] = hit
    return hit[1]


def resolve(fw_root: Path, manifest: Any, urlpath: str) -> Path | None:
    """The video file ``urlpath`` (``/evalmedia/<run>/<i>/<side>``) names, or None."""
    if not urlpath.startswith(PREFIX):
        return None
    parts = urlpath[len(PREFIX) :].split("/")
    if len(parts) != 3:
        return None
    run_id, i, side = parts
    if side not in SIDES or not i.isdigit() or len(i) > 6:
        return None
    rel = _videos_file(manifest, run_id)
    if rel is None:
        return None
    file = fw_root / rel
    try:
        row = _by_i(file).get(int(i))
        if row is None:
            return None
        folder = file.parent
        fp = guard(folder / str(row[side]), [folder])
    except (PathDenied, ValueError, OSError):
        return None
    if fp.suffix.lower() != ".mp4" or not fp.is_file():
        return None
    return fp
