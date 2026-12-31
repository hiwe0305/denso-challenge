"""DA-59 task 1: labels from a closed vocabulary, and the sentence built from one."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from flywheel.data.api import ConfigError
from flywheel.data.ingest.egocentric.steps.config import load_steps_config
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel, load_vocab, sentence

ROOT = Path(__file__).parents[5]
VOCAB = ROOT / "configs/data/label-vocab.yaml"
STEPS = ROOT / "configs/data/egocentric-steps.yaml"


def edited(tmp_path: Path, source: Path, change: Any) -> Path:
    data = yaml.safe_load(source.read_text())
    change(data)
    path = tmp_path / source.name
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def test_the_tray_steps_read_as_three_sentences() -> None:
    vocab = load_vocab(VOCAB)
    sequence = vocab.tasks["two_table"].sequence
    assert sequence is not None
    assert [sentence(label, vocab) for label in sequence] == [
        "Reach for and grasp the tray on table A with both hands.",
        "Carry the tray from table A to table B with both hands.",
        "Place the tray on table B with both hands.",
    ]


def test_a_place_nobody_saw_is_left_out_and_makes_the_label_uncertain() -> None:
    vocab = load_vocab(VOCAB)
    label = StepLabel("carry", "tray", "left", "not_visible", "table B")
    assert sentence(label, vocab) == "Carry the tray to table B with the left hand."
    assert not label.certain
    assert StepLabel("carry", "tray", "left", "table A", "table B").certain


@pytest.mark.parametrize(("label", "word"), [
    (StepLabel("fly", "tray", "both"), "verb"),
    (StepLabel("reach", "banana", "both", "table A"), "object"),
    (StepLabel("reach", "tray", "third", "table A"), "hand"),
    (StepLabel("reach", "tray", "both", "the moon"), "source"),
    (StepLabel("reach", "tray", "both", "table A", "table B"), "target"),
])
def test_a_word_outside_the_lists_is_named(label: StepLabel, word: str) -> None:
    problems = load_vocab(VOCAB).problems(label, "two_table")
    assert len(problems) == 1 and problems[0].startswith(word)


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d.pop("distractors"), "missing"),
    (lambda d: d["tasks"]["two_table"].update(colour="red"), "unknown"),
    (lambda d: d["tasks"]["two_table"]["verbs"].append("fly"), "not in verbs"),
    (lambda d: d["tasks"]["two_table"]["sequence"][0].update(object="cup"), "object 'cup'"),
    (lambda d: d["verbs"]["carry"].update(phrase="carry it"), "object"),
])
def test_a_broken_vocabulary_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_vocab(edited(tmp_path, VOCAB, change))


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d["ask"].pop("seed"), "ask"),
    (lambda d: d["gate"]["auto"].pop("coverage"), "gate.auto"),
    (lambda d: d["modes"].update(two_table="on"), "modes.two_table"),
    (lambda d: d["cut"].update(evidence="guess"), "cut.evidence"),
])
def test_a_broken_steps_config_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    assert load_steps_config(STEPS).modes == {"two_table": "shadow"}
    with pytest.raises(ConfigError, match=message):
        load_steps_config(edited(tmp_path, STEPS, change))
