"""A person settles the steps a run left open, and looks again at a share of the accepted ones.

`export` writes the clips to look at on the sheet of `sheet.py`: the run's labels, or the
person's own where a clip was reviewed before, with a note on every open step. The person
marks each clip they looked at in `seen`; `apply` takes only those, so an untouched sheet
says nothing. Their steps go to `step_review.json`, which no run touches, and to
`steps.parquet` as `reviewed`. Accepted steps drawn for an audit are named in `audit.json`
beside the sheet, and each becomes one `Audit`: right when the person left its label alone
and its start within `within_s`.
"""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from flywheel.data.ingest.egocentric.episodes import bundle_dir
from flywheel.data.ingest.egocentric.files import write_text
from flywheel.data.ingest.egocentric.steps.gate import Audit
from flywheel.data.ingest.egocentric.steps.route import (
    STEP_REVIEW,
    STEPS,
    Step,
    read_steps,
    write_steps,
)
from flywheel.data.ingest.egocentric.steps.sheet import (
    Clip,
    SheetClip,
    SheetStep,
    read_sheet,
    seen_clips,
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
    waiting, accepted, filled, notes = set(), [], {}, {}
    open_steps = 0
    for eid, record in sorted(records.items()):
        folder = bundle_dir(work, eid)
        steps, before = read_steps(folder / STEPS), _read_review(folder)
        filled[eid] = _sheet_clip(clips[eid], record if before is None else before)
        why = [", ".join(s["failed"]) for s in record["steps"]] if before is None \
            else ["not certain"] * len(steps)
        notes[eid] = [f"open: {w}" if s.route == "pending" else "" for s, w in zip(steps, why)]
        pending = sum(s.route == "pending" for s in steps)
        open_steps += pending
        if pending:
            waiting.add(eid)
        accepted += [(eid, s.frame_start) for s in steps if s.route == "auto"]
    count = min(len(accepted), max(1, round(share * len(accepted)))) if accepted else 0
    drawn = sorted(random.Random(seed).sample(accepted, count))
    chosen = sorted(waiting | {eid for eid, _ in drawn})
    write_sheet(out / SHEET, [filled[e] for e in chosen], vocab, blank_steps, notes)
    reviews = {e: _read_review(bundle_dir(work, e)) for e in chosen}
    write_text(out / AUDIT, json.dumps({
        "export": uuid.uuid4().hex, "drawn": [list(d) for d in drawn],
        "records": {e: _sha(records[e]) for e in chosen},
        "reviews": {e: r and r["export"] for e, r in reviews.items()}}, indent=2) + "\n")
    return Exported(len(chosen), open_steps, len(drawn))


def apply(work: Path, records: Mapping[str, Mapping[str, Any]], folder: Path, vocab: Vocab,
          within_s: float) -> list[Audit]:
    """Write the clips marked `seen` back; returns their audits, for the caller to append.
    The same sheet may be applied again after a correction."""
    given, seen = read_sheet(folder / SHEET, vocab), seen_clips(folder / SHEET)
    answers = {eid: a for eid, a in given.items() if eid in seen}
    if not answers:
        raise ValueError(f"{folder / SHEET}: no clip is marked in the column `seen`")
    about = json.loads((folder / AUDIT).read_text())
    for eid in sorted(answers):
        if eid not in about["records"]:
            raise ValueError(f"{eid} was not exported to this sheet")
        if eid not in records or _sha(records[eid]) != about["records"][eid]:
            raise ValueError(f"{eid} was run again since the export; export it again")
        now = _read_review(bundle_dir(work, eid))
        if now is not None and now["export"] not in (about["export"], about["reviews"][eid]):
            raise ValueError(f"{eid} was settled on another sheet since this export")
    audits = []
    for eid, start in about["drawn"]:
        if eid in answers:
            step = next(s for s in records[eid]["steps"] if s["start"] == start)
            audits.append(Audit(records[eid]["task"], records[eid]["fingerprint"], eid, start,
                                _left_alone(step, answers[eid], within_s)))
    settled = {eid: _reviewed(a, vocab) for eid, a in answers.items()}
    for eid, steps in settled.items():
        kept = {"export": about["export"], "release": answers[eid].release, "steps": [
            {"start": s.start, "label": asdict(s.label)} for s in answers[eid].steps]}
        write_text(bundle_dir(work, eid) / STEP_REVIEW, json.dumps(kept, indent=2) + "\n")
        write_steps(bundle_dir(work, eid) / STEPS, steps, answers[eid].clip.fps)
    return audits


def _read_review(folder: Path) -> dict[str, Any] | None:
    path = folder / STEP_REVIEW
    if not path.is_file():
        return None
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return found


def _sha(record: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def _sheet_clip(clip: Clip, kept: Mapping[str, Any]) -> SheetClip:
    """Of a run's record or of a person's review."""
    return SheetClip(clip, tuple(SheetStep(s["start"], StepLabel(**s["label"]))
                                 for s in kept["steps"]), kept.get("release"))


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
