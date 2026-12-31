"""`configs/data/egocentric-steps.yaml`: modes, prompts' settings, models and gate values.

Every key is required and an unknown one is an error, as in `egocentric.yaml`.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeVar

import yaml
from flywheel.data.api import ConfigError
from flywheel.data.ingest.egocentric.config import ModelConfig, _hosts, _keys, _mapping

DEFAULT = Path("configs/data/egocentric-steps.yaml")
Mode = Literal["shadow", "assisted", "auto"]
MODES: tuple[Mode, ...] = ("shadow", "assisted", "auto")
EVIDENCE = ("none", "rule", "dtw", "model")


@dataclass(frozen=True)
class CutConfig:
    evidence: str
    max_gap_s: float
    dtw_references: int
    position_weight: float


@dataclass(frozen=True)
class AskConfig:
    passes: int
    frames_in_step: int
    frames_around: int
    seed: int


@dataclass(frozen=True)
class AssistedGate:
    correct_low: float
    caught: float


@dataclass(frozen=True)
class AutoGate:
    correct_low: float
    caught: float
    within_share: float
    coverage: float


@dataclass(frozen=True)
class GateConfig:
    tiou_margin: float
    within_s: float
    assisted: AssistedGate
    auto: AutoGate
    wrong_per_kind: int


@dataclass(frozen=True)
class AuditConfig:
    share: float
    min_steps: int
    correct_low: float
    early_errors: int


@dataclass(frozen=True)
class AnswerConfig:
    seed: int
    tune_share: float
    blank_steps: int
    slow_down: int


@dataclass(frozen=True)
class StepsConfig:
    version: str
    sha256: str
    modes: dict[str, Mode]
    cut: CutConfig
    ask: AskConfig
    labeler: ModelConfig
    checker: ModelConfig
    timeout_s: float
    max_image_side_px: int
    local_hosts: tuple[str, ...]
    gate: GateConfig
    audit: AuditConfig
    answers: AnswerConfig


T = TypeVar("T")


def load_steps_config(path: Path = DEFAULT) -> StepsConfig:
    raw = path.read_bytes()
    data = _mapping(yaml.safe_load(raw), str(path))
    _keys(data, ("version", "modes", "cut", "ask", "models", "gate", "audit", "answers"),
          str(path))
    modes = _mapping(data["modes"], "modes")
    for task, mode in modes.items():
        if mode not in MODES:
            raise ConfigError(f"modes.{task} {mode!r} is not one of {', '.join(MODES)}")
    models = _mapping(data["models"], "models")
    _keys(models, ("labeler", "checker", "timeout_s", "max_image_side_px", "local_hosts"),
          "models")
    gate = _mapping(data["gate"], "gate")
    gate["assisted"] = _build(AssistedGate, gate.get("assisted"), "gate.assisted")
    gate["auto"] = _build(AutoGate, gate.get("auto"), "gate.auto")
    cut = _build(CutConfig, data["cut"], "cut")
    if cut.evidence not in EVIDENCE:
        raise ConfigError(f"cut.evidence {cut.evidence!r} is not one of {', '.join(EVIDENCE)}")
    ask = _build(AskConfig, data["ask"], "ask")
    if ask.passes < 1 or ask.frames_in_step < 1 or ask.frames_around < 0:
        raise ConfigError("ask: passes and frames_in_step must be at least 1")
    return StepsConfig(
        version=str(data["version"]), sha256=hashlib.sha256(raw).hexdigest(), modes=modes,
        cut=cut, ask=ask,
        labeler=_build(ModelConfig, models["labeler"], "models.labeler"),
        checker=_build(ModelConfig, models["checker"], "models.checker"),
        timeout_s=float(models["timeout_s"]), max_image_side_px=int(models["max_image_side_px"]),
        local_hosts=_hosts(models["local_hosts"]),
        gate=_build(GateConfig, gate, "gate"), audit=_build(AuditConfig, data["audit"], "audit"),
        answers=_build(AnswerConfig, data["answers"], "answers"),
    )


def _build(kind: type[T], value: Any, where: str) -> T:
    try:
        return kind(**_mapping(value, where))
    except TypeError as error:
        raise ConfigError(f"{where}: {error}") from error
