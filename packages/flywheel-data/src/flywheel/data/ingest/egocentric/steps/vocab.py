"""`configs/data/label-vocab.yaml`: the closed vocabulary and the sentence built from a label.

A label is five words out of fixed lists, so each of them can be scored. `other`, `unclear`
and `not_visible` are answers a model or a person may give; none of them may be accepted
without a person (`StepLabel.certain`).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from typing import Any

import yaml
from flywheel.data.api import ConfigError
from flywheel.data.ingest.egocentric.config import _keys, _mapping

DEFAULT = Path("configs/data/label-vocab.yaml")
OTHER, UNCLEAR, NOT_VISIBLE, NOT_APPLICABLE = "other", "unclear", "not_visible", "not_applicable"
HANDS = ("left", "right", "both")
OPEN_ANSWERS = (OTHER, UNCLEAR, NOT_VISIBLE)


@dataclass(frozen=True)
class StepLabel:
    verb: str
    object: str
    hand: str
    source: str = NOT_APPLICABLE
    target: str = NOT_APPLICABLE

    @property
    def certain(self) -> bool:
        return not any(value in OPEN_ANSWERS for value in astuple(self))


FIELDS = tuple(f.name for f in fields(StepLabel))


@dataclass(frozen=True)
class Verb:
    definition: str
    phrase: str
    source_word: str | None
    target_word: str | None


@dataclass(frozen=True)
class TaskVocab:
    name: str
    verbs: tuple[str, ...]
    objects: tuple[str, ...]
    places: dict[str, str]  # each with how to tell it
    sequence: tuple[StepLabel, ...] | None  # the steps, when they always come in one order


@dataclass(frozen=True)
class Vocab:
    version: str
    sha256: str
    verbs: dict[str, Verb]
    distractors: tuple[str, ...]
    tasks: dict[str, TaskVocab]

    @property
    def fixed_order(self) -> set[str]:
        """The tasks whose steps always come in one order."""
        return {name for name, task in self.tasks.items() if task.sequence}

    def problems(self, label: StepLabel, task: str, objects: Iterable[str] = ()) -> list[str]:
        """What is wrong with a label of this task; `objects` are the episode's own."""
        entry = self.tasks[task]
        known = {
            "verb": (*entry.verbs, OTHER),
            "object": (*entry.objects, *objects, OTHER),
            "hand": (*HANDS, UNCLEAR),
        }
        found = [f"{name} {getattr(label, name)!r} is not one of {', '.join(words)}"
                 for name, words in known.items() if getattr(label, name) not in words]
        verb = self.verbs.get(label.verb)
        if verb is None:
            return found
        for name, word in (("source", verb.source_word), ("target", verb.target_word)):
            value = getattr(label, name)
            allowed = (*entry.places, NOT_VISIBLE) if word and entry.places \
                else (NOT_APPLICABLE,)
            if value not in allowed:
                found.append(f"{name} {value!r} is not one of {', '.join(allowed)}"
                             f" for the verb {label.verb!r}")
        return found


def sentence(label: StepLabel, vocab: Vocab) -> str:
    """One imperative sentence; the same label always gives the same one."""
    if label.verb not in vocab.verbs:
        raise ValueError(f"no sentence for the verb {label.verb!r}")
    verb = vocab.verbs[label.verb]
    words = [verb.phrase.format(object=label.object)]
    for word, place in ((verb.source_word, label.source), (verb.target_word, label.target)):
        if word and place not in (NOT_APPLICABLE, NOT_VISIBLE):
            words.append(f"{word} {place}")
    if label.hand == "both":
        words.append("with both hands")
    elif label.hand in HANDS:
        words.append(f"with the {label.hand} hand")
    text = " ".join(words)
    return text[:1].upper() + text[1:] + "."


def load_vocab(path: Path = DEFAULT) -> Vocab:
    raw = path.read_bytes()
    data = _mapping(yaml.safe_load(raw), str(path))
    _keys(data, ("version", "verbs", "distractors", "tasks"), str(path))
    verbs = {}
    for name, value in _mapping(data["verbs"], "verbs").items():
        entry = _mapping(value, f"verbs.{name}")
        _keys(entry, ("definition", "phrase", "source_word", "target_word"), f"verbs.{name}")
        if "{object}" not in str(entry["phrase"]):
            raise ConfigError(f"verbs.{name}.phrase has no {{object}}")
        verbs[name] = Verb(**entry)
    tasks = {name: _task(name, value, verbs)
             for name, value in _mapping(data["tasks"], "tasks").items()}
    vocab = Vocab(str(data["version"]), hashlib.sha256(raw).hexdigest(), verbs,
                  tuple(data["distractors"]), tasks)
    for task in tasks.values():
        for label in task.sequence or ():
            if found := vocab.problems(label, task.name):
                raise ConfigError(f"tasks.{task.name}.sequence: {'; '.join(found)}")
    return vocab


def _task(name: str, value: Any, verbs: dict[str, Verb]) -> TaskVocab:
    entry = _mapping(value, f"tasks.{name}")
    _keys(entry, ("verbs", "objects", "places", "sequence"), f"tasks.{name}")
    if unknown := [v for v in entry["verbs"] if v not in verbs]:
        raise ConfigError(f"tasks.{name}.verbs: {unknown} not in verbs")
    sequence = None
    if entry["sequence"] is not None:
        for i, step in enumerate(entry["sequence"]):
            _keys(_mapping(step, f"tasks.{name}.sequence"), FIELDS, f"tasks.{name}.sequence[{i}]")
        sequence = tuple(StepLabel(**step) for step in entry["sequence"])
    return TaskVocab(name, tuple(entry["verbs"]), tuple(entry["objects"]),
                     dict(_mapping(entry["places"], f"tasks.{name}.places")), sequence)
