"""Console paths and path guards. Every other module reads paths through ``active()``."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


class PathDenied(ValueError):
    """Raised when a path leaves the allowed roots or touches protected data."""


@dataclass(frozen=True)
class ConsolePaths:
    repo: Path
    fw_root: Path

    @property
    def console_dir(self) -> Path:
        return self.fw_root / "console"

    @property
    def index(self) -> Path:
        return self.console_dir / "index"

    @property
    def sim_media(self) -> Path:
        """Sampled simulation videos and posters, served at ``/simmedia/``."""
        return self.console_dir / "media" / "sim"

    @property
    def demo_media(self) -> Path:
        """Clips shown on the story pages (one successful run), served at ``/demomedia/``."""
        return self.console_dir / "media" / "demo"

    @property
    def cache(self) -> Path:
        return self.console_dir / "cache"

    @property
    def jobs(self) -> Path:
        return self.console_dir / "jobs"

    @property
    def chat(self) -> Path:
        return self.console_dir / "chat"

    @property
    def config(self) -> Path:
        return self.console_dir / "config"

    @property
    def exports(self) -> Path:
        return self.console_dir / "exports"

    @property
    def uploads(self) -> Path:
        return self.console_dir / "uploads"

    @property
    def store(self) -> Path:
        """The console's own store root: ``FW_ROOT`` of the ``data.*`` and ``eval.*`` jobs.

        Datasets are staged (copied) here, so their sources, releases and ledger rows stay
        inside the console folder and never add to the project's records."""
        return self.console_dir / "store"

    @property
    def web(self) -> Path:
        return Path(__file__).parent / "web"

    @property
    def seed(self) -> Path:
        local = self.repo / "seed"
        return local if (local / "tasks.yaml").is_file() else Path(__file__).parent / "seed"

    @classmethod
    def from_env(cls, repo: Path | None = None) -> ConsolePaths:
        root = repo if repo is not None else _find_repo(Path.cwd())
        env = os.environ.get("FW_ROOT")
        return cls(repo=root, fw_root=Path(env).resolve() if env else root / "fwdata")


def _is_workspace(pyproject: Path) -> bool:
    try:
        return "[tool.uv.workspace]" in pyproject.read_text(encoding="utf-8")
    except OSError:
        return False


def _find_repo(start: Path) -> Path:
    start = start.resolve()
    for parent in (start, *start.parents):
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and _is_workspace(pyproject):
            return parent
    return start


_active: ConsolePaths | None = None


def set_active(p: ConsolePaths) -> None:
    global _active
    _active = p


def active() -> ConsolePaths:
    global _active
    if _active is None:
        _active = ConsolePaths.from_env()
    return _active


def guard(p: Path | str, roots: Sequence[Path]) -> Path:
    """Resolve ``p`` (following symlinks) and require it to sit under one of ``roots``."""
    resolved = Path(p).resolve()
    for part in resolved.parts:
        if part.lower() == "vault" or "holdout" in part.lower():
            raise PathDenied(f"protected path: {p}")
    for root in roots:
        if resolved.is_relative_to(root.resolve()):
            return resolved
    raise PathDenied(f"outside allowed roots: {p}")


def rebase(p: Path | str, root: Path) -> Path:
    """Map ``p``, recorded under another mount of ``root``, onto ``root``.

    Pipeline records keep the writer's absolute paths (a ``bundle.json`` ``mp4`` reads
    ``<host checkout>/fwdata/egocentric-raw/...``), while the container mounts the same data at
    ``/fwdata``. A relative path joins ``root``; an absolute path under ``root`` is kept; any
    other absolute path becomes ``root`` joined with its longest tail that exists there, or is
    returned unchanged. This only picks a candidate inside ``root``: callers still ``guard`` it.
    """
    p = Path(p)
    if not p.is_absolute():
        return root / p
    if p.is_relative_to(root):
        return p
    parts = p.parts[1:]
    for i in range(len(parts)):  # longest tail first
        cand = root.joinpath(*parts[i:])
        if cand.exists():
            return cand
    return p


def deid_only(p: Path) -> Path:
    if not p.name.endswith(".deid.mp4"):
        raise PathDenied(f"not a de-identified video: {p}")
    return p
