"""When a task may run above `shadow`, and when it falls back (design 5.5, 6.2).

A gate report is bound to a fingerprint of everything that changes an answer: vocabulary,
prompts, models, the settings of the cut and the questions, the gate and audit values, the
rules of QA and segments, and the tuning answers. Change one and the report no longer
opens anything.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from math import sqrt
from pathlib import Path
from typing import Any

from flywheel.data.api import ConfigError
from flywheel.data.ingest.egocentric.config import EgoConfig
from flywheel.data.ingest.egocentric.files import write_text
from flywheel.data.ingest.egocentric.steps.ask import PROMPTS_SHA
from flywheel.data.ingest.egocentric.steps.config import AuditConfig, Mode, StepsConfig
from flywheel.data.ingest.egocentric.steps.vocab import Vocab


@dataclass(frozen=True)
class GateReport:
    task: str
    fingerprint: str
    attempt: int  # how many times this task's scoring clips have been scored
    assisted: bool
    auto: bool
    metrics: dict[str, Any]

    def write(self, folder: Path) -> Path:
        """One file per attempt: an earlier score is never written over."""
        path = folder / f"{self.task}-{self.attempt}.json"
        if path.exists():
            raise ValueError(f"{path} exists; a gate score is written once")
        write_text(path, json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n")
        return path


@dataclass(frozen=True)
class Audit:
    """A person's look at one accepted step."""

    task: str
    fingerprint: str
    episode_id: str
    frame_start: int
    correct: bool


def read_reports(folder: Path, task: str) -> list[GateReport]:
    """Every score of a task, oldest first."""
    found = [GateReport(**json.loads(p.read_text(encoding="utf-8")))
             for p in folder.glob(f"{task}-*.json")]
    return sorted((r for r in found if r.task == task), key=lambda r: r.attempt)


def report_for(reports: Sequence[GateReport], now: str) -> GateReport | None:
    """The score of the present settings, else the last one, for the refusal to name why."""
    same = [r for r in reports if r.fingerprint == now]
    found = same or reports
    return found[-1] if found else None


def next_attempt(earlier: Sequence[GateReport], clip_ids: Sequence[str], now: str) -> int:
    """One score per locked setting: a second try with the same one would only draw again.
    From the third score on, the scoring clips must hold some no earlier score saw
    (design 6.1): tuning against the same clips would otherwise pass the gate in time."""
    attempt = len(earlier) + 1
    if any(r.fingerprint == now and set(clip_ids) <= set(r.metrics["clip_ids"]) for r in earlier):
        raise ValueError("these clips were already scored with the same settings")
    seen = {eid for r in earlier for eid in r.metrics["clip_ids"]}
    if attempt >= 3 and set(clip_ids) <= seen:
        raise ValueError(f"score number {attempt} needs scoring clips that no earlier score used")
    return attempt


def wilson_low(right: int, n: int, z: float = 1.96) -> float:
    """Lower end of the 95 % Wilson interval; 0 without a sample."""
    if n == 0:
        return 0.0
    p = right / n
    middle = p + z * z / (2 * n)
    spread = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (middle - spread) / (1 + z * z / n))


def fingerprint(vocab: Vocab, cfg: StepsConfig, ego: EgoConfig, answers_sha: str) -> str:
    """`modes` is left out: opening a mode must not close the gate that allows it."""
    parts = {"vocab": vocab.sha256, "prompts": PROMPTS_SHA, "cut": asdict(cfg.cut),
             "ask": asdict(cfg.ask), "labeler": asdict(cfg.labeler),
             "checker": asdict(cfg.checker), "max_side": cfg.max_image_side_px,
             "gate": asdict(cfg.gate),
             "audit": asdict(cfg.audit),
             "qa": {name: asdict(rule) for name, rule in ego.qa.items()},
             "segment": asdict(ego.segment), "answers": answers_sha}
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def fallen_back(audits: Iterable[Audit], cfg: AuditConfig) -> bool:
    """Too many accepted steps were wrong since the mode opened."""
    looked = [a.correct for a in _last_looks(audits).values()]
    wrong = looked.count(False)
    if len(looked) < cfg.min_steps:
        return wrong >= cfg.early_errors
    return wilson_low(len(looked) - wrong, len(looked)) < cfg.correct_low


def _last_looks(audits: Iterable[Audit]) -> dict[tuple[str, str, str, int], Audit]:
    """One look per step, the last one: a sheet may be applied again after a correction."""
    return {(a.task, a.fingerprint, a.episode_id, a.frame_start): a for a in audits}


def allowed_mode(task: str, configured: Mode, report: GateReport | None, now: str,
                 audits: Iterable[Audit], cfg: AuditConfig) -> Mode:
    """The mode `task` runs in; ConfigError when the config asks for one that is not earned."""
    if configured == "shadow":
        return "shadow"
    if report is None:
        raise ConfigError(f"modes.{task} is {configured}, but no gate report exists;"
                          " run `fw egocentric steps score`")
    if report.task != task or report.fingerprint != now:
        raise ConfigError(f"modes.{task} is {configured}, but the vocabulary, a prompt, a model,"
                          " a setting or the tuning answers changed since the gate was scored")
    if not getattr(report, configured):
        raise ConfigError(f"modes.{task} is {configured}, but the gate report did not pass it")
    if configured == "auto" and fallen_back(
            (a for a in audits if a.task == task and a.fingerprint == now), cfg):
        return "assisted"
    return configured


def read_audits(path: Path) -> list[Audit]:
    if not path.is_file():
        return []
    return [Audit(**json.loads(line)) for line in path.read_text().splitlines() if line]


def append_audits(path: Path, audits: Iterable[Audit]) -> None:
    """Append only: a look with another result is another row, the same look again is none."""
    known = set(_last_looks(read_audits(path)).values())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.writelines(json.dumps(asdict(a), ensure_ascii=False) + "\n" for a in audits
                       if a not in known)
