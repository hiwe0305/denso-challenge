"""DA-59 task 1.2: the sheet two people fill, how it is read, and how far they agree."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import pytest
from flywheel.data.ingest.egocentric.steps.agree import compare, kappa
from flywheel.data.ingest.egocentric.steps.sheet import (
    COLUMNS,
    Clip,
    SheetClip,
    SheetStep,
    choose,
    read_sheet,
    write_sheet,
)
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel, load_vocab

VOCAB = load_vocab(Path(__file__).parents[5] / "configs/data/label-vocab.yaml")
REACH, CARRY, PLACE = VOCAB.tasks["two_table"].sequence or ()
CLIP = Clip("ep_a", "two_table", 90, 30.0, ("tray",))


def filled(starts: tuple[int, ...] = (0, 12, 70), eid: str = "ep_a") -> SheetClip:
    steps = tuple(SheetStep(s, label) for s, label in zip(starts, (REACH, CARRY, PLACE)))
    return SheetClip(replace(CLIP, episode_id=eid), steps, 85)


def test_a_blank_sheet_suggests_nothing(tmp_path: Path) -> None:
    path = tmp_path / "sheet.csv"
    write_sheet(path, [CLIP], VOCAB, blank_steps=8)
    rows = list(csv.DictReader(path.open()))
    assert len(rows) == 3 and tuple(rows[0]) == COLUMNS
    answers = ("start_frame", "verb", "object", "hand", "source", "target", "release_frame")
    assert all(row[name] == "" for row in rows for name in answers)
    other = replace(CLIP, task="basic_fold", objects=("tshirt",))
    write_sheet(path, [other], VOCAB, blank_steps=8)
    assert len(list(csv.DictReader(path.open()))) == 8


def test_a_filled_sheet_reads_back(tmp_path: Path) -> None:
    path = tmp_path / "sheet.csv"
    write_sheet(path, [filled()], VOCAB, blank_steps=8)
    clips = read_sheet(path, VOCAB)
    assert clips == {"ep_a": filled()}
    assert clips["ep_a"].spans == [(0, 12), (12, 70), (70, 90)]


@pytest.mark.parametrize(("row", "column", "value", "message"), [
    (0, "start_frame", "3", "first step starts at frame 0"),
    (2, "start_frame", "5", "row 4.*after the step before"),
    (2, "start_frame", "90", "row 4.*outside"),
    (1, "start_frame", "twelve", "row 3.*start_frame"),
    (1, "verb", "cary", "row 3.*verb 'cary'"),
    (1, "hand", "", "row 3.*hand"),
])
def test_a_mistake_is_named_with_its_row(
    tmp_path: Path, row: int, column: str, value: str, message: str,
) -> None:
    path = tmp_path / "sheet.csv"
    write_sheet(path, [filled()], VOCAB, blank_steps=8)
    rows = list(csv.DictReader(path.open()))
    rows[row][column] = value
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match=message):
        read_sheet(path, VOCAB)


def test_an_unfilled_clip_is_refused_but_spare_rows_are_not(tmp_path: Path) -> None:
    path = tmp_path / "sheet.csv"
    write_sheet(path, [CLIP], VOCAB, blank_steps=8)
    with pytest.raises(ValueError, match="ep_a.*no step"):
        read_sheet(path, VOCAB)
    fold = SheetClip(replace(CLIP, task="basic_fold", objects=("tshirt",)),
                     (SheetStep(0, StepLabel("fold", "tshirt", "both")),), None)
    write_sheet(path, [fold], VOCAB, blank_steps=8)
    assert read_sheet(path, VOCAB) == {"ep_a": fold}


def test_the_split_is_fixed_by_the_seed_and_disjoint() -> None:
    ids = [f"ep_{i}" for i in range(153)]
    split = choose(ids, tune=10, score=50, seed=1)
    assert split == choose(list(reversed(ids)), tune=10, score=50, seed=1)
    assert split != choose(ids, tune=10, score=50, seed=2)
    assert sorted(split.values()).count("tune") == 10 and len(split) == 60
    with pytest.raises(ValueError, match="61 clips"):
        choose(ids[:60], tune=11, score=50, seed=1)


def test_kappa() -> None:
    assert kappa([("a", "a"), ("b", "b")]) == 1.0
    assert kappa([("a", "a"), ("a", "b"), ("b", "a"), ("b", "b")]) == 0.0
    assert kappa([("a", "a"), ("a", "a")]) is None  # one word only: nothing to agree on


def test_two_people_are_compared_in_seconds_and_by_field() -> None:
    first = {"ep_a": filled(), "ep_b": filled(eid="ep_b")}
    other = replace(filled((0, 15, 70), "ep_b"), steps=(
        SheetStep(0, REACH), SheetStep(15, replace(CARRY, hand="left")), SheetStep(70, PLACE)))
    result = compare(first, {"ep_a": filled(), "ep_b": other})
    assert result.boundary_s == pytest.approx([0, 0, 0.1, 0])
    assert result.kappa["verb"] == 1.0 and result.agreed["hand"] == pytest.approx(5 / 6)
    assert [(d.episode_id, d.step, d.field) for d in result.differences] == [
        ("ep_b", 1, "start_frame"), ("ep_b", 1, "hand")]
    with pytest.raises(ValueError, match="ep_b"):
        compare(first, {"ep_a": filled()})


def test_a_different_number_of_steps_is_reported_not_dropped() -> None:
    short = SheetClip(CLIP, (SheetStep(0, REACH), SheetStep(12, CARRY)), None)
    result = compare({"ep_a": filled()}, {"ep_a": short})
    assert result.unmatched == 1
    assert ("ep_a", "steps") in {(d.episode_id, d.field) for d in result.differences}
