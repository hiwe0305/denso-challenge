"""A person settles the steps a run left open, and looks again at a share of the accepted ones.

`export` writes the clips to look at on the sheet of `sheet.py`, filled with the run's
labels; `apply` writes the person's steps back as `reviewed`. Accepted steps drawn for an
audit are named in `audit.json` beside the sheet, and each becomes one `Audit`: right when
the person left its label alone and its start within `within_s`.
"""

from __future__ import annotations

import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flywheel.data.ingest.egocentric.episodes import bundle_dir
from flywheel.data.ingest.egocentric.files import write_text
from flywheel.data.ingest.egocentric.steps.gate import Audit
from flywheel.data.ingest.egocentric.steps.route import STEPS, Step, read_steps, write_steps
from flywheel.data.ingest.egocentric.steps.sheet import (
    Clip,
    SheetClip,
    SheetStep,
    read_sheet,
    write_sheet,
)
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel, Vocab, sentence

SHEET, AUDIT = "steps.csv", "audit.json"


@dataclass(frozen=True)
class Exported:
    clips: int
    open_steps: int
    audited: int


def export(work: Path, records: Mapping[str, Mapping[str, Any]], clips: Mapping[str, Clip],
           vocab: Vocab, share: float, seed: int, blank_steps: int, out: Path) -> Exported:
    waiting, accepted = set(), []
    open_steps = 0
    for eid in sorted(records):
        steps = read_steps(bundle_dir(work, eid) / STEPS)
        pending = sum(s.route == "pending" for s in steps)
        open_steps += pending
        if pending:
            waiting.add(eid)
        accepted += [(eid, s.frame_start) for s in steps if s.route == "auto"]
    count = min(len(accepted), max(1, round(share * len(accepted)))) if accepted else 0
    drawn = sorted(random.Random(seed).sample(accepted, count))
    chosen = sorted(waiting | {eid for eid, _ in drawn})
    write_sheet(out / SHEET, [_filled(clips[e], records[e]) for e in chosen], vocab, blank_steps)
    write_text(out / AUDIT, json.dumps([list(d) for d in drawn]) + "\n")
    return Exported(len(chosen), open_steps, len(drawn))


def apply(work: Path, records: Mapping[str, Mapping[str, Any]], folder: Path, vocab: Vocab,
          within_s: float) -> list[Audit]:
    """Write every clip of the sheet back; returns the audits, for the caller to append."""
    answers = read_sheet(folder / SHEET, vocab)
    if unknown := sorted(answers.keys() - records.keys()):
        raise ValueError(f"clips of the sheet have no run: {', '.join(unknown[:5])}")
    audits = []
    for eid, start in json.loads((folder / AUDIT).read_text()):
        if eid not in answers:
            raise ValueError(f"{eid} was drawn for an audit but is not on the sheet")
        step = next((s for s in records[eid]["steps"] if s["start"] == start), None)
        if step is None:
            raise ValueError(f"{eid}: no step at frame {start}; it was run again since the export")
        audits.append(Audit(records[eid]["task"], records[eid]["fingerprint"], eid, start,
                            _left_alone(step, answers[eid], within_s)))
    settled = {eid: _reviewed(a, vocab) for eid, a in answers.items()}
    for eid, steps in settled.items():
        write_steps(bundle_dir(work, eid) / STEPS, steps, answers[eid].clip.fps)
    return audits


def _filled(clip: Clip, record: Mapping[str, Any]) -> SheetClip:
    return SheetClip(clip, tuple(SheetStep(s["start"], StepLabel(**s["label"]))
                                 for s in record["steps"]))


def _left_alone(step: Mapping[str, Any], answer: SheetClip, within_s: float) -> bool:
    label, room = StepLabel(**step["label"]), within_s * answer.clip.fps
    return any(s.label == label and abs(s.start - step["start"]) <= room for s in answer.steps)


def _reviewed(answer: SheetClip, vocab: Vocab) -> Sequence[Step]:
    steps = []
    for step, (start, end) in zip(answer.steps, answer.spans):
        if not step.label.certain:
            # a person may not know either: the step stays out of what a reader takes
            steps.append(Step(start, end, step.label.verb, "unknown step", "human", "pending"))
            continue
        steps.append(Step(start, end, step.label.verb, sentence(step.label, vocab), "human",
                          "reviewed"))
    return steps
