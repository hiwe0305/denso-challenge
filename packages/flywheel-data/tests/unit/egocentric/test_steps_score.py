"""DA-59 task 6: the metrics on clips whose answer is known, wrong labels, and the gate."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from flywheel.data.api import ConfigError
from flywheel.data.ingest.egocentric.config import load_config
from flywheel.data.ingest.egocentric.steps.config import load_steps_config
from flywheel.data.ingest.egocentric.steps.gate import (
    Audit,
    GateReport,
    allowed_mode,
    append_audits,
    fallen_back,
    fingerprint,
    next_attempt,
    read_audits,
    read_reports,
    report_for,
    wilson_low,
)
from flywheel.data.ingest.egocentric.steps.score import (
    KINDS,
    gate_report,
    score_checker,
    score_labels,
    wrong_labels,
)
from flywheel.data.ingest.egocentric.steps.sheet import Clip, SheetClip, SheetStep
from flywheel.data.ingest.egocentric.steps.vocab import StepLabel, load_vocab

ROOT = Path(__file__).parents[5]
VOCAB = load_vocab(ROOT / "configs/data/label-vocab.yaml")
CFG = load_steps_config(ROOT / "configs/data/egocentric-steps.yaml")
SEQUENCE = VOCAB.tasks["two_table"].sequence or ()
FRACTIONS = (0.2, 0.8)
EGO = load_config(ROOT / "configs/data/egocentric.yaml")


def answer(eid: str, starts: Sequence[int] = (0, 20, 80)) -> SheetClip:
    return SheetClip(Clip(eid, "two_table", 100, 30.0, ("tray",)),
                     tuple(SheetStep(s, label) for s, label in zip(starts, SEQUENCE)))


def record(eid: str, starts: Sequence[int] = (0, 20, 80), labels: Sequence[StepLabel] = SEQUENCE,
           failed: Sequence[Sequence[str]] = ((), (), ()), verdict: str = "correct",
           ) -> dict[str, Any]:
    ends = [*starts[1:], 100]
    return {"episode_id": eid, "second_starts": [22, 95], "seconds": 6.0, "steps": [
        {"start": a, "end": b, "label": asdict(label), "failed": ["mode", *f], "verdict": verdict}
        for a, b, label, f in zip(starts, ends, labels, failed)]}


def test_wilson_needs_73_right_ones_in_a_row_for_95_percent() -> None:
    assert wilson_low(73, 73) >= 0.95 > wilson_low(72, 72)
    assert wilson_low(108, 109) < 0.95 <= wilson_low(140, 142)
    assert wilson_low(0, 0) == 0.0


def test_a_perfect_run_scores_perfectly() -> None:
    ids = [f"ep_{i}" for i in range(4)]
    out = score_labels({e: answer(e) for e in ids}, {e: record(e) for e in ids}, FRACTIONS,
                       VOCAB, CFG)
    assert out["tiou"] == out["tiou_fixed"] == out["within_share"] == out["coverage"] == 1.0
    assert (out["accepted"], out["accepted_right"], out["order_right"]) == (12, 12, 1.0)
    assert out["correct_low_by_clip"] == 1.0 and out["wrong"] == 0
    assert out["seconds_per_step"] == 2.0
    # the second source: 2 frames off, then 15 frames, 0.5 s
    assert out["second_within_share"] == 0.5 and out["second_found"] == 1.0
    assert out["second_tiou"] == pytest.approx((20 / 22 + 58 / 75 + 5 / 20) / 3)


def test_each_metric_counts_what_it_says() -> None:
    wrong = (SEQUENCE[0], replace(SEQUENCE[1], hand="left"),
             replace(SEQUENCE[2], object="banana"))
    out = score_labels(
        {"a": answer("a"), "b": answer("b")},
        {"a": record("a", starts=(0, 30, 80), labels=wrong, failed=((), (), ("sure",))),
         "b": record("b", failed=(("boundary",), (), ()))}, FRACTIONS, VOCAB, CFG)
    assert out["tiou"] == pytest.approx(((2 / 3 + 5 / 6 + 1) / 3 + 1) / 2)
    assert out["within_share"] == 0.75  # one start of four is 10 frames, 0.33 s, away
    assert (out["accepted"], out["accepted_right"]) == (4, 3)
    assert out["coverage"] == pytest.approx(4 / 6)
    assert out["field_right"]["hand"] == pytest.approx(5 / 6)
    assert out["invented_objects"] == 1
    assert (out["wrong"], out["wrong_and_checked_correct"]) == (2, 2)
    assert out["correct_low_by_clip"] == 0.5


def test_a_clip_that_was_not_run_is_refused() -> None:
    with pytest.raises(ValueError, match="b"):
        score_labels({"a": answer("a"), "b": answer("b")}, {"a": record("a")}, FRACTIONS,
                     VOCAB, CFG)


def test_wrong_labels_are_wrong_fixed_by_the_seed_and_still_read_as_sentences() -> None:
    answers = {f"ep_{i}": answer(f"ep_{i}") for i in range(40)}
    made = wrong_labels(answers, VOCAB, 30, seed=5)
    assert made == wrong_labels(answers, VOCAB, 30, seed=5)
    assert Counter(w.kind for w in made) == dict.fromkeys(KINDS, 30)
    for w in made:
        truth = answers[w.episode_id]
        same = (w.label, w.span) == (truth.steps[w.index].label, truth.spans[w.index])
        assert not same and w.label.verb in VOCAB.verbs
        if w.kind == "shift":
            assert 0.5 <= abs(w.span[0] - truth.spans[w.index][0]) / 30.0 <= 1.0


@dataclass
class Says:
    word: str
    name: str = "says"

    def complete(self, prompt: str, images: Sequence[bytes]) -> str:
        return next(line[0] for line in prompt.splitlines()
                    if line[1:3] == ". " and self.word in line)


def checked(word: str, clips: int = 40) -> dict[str, Any]:
    answers = {f"ep_{i}": answer(f"ep_{i}") for i in range(clips)}
    return score_checker(
        wrong_labels(answers, VOCAB, 30, seed=5), answers, {e: [20, 80] for e in answers},
        {e: lambda frames: [b"x"] * len(frames) for e in answers}, Says(word), VOCAB, CFG)


def test_a_checker_that_nods_catches_nothing_even_where_the_order_would() -> None:
    out = checked("every part")
    assert out["caught_by_checker"] == dict.fromkeys(KINDS, 0)
    assert out["caught_with_rules"]["verb"] == out["caught_with_rules"]["swap"] == 1.0
    assert out["caught_with_rules"]["hand"] == 0.0


def perfect(clips: int = 40) -> dict[str, Any]:
    ids = [f"ep_{i}" for i in range(clips)]
    return score_labels({e: answer(e) for e in ids}, {e: record(e) for e in ids}, FRACTIONS,
                        VOCAB, CFG)


def test_the_gate_opens_on_good_numbers_and_only_on_them() -> None:
    good, strict = perfect(), checked("a part of")
    report = gate_report("two_table", "f", 1, good, strict, CFG)
    assert report.assisted and report.auto
    nodding = gate_report("two_table", "f", 1, good, checked("every part"), CFG)
    assert not nodding.assisted and not nodding.auto
    for change in ({"coverage": 0.59}, {"within_share": 0.89}, {"correct_low": 0.94}):
        lower = gate_report("two_table", "f", 1, {**good, **change}, strict, CFG)
        assert lower.assisted and not lower.auto
    for change in ({"correct_low": 0.89}, {"tiou": 0.98}, {"tiou_fixed": None}):
        assert not gate_report("two_table", "f", 1, {**good, **change}, strict, CFG).assisted
    few = checked("a part of", clips=5)
    assert not gate_report("two_table", "f", 1, good, few, CFG).assisted  # under 30 of a kind


def report(auto: bool = True, mark: str = "f") -> GateReport:
    return GateReport("two_table", mark, 1, True, auto, {})


def test_a_mode_must_be_earned() -> None:
    assert allowed_mode("two_table", "shadow", None, "f", [], CFG.audit) == "shadow"
    assert allowed_mode("two_table", "auto", report(), "f", [], CFG.audit) == "auto"
    assert allowed_mode("two_table", "assisted", report(auto=False), "f", [],
                        CFG.audit) == "assisted"
    for given, message in ((None, "no gate report"), (report(mark="old"), "changed since"),
                           (report(auto=False), "did not pass")):
        with pytest.raises(ConfigError, match=message):
            allowed_mode("two_table", "auto", given, "f", [], CFG.audit)


def test_every_setting_that_changes_an_answer_changes_the_fingerprint(tmp_path: Path) -> None:
    now = fingerprint(VOCAB, CFG, EGO, "answers")
    changed = [
        fingerprint(replace(VOCAB, sha256="x"), CFG, EGO, "answers"),
        fingerprint(VOCAB, CFG, EGO, "other answers"),
        fingerprint(VOCAB, replace(CFG, checker=replace(CFG.checker, revision="x")), EGO,
                    "answers"),
        fingerprint(VOCAB, replace(CFG, cut=replace(CFG.cut, max_gap_s=9)), EGO, "answers"),
        fingerprint(VOCAB, replace(CFG, ask=replace(CFG.ask, passes=1)), EGO, "answers"),
        fingerprint(VOCAB, replace(CFG, gate=replace(CFG.gate, within_s=9)), EGO, "answers"),
        fingerprint(VOCAB, CFG, replace(EGO, qa={**EGO.qa, "hand_pose_nan": replace(
            EGO.qa["hand_pose_nan"], threshold=0.9)}), "answers"),
        fingerprint(VOCAB, replace(CFG, audit=replace(CFG.audit, early_errors=9)), EGO, "answers"),
        fingerprint(VOCAB, CFG, replace(EGO, segment=replace(EGO.segment, steps={})), "answers"),
    ]
    assert len({now, *changed}) == 10
    assert fingerprint(VOCAB, replace(CFG, modes={"two_table": "auto"}), EGO, "answers") == now


def looks(right: int, wrong: int, mark: str = "f", eid: str = "ep") -> list[Audit]:
    return [Audit("two_table", mark, eid, i, i >= wrong) for i in range(right + wrong)]


def test_audits_send_a_task_back(tmp_path: Path) -> None:
    assert not fallen_back(looks(10, 1), CFG.audit)
    assert fallen_back(looks(10, 2), CFG.audit)  # two wrong before 35 looks
    assert not fallen_back(looks(35, 0), CFG.audit)
    assert fallen_back(looks(34, 1), CFG.audit) and not fallen_back(looks(67, 2), CFG.audit)
    path = tmp_path / "audits.jsonl"
    append_audits(path, looks(10, 1))
    append_audits(path, looks(0, 1, eid="ep_2"))
    assert len(read_audits(path)) == 12
    assert allowed_mode("two_table", "auto", report(), "f", read_audits(path),
                        CFG.audit) == "assisted"
    assert allowed_mode("two_table", "auto", report(), "f", looks(0, 9, mark="old"),
                        CFG.audit) == "auto"


def test_a_step_looked_at_twice_counts_once_and_the_last_look_counts(tmp_path: Path) -> None:
    path = tmp_path / "audits.jsonl"
    append_audits(path, looks(39, 1))
    append_audits(path, looks(39, 1))
    assert len(read_audits(path)) == 40
    assert fallen_back(looks(39, 1) * 2, CFG.audit) == fallen_back(looks(39, 1), CFG.audit)
    assert not fallen_back(looks(17, 1) * 2, CFG.audit)
    append_audits(path, [replace(looks(39, 1)[0], correct=True)])
    assert len(read_audits(path)) == 41 and not fallen_back(read_audits(path), CFG.audit)


def test_every_score_is_kept_and_the_third_needs_new_clips(tmp_path: Path) -> None:
    assert read_reports(tmp_path, "two_table") == []
    first = gate_report("two_table", "f", 1, perfect(), checked("a part of"), CFG)
    first.write(tmp_path)
    with pytest.raises(ValueError, match="written once"):
        first.write(tmp_path)
    used = [f"ep_{i}" for i in range(40)]
    with pytest.raises(ValueError, match="same settings"):
        next_attempt([first], used, "f")
    replace(first, attempt=2, fingerprint="g").write(tmp_path)
    earlier = read_reports(tmp_path, "two_table")
    assert [r.attempt for r in earlier] == [1, 2] and earlier[0] == first
    assert report_for(earlier, "f") == first  # going back to settings that were scored
    assert report_for(earlier, "h") == earlier[1] and report_for([], "f") is None
    assert next_attempt(earlier[:1], used, "g") == 2
    with pytest.raises(ValueError, match="number 3"):
        next_attempt(earlier, used[:20], "h")
    assert next_attempt(earlier, [*used, "ep_new"], "h") == 3
