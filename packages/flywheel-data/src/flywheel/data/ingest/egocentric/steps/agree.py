"""How far two people agree on the same clips (design 6.1): the ceiling for a model.

Steps are paired by position when both saw the same number of them, else by overlap (IoU
of at least 0.5, best first). An unpaired step counts in `unmatched`, never disappears.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from flywheel.data.ingest.egocentric.steps.sheet import SheetClip
from flywheel.data.ingest.egocentric.steps.vocab import FIELDS

Span = tuple[int, int]
MIN_IOU = 0.5


@dataclass(frozen=True)
class Difference:
    episode_id: str
    step: int  # 0-based, in the first sheet
    field: str
    first: str
    second: str


@dataclass(frozen=True)
class Agreement:
    clips: int
    pairs: int
    unmatched: int
    kappa: dict[str, float | None]  # None: only one word was ever used
    agreed: dict[str, float]
    boundary_s: list[float]  # |difference| of every paired start after the first step
    differences: list[Difference]


def iou(a: Span, b: Span) -> float:
    inter = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union else 0.0


def pair(first: Sequence[Span], second: Sequence[Span]) -> list[tuple[int, int]]:
    """Index pairs by overlap, best first, each index used once."""
    ranked = sorted(((iou(a, b), i, j) for i, a in enumerate(first)
                     for j, b in enumerate(second)), key=lambda t: (-t[0], t[1], t[2]))
    left, right, pairs = set(range(len(first))), set(range(len(second))), []
    for value, i, j in ranked:
        if value >= MIN_IOU and i in left and j in right:
            left.remove(i)
            right.remove(j)
            pairs.append((i, j))
    return sorted(pairs)


def kappa(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Cohen's kappa; None when both used a single word, where chance explains everything."""
    n = len(pairs)
    if n == 0:
        return None
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[w] * right[w] for w in left) / n**2
    if chance == 1.0:
        return None
    return (sum(a == b for a, b in pairs) / n - chance) / (1 - chance)


def compare(first: Mapping[str, SheetClip], second: Mapping[str, SheetClip]) -> Agreement:
    if only := sorted(first.keys() ^ second.keys()):
        raise ValueError(f"clips in one sheet only: {', '.join(only[:5])}")
    words: dict[str, list[tuple[str, str]]] = {name: [] for name in FIELDS}
    boundary: list[float] = []
    differences: list[Difference] = []
    unmatched = total = 0
    for eid in sorted(first):
        a, b = first[eid], second[eid]
        same = len(a.steps) == len(b.steps)
        pairs = [(i, i) for i in range(len(a.steps))] if same else pair(a.spans, b.spans)
        total += len(pairs)
        if not same:
            unmatched += len(a.steps) + len(b.steps) - 2 * len(pairs)
            differences.append(Difference(eid, 0, "steps", str(len(a.steps)), str(len(b.steps))))
        for i, j in pairs:
            one, two = a.steps[i], b.steps[j]
            if i and j:
                boundary.append(abs(one.start - two.start) / a.clip.fps)
            if one.start != two.start:
                differences.append(
                    Difference(eid, i, "start_frame", str(one.start), str(two.start)))
            for name in FIELDS:
                left, right = getattr(one.label, name), getattr(two.label, name)
                words[name].append((left, right))
                if left != right:
                    differences.append(Difference(eid, i, name, left, right))
    return Agreement(
        clips=len(first), pairs=total, unmatched=unmatched,
        kappa={name: kappa(p) for name, p in words.items()},
        agreed={name: sum(x == y for x, y in p) / len(p) if p else 0.0
                for name, p in words.items()},
        boundary_s=boundary, differences=differences)
