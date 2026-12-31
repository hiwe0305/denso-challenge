"""DA-59 task 4: closed questions in shuffled order, and the model that checks a label."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from flywheel.data.ingest.egocentric.steps.ask import (
    ask_label,
    check_label,
    parse_letter,
    shown_frames,
)
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel, load_vocab

VOCAB = load_vocab(Path(__file__).parents[5] / "configs/data/label-vocab.yaml")
TRAY = VOCAB.tasks["two_table"]
SAYS = "Carry the tray."
WANT = ("the object is off its support", "tray", "both", "table A", "table B")


@dataclass
class Reader:
    """Picks the first option that holds one of the wanted texts, as a model that sees would."""

    wanted: Sequence[str] = WANT
    name: str = "reader"
    prompts: list[str] = field(default_factory=list)

    def complete(self, prompt: str, images: Sequence[bytes]) -> str:
        self.prompts.append(prompt)
        options = re.findall(r"^([A-Z])\. (.+)$", prompt, flags=re.M)
        places = [w for w in self.wanted if w.startswith("table")]
        if "carried to" in prompt or "ends up" in prompt:
            places.reverse()
        order = [w for w in self.wanted if not w.startswith("table")] + places
        return next((letter for want in order for letter, text in options
                     if want in text.split(": ")[0]), "?")


@dataclass
class Constant:
    answer: str
    name: str = "constant"

    def complete(self, prompt: str, images: Sequence[bytes]) -> str:
        return self.answer


def ask(model: Reader | Constant, passes: int = 3):  # type: ignore[no-untyped-def]
    return ask_label(model, [b"x"] * 6, [0.0, 0.1, 0.2, 0.3, 0.4, 0.5], (1, 5), TRAY, VOCAB,
                     ("tray",), passes=passes, seed="s")


def test_a_model_that_reads_the_options_gives_the_label() -> None:
    model = Reader()
    asked = ask(model)
    assert asked.label == StepLabel("carry", "tray", "both", "table A", "table B")
    assert asked.sure and len(asked.answers) == 15
    first, second = [p for p in model.prompts if "Which step" in p][:2]
    assert first != second  # another order of the same options


@pytest.mark.parametrize("letter", ["A", "B", "C"])
def test_a_model_that_always_gives_one_letter_is_never_sure(letter: str) -> None:
    asked = ask(Constant(letter))
    assert not asked.sure and not any(asked.agreed.values())


def test_an_answer_that_is_no_letter_is_unsure() -> None:
    asked = ask(Constant("I cannot help with that."))
    assert not asked.sure and not asked.label.certain
    assert [parse_letter(t, 4) for t in ("B", "B.", "Answer: C", "<think>A</think>\nD", "Z",
                                         "A nice day", "")] == [1, 1, 2, 3, None, None, None]


def test_places_are_asked_only_when_the_verb_takes_them() -> None:
    reach = Reader(("the hand moves to the object", "tray", "both", "table A"))
    asked = ask(reach)
    assert asked.label == StepLabel("reach", "tray", "both", "table A")
    assert not any("ends up" in p for p in reach.prompts)


def test_the_checker_sees_the_sentence_and_nothing_else() -> None:
    model = Reader(("is right",))
    assert check_label(model, [b"x"], SAYS, TRAY.places, "s") == "correct"
    assert check_label(Reader(("is wrong",)), [b"x"], SAYS, TRAY.places, "s") == "wrong"
    assert check_label(Constant("no idea"), [b"x"], SAYS, TRAY.places, "s") == "cannot_tell"
    assert "Carry the tray." in model.prompts[0]
    assert not re.search(r"verb|sequence|step \d", model.prompts[0])


@pytest.mark.parametrize(("start", "end", "frames"), [
    (0, 1, 1), (0, 3, 3), (4, 5, 6), (30, 60, 90)])
def test_frames_shown_exist_in_a_clip_of_any_length(start: int, end: int, frames: int) -> None:
    shown, inside = shown_frames(start, end, frames, 30.0, in_step=8, around=2)
    assert shown == sorted(set(shown)) and 0 <= shown[0] and shown[-1] < frames
    assert [start <= f < end for f in shown] == [inside[0] <= i < inside[1]
                                                 for i in range(len(shown))]
    if frames == 90:
        assert shown[:2] == [18, 24] and shown[-2:] == [65, 71] and len(shown) == 12


def test_both_models_are_told_which_table_is_which() -> None:
    """The two tables look alike; a bare "table A" could only be guessed."""
    model = Reader()
    ask(model)
    source = next(p for p in model.prompts if "come from" in p)
    assert "table A: the table the tray rests on when the clip starts" in source
    checker = Reader(("every part of the sentence is right",))
    check_label(checker, [b"x"], "Carry the tray from table A to table B.", TRAY.places, "s")
    assert "table B: the other table" in checker.prompts[0]
    check_label(checker, [b"x"], "Pour the milk.", {}, "s")
    assert "Places" not in checker.prompts[1]
