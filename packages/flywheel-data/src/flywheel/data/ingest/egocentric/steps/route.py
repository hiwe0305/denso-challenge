"""Which steps may skip the person, and the files of a clip (design 5.1, 5.4).

    steps.parquet      columns of segments.parquet and `route`:
                       auto      accepted without a person
                       reviewed  a person settled it
                       pending   waits for a person; a reader of the file skips it
    step_labels.json   the record of the run: raw answers, the check, the conditions that failed
    step_review.json   the steps as a person settled them; while it exists steps.parquet is
                       made from it, never from a run
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast, get_args

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from flywheel.contracts.segments import Segment
from flywheel.data.ingest.egocentric.files import replacing
from flywheel.data.ingest.egocentric.segments import TABLE_SCHEMA, LabelSource
from flywheel.data.ingest.egocentric.steps.ask import Asked, Verdict
from flywheel.data.ingest.egocentric.steps.config import Mode
from flywheel.data.ingest.egocentric.steps.vocab import TaskVocab

STEPS = "steps.parquet"
STEP_LABELS = "step_labels.json"
STEP_REVIEW = "step_review.json"
Route = Literal["auto", "reviewed", "pending"]
STEPS_SCHEMA = TABLE_SCHEMA.append(pa.field("route", pa.string(), nullable=False))
CONDITIONS = ("mode", "sure", "checker", "boundary", "order", "qa")


@dataclass(frozen=True)
class Step:
    frame_start: int
    frame_end: int  # exclusive
    step_id: str
    description: str
    label_source: LabelSource
    route: Route


def failed_conditions(*, mode: Mode, asked: Asked, verdict: Verdict, gap_s: float,
                      max_gap_s: float, task: TaskVocab, index: int, qa_ok: bool,
                      objects: Sequence[str]) -> list[str]:
    """The conditions of design 5.4 that keep step `index` from being accepted alone. An object
    that is neither the task's nor the clip's own (`objects`) is no sure answer: a model picked
    one of the distractors."""
    known = asked.label.object in (*task.objects, *objects)
    in_order = task.sequence is None or (
        index < len(task.sequence) and task.sequence[index].verb == asked.label.verb)
    held = {"mode": mode == "auto", "sure": asked.sure and known, "checker": verdict == "correct",
            "boundary": gap_s <= max_gap_s, "order": in_order, "qa": qa_ok}
    return [name for name in CONDITIONS if not held[name]]


def to_steps(record: Mapping[str, Any]) -> list[Step]:
    """The steps of a run's record."""
    return [Step(s["start"], s["end"], s["label"]["verb"], s["sentence"] or "unknown step",
                 "model", "pending" if s["failed"] else "auto") for s in record["steps"]]


def write_steps(path: Path, steps: Sequence[Step], fps: float) -> None:
    rows = [{**Segment(t_start=s.frame_start / fps, t_end=s.frame_end / fps, step_id=s.step_id,
                       description=s.description, label_source=s.label_source).model_dump(),
             "frame_start": s.frame_start, "frame_end": s.frame_end, "route": s.route}
            for s in steps]
    with replacing(path) as temporary:
        pq.write_table(pa.Table.from_pylist(rows, schema=STEPS_SCHEMA), temporary)


def read_steps(path: Path) -> list[Step]:
    table = pq.read_table(path)
    if not table.schema.equals(STEPS_SCHEMA, check_metadata=False):
        raise ValueError(f"{path}: not the steps schema")
    steps = []
    for row in table.to_pylist():
        if row["route"] not in get_args(Route):
            raise ValueError(f"{path}: route {row['route']!r}")
        start, end, route = row.pop("frame_start"), row.pop("frame_end"), row.pop("route")
        segment = Segment.model_validate(row)
        steps.append(Step(start, end, segment.step_id, segment.description,
                          segment.label_source, cast(Route, route)))
    return steps
