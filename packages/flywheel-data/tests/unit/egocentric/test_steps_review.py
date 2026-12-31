"""DA-59 task 5: a person settles open steps, and audits accepted ones."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from flywheel.data.ingest.egocentric.episodes import bundle_dir
from flywheel.data.ingest.egocentric.steps import review
from flywheel.data.ingest.egocentric.steps.route import (
    STEP_REVIEW,
    STEPS,
    read_steps,
    to_steps,
    write_steps,
)
from flywheel.data.ingest.egocentric.steps.sheet import COLUMNS, REVIEW_COLUMNS, Clip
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
        writer = csv.DictWriter(out, [*COLUMNS, *REVIEW_COLUMNS])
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
    for row in range(0, 6, 3):
        edit(out / review.SHEET, row, seen="x")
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


def export_again(work: Path, records: dict[str, Any], out: Path) -> review.Exported:
    clips = {e: Clip(e, "two_table", 100, 30.0, ("tray",)) for e in records}
    return review.export(work, records, clips, VOCAB, 1.0, 1, 8, out)


def test_only_clips_the_person_marked_are_written_back(
    exported: tuple[Path, dict[str, Any], Path],
) -> None:
    work, records, out = exported
    rows = list(csv.DictReader((out / review.SHEET).open()))
    assert [r["note"] for r in rows] == ["", "open: checker", "", "", "", ""]
    edit(out / review.SHEET, 0, seen="")
    audits = review.apply(work, records, out, VOCAB, within_s=0.3)
    assert {a.episode_id for a in audits} == {"ep_b"}
    assert [s.route for s in read_steps(bundle_dir(work, "ep_a") / STEPS)] == [
        "auto", "pending", "auto"]
    edit(out / review.SHEET, 3, seen="")
    with pytest.raises(ValueError, match="no clip is marked"):
        review.apply(work, records, out, VOCAB, within_s=0.3)


def test_a_second_export_carries_the_persons_steps_not_the_models(
    exported: tuple[Path, dict[str, Any], Path], tmp_path: Path,
) -> None:
    work, records, out = exported
    edit(out / review.SHEET, 0, hand="left")
    edit(out / review.SHEET, 1, hand="unclear")
    review.apply(work, records, out, VOCAB, within_s=0.3)
    again = tmp_path / "again"
    result = export_again(work, records, again)
    assert (result.clips, result.open_steps, result.audited) == (1, 1, 0)
    rows = list(csv.DictReader((again / review.SHEET).open()))
    assert [r["hand"] for r in rows] == ["left", "unclear", "both"]


def test_a_sheet_from_before_a_rerun_or_a_later_review_is_refused(
    exported: tuple[Path, dict[str, Any], Path], tmp_path: Path,
) -> None:
    work, records, out = exported
    rerun = {e: {**r, "fingerprint": "g"} for e, r in records.items()}
    with pytest.raises(ValueError, match="run again since the export"):
        review.apply(work, rerun, out, VOCAB, within_s=0.3)
    later = tmp_path / "later"
    export_again(work, records, later)
    edit(later / review.SHEET, 0, seen="x", hand="left")
    review.apply(work, records, later, VOCAB, within_s=0.3)
    with pytest.raises(ValueError, match="another sheet"):
        review.apply(work, records, out, VOCAB, within_s=0.3)
    edit(later / review.SHEET, 0, hand="right")  # the same sheet may be corrected
    review.apply(work, records, later, VOCAB, within_s=0.3)
    kept = json.loads((bundle_dir(work, "ep_a") / STEP_REVIEW).read_text())
    assert kept["steps"][0]["label"]["hand"] == "right"


def test_a_correction_made_after_a_later_export_is_not_undone_by_it(
    exported: tuple[Path, dict[str, Any], Path], tmp_path: Path,
) -> None:
    work, records, out = exported
    edit(out / review.SHEET, 1, hand="unclear")
    review.apply(work, records, out, VOCAB, within_s=0.3)
    later = tmp_path / "later"
    export_again(work, records, later)
    edit(out / review.SHEET, 0, hand="left")
    review.apply(work, records, out, VOCAB, within_s=0.3)
    edit(later / review.SHEET, 1, seen="x", hand="both")
    with pytest.raises(ValueError, match="another sheet"):
        review.apply(work, records, later, VOCAB, within_s=0.3)


def test_steps_lost_in_a_crash_come_back_from_the_review(
    exported: tuple[Path, dict[str, Any], Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    work, records, out = exported
    edit(out / review.SHEET, 1, hand="unclear")
    edit(out / review.SHEET, 2, start_frame="70")
    folder = bundle_dir(work, "ep_a")
    before = (folder / STEPS).read_bytes()

    def broken(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(review, "write_steps", broken)
        with pytest.raises(OSError, match="disk full"):
            review.apply(work, records, out, VOCAB, within_s=0.3)
    assert (folder / STEPS).read_bytes() == before
    export_again(work, records, tmp_path / "again")  # reads the review, not the old table
    rows = list(csv.DictReader((tmp_path / "again" / review.SHEET).open()))
    assert [(r["start_frame"], r["hand"]) for r in rows if r["episode_id"] == "ep_a"] == [
        ("0", "both"), ("20", "unclear"), ("70", "both")]
    assert review.restore(folder, 30.0)
    assert [(s.frame_start, s.route) for s in read_steps(folder / STEPS)] == [
        (0, "reviewed"), (20, "pending"), (70, "reviewed")]


def test_a_sheet_beside_the_audit_list_of_another_export_is_refused(
    exported: tuple[Path, dict[str, Any], Path],
) -> None:
    work, records, out = exported
    first = (out / review.SHEET).read_bytes()
    export_again(work, records, out)
    (out / review.SHEET).write_bytes(first)
    with pytest.raises(ValueError, match="does not belong"):
        review.apply(work, records, out, VOCAB, within_s=0.3)


def test_a_bad_row_of_a_clip_nobody_looked_at_does_not_block_the_sheet(
    exported: tuple[Path, dict[str, Any], Path],
) -> None:
    work, records, out = exported
    edit(out / review.SHEET, 0, seen="", object="banana")
    assert review.apply(work, records, out, VOCAB, within_s=0.3)
    edit(out / review.SHEET, 0, seen="x")
    with pytest.raises(ValueError, match="banana"):
        review.apply(work, records, out, VOCAB, within_s=0.3)
