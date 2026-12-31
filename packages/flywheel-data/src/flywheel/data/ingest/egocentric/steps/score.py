"""Score a run against the answers people gave (design 6.2).

The two baselines stand beside every number: fixed fractions for where steps begin, and the
fixed order of steps for what they are. On the tray clips the order alone is nearly always
right, so an accuracy without it would say nothing about a model.

Wrong labels are made here from right ones and shown to the checker; they exist only in this
module's memory and in the report's counts. The gate counts a wrong verb, object, hand or
swapped pair as caught only when the CHECKER refuses it: the order rule would refuse many of
them unaided, and a checker that nods at everything would pass (design 6.2).
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import mean
from typing import Any

from flywheel.data.ingest.egocentric.steps import cut
from flywheel.data.ingest.egocentric.steps.agree import iou, pair
from flywheel.data.ingest.egocentric.steps.ask import check_label, shown_frames
from flywheel.data.ingest.egocentric.steps.clips import FramesOf
from flywheel.data.ingest.egocentric.steps.config import StepsConfig
from flywheel.data.ingest.egocentric.steps.gate import GateReport, wilson_low
from flywheel.data.ingest.egocentric.steps.sheet import SheetClip
from flywheel.data.ingest.egocentric.steps.vocab import (
    FIELDS,
    HANDS,
    NOT_APPLICABLE,
    StepLabel,
    Vocab,
    sentence,
)
from flywheel.data.ingest.egocentric.vlm import VisionModel

KINDS = ("verb", "object", "hand", "swap", "shift")
SHIFT_S = (0.5, 1.0)
BOOTSTRAP = 2000


@dataclass(frozen=True)
class Wrong:
    kind: str
    episode_id: str
    index: int
    span: tuple[int, int]
    label: StepLabel


def score_labels(answers: Mapping[str, SheetClip], records: Mapping[str, Mapping[str, Any]],
                 fractions: Sequence[float] | None, vocab: Vocab, cfg: StepsConfig,
                 seed: int = 0) -> dict[str, Any]:
    """Metrics of one task; `records` are `step_labels.json` of the same clips."""
    if gone := sorted(answers.keys() ^ records.keys()):
        raise ValueError(f"answers and records differ in clips: {', '.join(gone[:5])}")
    if not answers:
        raise ValueError("no clip to score")
    model_iou, fixed_iou, near = [], [], []
    second_iou: list[float] = []
    second_near: list[bool] = []
    seconds = 0.0
    by_field: dict[str, list[bool]] = {name: [] for name in FIELDS}
    confusion: Counter[str] = Counter()
    accepted: dict[str, list[bool]] = {}
    order_right: list[bool] = []
    steps = invented = both_wrong = labeler_wrong = 0
    for eid, answer in sorted(answers.items()):
        record, clip = records[eid], answer.clip
        spans = [(s["start"], s["end"]) for s in record["steps"]]
        matched = dict(pair(spans, answer.spans))
        model_iou.append(_mean_iou(spans, answer.spans))
        if fractions is not None:
            starts = [0, *cut.at_fractions(fractions, clip.frames)]
            fixed = list(zip(starts, [*starts[1:], clip.frames]))
            fixed_iou.append(_mean_iou(fixed, answer.spans))
            sequence = vocab.tasks[clip.task].sequence
            if sequence:
                order_right += [k < len(sequence) and sequence[k] == s.label
                                for k, s in enumerate(answer.steps)]
        seconds += record["seconds"]
        if record["second_starts"]:
            begins = [0, *record["second_starts"]]
            second = list(zip(begins, [*begins[1:], clip.frames]))
            second_iou.append(_mean_iou(second, answer.spans))
            second_near += _near(second, answer.spans, cfg.gate.within_s * clip.fps)
        near += _near(spans, answer.spans, cfg.gate.within_s * clip.fps)
        accepted[eid] = []
        for i, step in enumerate(record["steps"]):
            steps += 1
            label = StepLabel(**step["label"])
            truth = answer.steps[matched[i]].label if i in matched else None
            right = truth == label
            if [f for f in step["failed"] if f != "mode"] == []:
                accepted[eid].append(right)
            real = (*vocab.tasks[clip.task].objects, *clip.objects)
            invented += label.object in vocab.distractors and label.object not in real
            if truth is None:
                continue
            for name in FIELDS:
                by_field[name].append(getattr(truth, name) == getattr(label, name))
            confusion[f"{truth.verb} -> {label.verb}"] += 1
            if not right:
                labeler_wrong += 1
                both_wrong += step["verdict"] == "correct"
    flat = [right for clip_ in accepted.values() for right in clip_]
    return {
        "clips": len(answers), "clip_ids": sorted(answers), "steps": steps,
        "tiou": mean(model_iou), "tiou_fixed": mean(fixed_iou) if fixed_iou else None,
        "within_share": mean(near) if near else None,
        "second_found": len(second_iou) / len(answers),
        "second_tiou": mean(second_iou) if second_iou else None,
        "second_within_share": mean(second_near) if second_near else None,
        "seconds_per_step": seconds / steps if steps else None,
        "accepted": len(flat), "accepted_right": sum(flat),
        "correct_low": wilson_low(sum(flat), len(flat)),
        "correct_low_by_clip": _bootstrap_low([c for c in accepted.values() if c], seed),
        "coverage": len(flat) / steps if steps else 0.0,
        "order_right": mean(order_right) if order_right else None,
        "field_right": {k: mean(v) if v else None for k, v in by_field.items()},
        "verbs": dict(confusion.most_common()), "invented_objects": invented,
        "wrong_and_checked_correct": both_wrong, "wrong": labeler_wrong,
    }


def wrong_labels(answers: Mapping[str, SheetClip], vocab: Vocab, per_kind: int,
                 seed: int) -> list[Wrong]:
    """Up to `per_kind` wrong versions of right steps for each kind, drawn by `seed`."""
    out = []
    for kind in KINDS:
        rng = random.Random(f"{seed}:{kind}")
        places = [(eid, i) for eid, a in sorted(answers.items()) for i in range(len(a.steps))]
        rng.shuffle(places)
        made: list[Wrong] = []
        for eid, i in places:
            wrong = _spoil(kind, answers[eid], i, vocab, rng)
            if wrong is not None and len(made) < per_kind:
                made.append(wrong)
        out += made
    return out


def _spoil(kind: str, answer: SheetClip, i: int, vocab: Vocab,
           rng: random.Random) -> Wrong | None:
    step, span, eid = answer.steps[i].label, answer.spans[i], answer.clip.episode_id
    if not step.certain:
        return None
    task = vocab.tasks[answer.clip.task]
    if kind == "verb":
        others = [v for v in task.verbs if v != step.verb]
        if not others:
            return None
        verb = rng.choice(others)
        new = vocab.verbs[verb]
        place = next((p for p in (step.source, step.target) if p != NOT_APPLICABLE), None)

        def fill(word: str | None, old: str) -> str:
            if not word or not task.places:
                return NOT_APPLICABLE
            return old if old != NOT_APPLICABLE else place or next(iter(task.places))
        label = replace(step, verb=verb, source=fill(new.source_word, step.source),
                        target=fill(new.target_word, step.target))
    elif kind == "object":
        known = (*task.objects, *answer.clip.objects)
        label = replace(step, object=rng.choice([d for d in vocab.distractors if d not in known]))
    elif kind == "hand":
        label = replace(step, hand=rng.choice([h for h in HANDS if h != step.hand]))
    elif kind == "swap":
        near = [k for k in (i - 1, i + 1) if 0 <= k < len(answer.steps)
                and answer.steps[k].label != step and answer.steps[k].label.certain]
        if not near:
            return None
        label = answer.steps[rng.choice(near)].label
    else:
        move = round(rng.uniform(*SHIFT_S) * answer.clip.fps)
        options = [(span[0] + d, span[1]) for d in (-move, move)
                   if i > 0 and answer.spans[i - 1][0] < span[0] + d < span[1]]
        if not options:
            return None
        return Wrong(kind, eid, i, rng.choice(options), step)
    return Wrong(kind, eid, i, span, label)


def score_checker(wrong: Sequence[Wrong], answers: Mapping[str, SheetClip],
                  second_starts: Mapping[str, Sequence[int] | None],
                  frames_of: Mapping[str, FramesOf], checker: VisionModel, vocab: Vocab,
                  cfg: StepsConfig) -> dict[str, Any]:
    """Share of each kind refused by the checker alone, and by the checker or a rule."""
    alone: dict[str, list[bool]] = {k: [] for k in KINDS}
    ruled: dict[str, list[bool]] = {k: [] for k in KINDS}
    for item in wrong:
        clip = answers[item.episode_id].clip
        shown, inside = shown_frames(*item.span, clip.frames, clip.fps, cfg.ask.frames_in_step, 0)
        images = frames_of[item.episode_id](shown[inside[0]:inside[1]])
        task = vocab.tasks[clip.task]
        seed = f"{cfg.ask.seed}:{item.kind}:{item.episode_id}:{item.index}"
        refused = check_label(checker, images, sentence(item.label, vocab), task.places,
                              seed) != "correct"
        sequence = task.sequence
        if item.kind == "shift":
            second = second_starts.get(item.episode_id)
            at = item.index - 1
            rule = second is None or at >= len(second) \
                or abs(second[at] - item.span[0]) / clip.fps > cfg.cut.max_gap_s
        else:
            rule = sequence is not None and (item.index >= len(sequence)
                                             or sequence[item.index].verb != item.label.verb)
        alone[item.kind].append(refused)
        ruled[item.kind].append(refused or rule)
    return {"shown": {k: len(v) for k, v in alone.items()},
            "caught_by_checker": {k: mean(v) if v else None for k, v in alone.items()},
            "caught_with_rules": {k: mean(v) if v else None for k, v in ruled.items()}}


def gate_report(task: str, mark: str, attempt: int, labels: dict[str, Any],
                checker: dict[str, Any], cfg: StepsConfig) -> GateReport:
    """Hold the numbers against design 6.2; a number that is missing does not pass."""
    gate = cfg.gate
    enough = all(checker["shown"][kind] >= gate.wrong_per_kind for kind in KINDS)
    source = {k: "caught_with_rules" if k == "shift" else "caught_by_checker" for k in KINDS}
    worst = min(float(checker[source[k]][k]) for k in KINDS) if enough else None
    fixed, within = labels["tiou_fixed"], labels["within_share"]
    cut_holds = fixed is not None and labels["tiou"] >= fixed - gate.tiou_margin

    def passes(level: Any) -> bool:
        return bool(cut_holds and labels["correct_low"] >= level.correct_low
                    and worst is not None and worst >= level.caught)

    auto = passes(gate.auto) and within is not None and within >= gate.auto.within_share \
        and labels["coverage"] >= gate.auto.coverage
    return GateReport(task, mark, attempt, passes(gate.assisted), auto,
                      {**labels, "checker": checker, "worst_caught": worst})


def _mean_iou(spans: Sequence[tuple[int, int]], truth: Sequence[tuple[int, int]]) -> float:
    """By position when both have as many steps, else each true step against its best."""
    if len(spans) == len(truth):
        return mean(iou(a, b) for a, b in zip(spans, truth))
    return mean(max((iou(a, b) for a in spans), default=0.0) for b in truth)


def _near(spans: Sequence[tuple[int, int]], truth: Sequence[tuple[int, int]],
          within: float) -> list[bool]:
    """Per true start after the first: whether the run put one close enough."""
    if len(spans) == len(truth):
        return [abs(a[0] - b[0]) <= within + 1e-9 for a, b in zip(spans[1:], truth[1:])]
    return [any(abs(a[0] - b[0]) <= within + 1e-9 for a in spans[1:]) for b in truth[1:]]


def _bootstrap_low(clips: Sequence[Sequence[bool]], seed: int) -> float | None:
    """2.5 % quantile of the share right when whole clips are drawn again; steps of one clip
    are not independent, which the Wilson bound does not know."""
    if not clips:
        return None
    rng = random.Random(seed)
    shares = []
    for _ in range(BOOTSTRAP):
        drawn = [right for clip in rng.choices(clips, k=len(clips)) for right in clip]
        shares.append(sum(drawn) / len(drawn))
    return sorted(shares)[int(0.025 * BOOTSTRAP)]
