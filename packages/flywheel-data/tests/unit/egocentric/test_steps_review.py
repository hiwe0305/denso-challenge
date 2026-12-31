"""DA-59 task 5: a person settles open steps, and audits accepted ones."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from flywheel.data.ingest.egocentric.episodes import bundle_dir
from flywheel.data.ingest.egocentric.steps import review
from flywheel.data.ingest.egocentric.steps.route import STEPS, read_steps, write_steps
from flywheel.data.ingest.egocentric.steps.run import to_steps
from flywheel.data.ingest.egocentric.steps.sheet import COLUMNS, Clip
from flywheel.data.ingest.egocentric.steps.vocab import load_vocab, sentence

VOCAB = load_vocab(Path(__file__).parents[5] / "configs/data/label-vocab.yaml")
SEQUENCE = VOCAB.tasks["two_table"].sequence or ()


def make(work: Path, eid: str, failed: Sequence[Sequence[str]]) -> dict[str, Any]:
    record = {"episode_id": eid, "task": "two_table", "fingerprint": "f", "fps": 30.0, "steps": [
        {"start": a, "end": b, "label": asdict(label), "sentence": sentence(label, VOCAB),
         "failed": list(f)}
        for (a, b), label, f in zip([(0, 20), (20, 80), (80, 100)], SEQUENCE, failed)]}
    write_steps(bundle_dir(work, eid) / STEPS, to_steps(record), 30.0)
    return record


def edit(path: Path, row: int, **change: str) -> None:
    rows = list(csv.DictReader(path.open()))
    rows[row].update(change)
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def exported(tmp_path: Path) -> tuple[Path, dict[str, Any], Path]:
    work, out = tmp_path / "work", tmp_path / "review"
    records = {"ep_a": make(work, "ep_a", ((), ("checker",), ())),
               "ep_b": make(work, "ep_b", ((), (), ()))}
    clips = {e: Clip(e, "two_table", 100, 30.0, ("tray",)) for e in records}
    result = review.export(work, records, clips, VOCAB, 1.0, 1, 8, out)
    assert (result.clips, result.open_steps, result.audited) == (2, 1, 5)
    return work, records, out


def test_a_person_settles_a_step_and_the_audit_sees_what_they_changed(
    exported: tuple[Path, dict[str, Any], Path],
) -> None:
    work, records, out = exported
    edit(out / review.SHEET, 1, hand="left")  # the open step of ep_a: no audit
    edit(out / review.SHEET, 5, start_frame="70")  # an accepted step of ep_b, 0.33 s off
    audits = review.apply(work, records, out, VOCAB, within_s=0.3)
    assert [(a.episode_id, a.frame_start, a.correct) for a in audits] == [
        ("ep_a", 0, True), ("ep_a", 80, True), ("ep_b", 0, True), ("ep_b", 20, True),
        ("ep_b", 80, False)]
    steps = read_steps(bundle_dir(work, "ep_a") / STEPS)
    assert {(s.route, s.label_source) for s in steps} == {("reviewed", "human")}
    assert steps[1].description == "Carry the tray from table A to table B with the left hand."


def test_a_step_the_person_cannot_tell_stays_open(
    exported: tuple[Path, dict[str, Any], Path],
) -> None:
    work, records, out = exported
    edit(out / review.SHEET, 1, hand="unclear")
    review.apply(work, records, out, VOCAB, within_s=0.3)
    assert [s.route for s in read_steps(bundle_dir(work, "ep_a") / STEPS)] == [
        "reviewed", "pending", "reviewed"]


def test_a_broken_sheet_changes_nothing(exported: tuple[Path, dict[str, Any], Path]) -> None:
    work, records, out = exported
    before = (bundle_dir(work, "ep_a") / STEPS).read_bytes()
    edit(out / review.SHEET, 5, hand="third")
    with pytest.raises(ValueError, match="hand 'third'"):
        review.apply(work, records, out, VOCAB, within_s=0.3)
    assert (bundle_dir(work, "ep_a") / STEPS).read_bytes() == before
