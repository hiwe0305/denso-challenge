"""Ids, builder types and small constructors the bench tests share."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from flywheel.contracts.agentqa import AgentReport
from flywheel.contracts.artifacts import Defect

T0 = datetime(2026, 11, 5, 8, 0, tzinfo=timezone.utc)
INJECTED = "bench-aaaaaaaaaaaa"
CLEAN = "bench-bbbbbbbbbbbb"

Seal = Callable[[Path, str, Sequence[Defect]], Path]
QAWork = Callable[[Path, str, int, Mapping[int, Sequence[str]]], Path]
Report = Callable[..., AgentReport]


def defect(target: str, code: str, kind: str, **params: str | int) -> Defect:
    return Defect(target_ref=target, code=code, parameters={"kind": kind, **params})


def ep_id(copy_id: str, index: int) -> str:
    return f"ep_{copy_id[-4:]}{index:012d}"
