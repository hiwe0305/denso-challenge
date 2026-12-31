"""A person settles the steps a run left open, and looks again at a share of the accepted ones.

`export` writes the clips to look at on the sheet of `sheet.py`: the run's labels, or the
person's own where a clip was reviewed before, with a note on every open step. The person
marks each clip they looked at in `seen`; `apply` takes only those, so an untouched sheet
says nothing. Their steps go to `step_review.json`, which no run touches, and from there to
`steps.parquet` as `reviewed`. Accepted steps drawn for an audit are named in `audit.json`
beside the sheet, and each becomes one `Audit`: right when the person left its label alone
and its start within `within_s`.
"""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from collections.abc import Mapping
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
    to_steps,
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
        before = _read_review(bundle_dir(work, eid))
        steps = to_steps(record) if before is None else _settled(before)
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
    export_id = uuid.uuid4().hex
    write_sheet(out / SHEET, [filled[e] for e in chosen], vocab, blank_steps, notes, export_id)
    reviews = {e: _read_review(bundle_dir(work, e)) for e in chosen}
    write_text(out / AUDIT, json.dumps({
        "export": export_id, "drawn": [list(d) for d in drawn],
        "records": {e: _sha(records[e]) for e in chosen},
        "reviews": {e: r and _sha(r) for e, r in reviews.items()}}, indent=2) + "\n")
    return Exported(len(chosen), open_steps, len(drawn))


def apply(work: Path, records: Mapping[str, Mapping[str, Any]], folder: Path, vocab: Vocab,
          within_s: float) -> list[Audit]:
    """Write the clips marked `seen` back; returns their audits, for the caller to append.
    The same sheet may be applied again after a correction."""
    seen = seen_clips(folder / SHEET)
    if not seen:
        raise ValueError(f"{folder / SHEET}: no clip is marked in the column `seen`")
    about = json.loads((folder / AUDIT).read_text())
    if set(seen.values()) != {about["export"]}:
        raise ValueError(f"{folder / SHEET} does not belong to the {AUDIT} beside it")
    answers = read_sheet(folder / SHEET, vocab, only=seen)
    for eid in sorted(answers):
        if eid not in about["records"]:
            raise ValueError(f"{eid} was not exported to this sheet")
        if eid not in records or _sha(records[eid]) != about["records"][eid]:
            raise ValueError(f"{eid} was run again since the export; export it again")
        now = _read_review(bundle_dir(work, eid))
        unchanged = (now and _sha(now)) == about["reviews"][eid]
        if not unchanged and (now is None or now["export"] != about["export"]):
            raise ValueError(f"{eid} was settled on another sheet since this export")
    audits = []
    for eid, start in about["drawn"]:
        if eid in answers:
            step = next(s for s in records[eid]["steps"] if s["start"] == start)
            audits.append(Audit(records[eid]["task"], records[eid]["fingerprint"], eid, start,
                                _left_alone(step, answers[eid], within_s)))
    kept = {eid: {"export": about["export"], "release": a.release, "steps": _reviewed(a, vocab)}
            for eid, a in answers.items()}
    for eid, settled in kept.items():
        write_text(bundle_dir(work, eid) / STEP_REVIEW, json.dumps(settled, indent=2) + "\n")
    for eid, answer in answers.items():
        restore(bundle_dir(work, eid), answer.clip.fps)
    return audits


def restore(folder: Path, fps: float) -> bool:
    """Make the clip's `steps.parquet` from its review; False when no person settled it. A run
    calls it too, so a crash between the two files is put right."""
    kept = _read_review(folder)
    if kept is None:
        return False
    write_steps(folder / STEPS, _settled(kept), fps)
    return True


def _settled(kept: Mapping[str, Any]) -> list[Step]:
    return [Step(s["start"], s["end"], s["label"]["verb"], s["sentence"], "human", s["route"])
            for s in kept["steps"]]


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


def _reviewed(answer: SheetClip, vocab: Vocab) -> list[dict[str, Any]]:
    """A person may not know either: such a step stays `pending`, out of what a reader takes."""
    return [{"start": start, "end": end, "label": asdict(step.label),
             "sentence": sentence(step.label, vocab) if step.label.certain else "unknown step",
             "route": "reviewed" if step.label.certain else "pending"}
            for step, (start, end) in zip(answer.steps, answer.spans)]
