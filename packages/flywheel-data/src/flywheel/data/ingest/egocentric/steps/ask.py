"""Closed questions about one step to the labelling model, and the second model's check.

Models lean to a position in the list: RoboBrain gave the first image in 6 of 13 answers
(6/11/2026) and a 3B model one letter in 16 of 36 (31/12/2026). So every field is asked
`passes` times with the options moved on by one place each time. A model that repeats a
letter then contradicts itself, and only a field with the same answer in every pass is
agreed. The checker gets the images and the sentence, never the step's name or place in the
order, so that it cannot answer from the order (design 5.3).
"""

from __future__ import annotations

import hashlib
import random
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np
from flywheel.data.ingest.egocentric.steps.vocab import (
    FIELDS,
    HANDS,
    NOT_APPLICABLE,
    NOT_VISIBLE,
    OTHER,
    UNCLEAR,
    StepLabel,
    TaskVocab,
    Vocab,
)
from flywheel.data.ingest.egocentric.vlm import VisionModel

Verdict = Literal["correct", "wrong", "cannot_tell"]
AROUND_GAP_S = 0.2  # between the frames shown before and after the step
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

INTRO = ("The {n} images are frames of a first-person video, in time order, taken at {times}"
         " seconds. Images {first} to {last} show one step; any image before or after them is"
         " there for context.")
QUESTIONS = {
    "verb": "Which step do images {first} to {last} show?",
    "object": "Which object do the hands act on in images {first} to {last}?",
    "hand": "Whose hand does it, seen by the person wearing the camera?",
    "source": "Where is the object, or where does it come from, when the step begins?",
    "target": "Where is the object carried to, or where it ends up, in this step?",
}
WORDS = {OTHER: "something else, not in this list", UNCLEAR: "it cannot be told",
         NOT_VISIBLE: "it cannot be seen", "left": "the left hand", "right": "the right hand",
         "both": "both hands together"}
CLOSE = "Answer with one letter only."
CHECK = ("The images are frames of a first-person video, in time order. Someone wrote this"
         " sentence about what the hands do in them:\n\"{sentence}\"\nLook at the action, the"
         " object, the hand and the places. Is every part of the sentence right?")
BEGINS = ("The {n} images are frames of a first-person video, in time order, numbered 1 to {n}."
          " In which image does this step begin: \"{sentence}\" Answer with only the image"
          " number.")
PLACES = "Places the sentence may name:"
CHECK_OPTIONS: dict[Verdict, str] = {
    "correct": "every part of the sentence is right",
    "wrong": "a part of the sentence is wrong",
    "cannot_tell": "the images do not show enough to tell",
}
PROMPTS_SHA = hashlib.sha256(
    repr((INTRO, QUESTIONS, WORDS, CLOSE, CHECK, PLACES, CHECK_OPTIONS, BEGINS,
          AROUND_GAP_S)).encode()
).hexdigest()


@dataclass(frozen=True)
class Asked:
    label: StepLabel  # the most frequent answer of each field
    agreed: dict[str, bool]  # every pass gave the same valid answer
    answers: list[dict[str, Any]]  # field, pass, options in the order shown, raw text

    @property
    def sure(self) -> bool:
        return self.label.certain and all(self.agreed.values())

    def to_json(self) -> dict[str, Any]:
        return {"label": asdict(self.label), "agreed": self.agreed, "answers": self.answers}


def shown_frames(start: int, end: int, frames: int, fps: float, in_step: int,
                 around: int) -> tuple[list[int], tuple[int, int]]:
    """Frames to show for the step [start, end), and which of them lie inside it (half-open)."""
    gap = max(1, round(AROUND_GAP_S * fps))
    before = [f for f in (start - gap * k for k in range(around, 0, -1)) if f >= 0]
    inside = sorted({int(round(x)) for x in np.linspace(start, end - 1, in_step)})
    after = [f for f in (end - 1 + gap * k for k in range(1, around + 1)) if f < frames]
    return [*before, *inside, *after], (len(before), len(before) + len(inside))


def ask_label(model: VisionModel, images: Sequence[bytes], times: Sequence[float],
              inside: tuple[int, int], task: TaskVocab, vocab: Vocab, objects: Sequence[str], *,
              passes: int, seed: str) -> Asked:
    """The label of the step that images[inside[0]:inside[1]] show."""
    span = {"first": inside[0] + 1, "last": inside[1]}
    intro = INTRO.format(n=len(images), times=", ".join(f"{t:.1f}" for t in times), **span)
    answers: list[dict[str, Any]] = []
    agreed: dict[str, bool] = {}

    def settle(name: str, options: dict[str, str], unknown: str) -> str:
        """Ask one field in every pass; `options` maps a word to the text shown for it."""
        base = list(options)
        random.Random(f"{seed}:{name}").shuffle(base)
        given = []
        for i in range(passes):
            order = base[i % len(base):] + base[:i % len(base)]
            lines = "\n".join(f"{LETTERS[k]}. {options[w]}" for k, w in enumerate(order))
            question = QUESTIONS[name].format(**span)
            raw = model.complete(f"{intro}\n{question}\n{lines}\n{CLOSE}", images)
            choice = parse_letter(raw, len(order))
            given.append(None if choice is None else order[choice])
            answers.append({"field": name, "pass": i, "options": order, "raw": raw})
        agreed[name] = given[0] is not None and len(set(given)) == 1
        words = Counter(g for g in given if g is not None)
        return words.most_common(1)[0][0] if words else unknown

    known = list(dict.fromkeys((*task.objects, *objects)))
    spare = [d for d in vocab.distractors if d not in known]
    values = dict.fromkeys(FIELDS, NOT_APPLICABLE)
    values["verb"] = settle(
        "verb", {**{v: vocab.verbs[v].definition for v in task.verbs}, OTHER: WORDS[OTHER]}, OTHER)
    values["object"] = settle(
        "object", {**{o: o for o in (*known, *spare)}, OTHER: WORDS[OTHER]}, OTHER)
    values["hand"] = settle("hand", {h: WORDS[h] for h in (*HANDS, UNCLEAR)}, UNCLEAR)
    verb = vocab.verbs.get(values["verb"])
    if verb is not None and task.places:
        places = {**{p: f"{p}: {how}" for p, how in task.places.items()},
                  NOT_VISIBLE: WORDS[NOT_VISIBLE]}
        for name, word in (("source", verb.source_word), ("target", verb.target_word)):
            if word:
                values[name] = settle(name, places, NOT_VISIBLE)
    return Asked(StepLabel(**values), agreed, answers)


def check_label(model: VisionModel, images: Sequence[bytes], sentence: str,
                places: Mapping[str, str], seed: str) -> Verdict:
    """`places` says how to tell the places the sentence may name (`TaskVocab.places`)."""
    order = list(CHECK_OPTIONS)
    random.Random(f"{seed}:check").shuffle(order)
    lines = "\n".join(f"{LETTERS[k]}. {CHECK_OPTIONS[v]}" for k, v in enumerate(order))
    told = "\n".join([PLACES, *(f"{p}: {how}" for p, how in places.items())]) + "\n" \
        if places else ""
    raw = model.complete(f"{CHECK.format(sentence=sentence)}\n{told}{lines}\n{CLOSE}", images)
    choice = parse_letter(raw, len(order))
    return "cannot_tell" if choice is None else order[choice]


def parse_letter(text: str, options: int) -> int | None:
    """The option an answer names: a letter alone, or one closed by `.`, `)`, `:` or the end.
    "A nice day" names none."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip().strip("*`\"' ")
    match = re.match(r"\(?([A-Z])(?:[.):]|$)", text) or re.search(r"\b([A-Z])[.)*]*$", text)
    if match is None:
        return None
    index = LETTERS.index(match.group(1))
    return index if index < options else None
