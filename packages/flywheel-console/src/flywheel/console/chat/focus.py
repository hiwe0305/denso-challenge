# ruff: noqa: E501  (one pattern per line: the cue words of a kind stay together)
"""The object a chat question is about (design 29/11/2026 §4, P2-1): one ``FOCUS`` row.

``resolve`` reads the question, the page route and the previous turn's focus, in code and with no
model call, and returns a ``Focus``: what kind of object the question asks about (a run, a round,
the rollouts, one rollout, a condition, a dataset, a training log, a benchmark, the cost, the
project) and which one (run, round, level, seed, repeat, failure label, rollout id, dataset id).
A short follow-up ("Lỗi này tập trung ở seed nào?") keeps the previous object and changes the
kind. ``preload`` names the lookups to call first for the kind (round_report only for a round),
and ``summarize_turns`` writes the last question/answer pairs in a few rows for the model.

A hidden run (``withhold_runs``: run N, DA-50, its ``da50-*`` sessions, its ``jig-n`` folders)
and a run whose test result is not presented (``withhold_eval``) are never resolved: the focus
is ``kind=none``, so the chat's guards answer as they do today. So is a run name or an object id
the console does not present, and every question while the seed cannot be read.

Not wired into the chat yet: the turn (``llm.py``) calls it in a later PR.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, fields
from typing import Any
from urllib.parse import parse_qs

from .common import ManifestUnreadable, norm
from .critique import LEVEL_RX, SEED_RX, known_runs
from .tools_round import (
    FAIL,
    FOCUS,
    RANK_RX,
    asks_held,
    asks_hidden,
    manifest,
    names_planned,
    rounds_named,
)

KINDS = ("run", "round", "rollouts", "rollout", "condition", "dataset", "train_log", "benchmark", "cost", "project", "none")
OBJECT_FIELDS = ("run", "round", "level", "seed", "repeat", "failure", "rollout", "dataset")
_INT_FIELDS = ("level", "seed", "repeat")


@dataclass(frozen=True)
class Focus:
    """The object of one turn. ``kind="none"`` carries no object: the chat runs as before."""

    kind: str = "none"
    run: str | None = None
    round: str | None = None
    level: int | None = None
    seed: int | None = None
    repeat: int | None = None
    failure: str | None = None
    rollout: str | None = None
    dataset: str | None = None
    inherited_from: str | None = None  # "previous" when a follow-up kept the last turn's object

    def row(self) -> str:
        """``FOCUS | kind=rollouts | run=M | level=2 | failure=L-PLACE-POSE``: empty fields left out."""
        cells = [f"kind={self.kind}"]
        for f in (*OBJECT_FIELDS, "inherited_from"):
            v = getattr(self, f)
            if v is not None and v != "":
                cells.append(f"{f}={_cell(v)}")
        return "FOCUS | " + " | ".join(cells)

    def objects(self) -> dict[str, Any]:
        """The object fields that are set."""
        return {f: getattr(self, f) for f in OBJECT_FIELDS if getattr(self, f) is not None}

    @classmethod
    def parse(cls, row: Any) -> Focus:
        """The ``Focus`` a ``row()`` line gives back; ``Focus()`` for anything else."""
        s = str(row or "").strip()
        if not s.startswith("FOCUS"):
            return cls()
        known = {f.name for f in fields(cls)}
        vals: dict[str, Any] = {}
        for cell in s.split("|")[1:]:
            k, sep, v = cell.partition("=")
            k, v = k.strip(), v.strip()
            if not sep or k not in known or not v:
                continue
            if k in _INT_FIELDS:
                if not v.isdigit():
                    continue
                vals[k] = int(v)
            else:
                vals[k] = v
        if vals.get("kind") not in KINDS:
            return cls()
        return cls(**vals)


def _cell(v: Any) -> str:
    return re.sub(r"[|\n\r]+", " ", str(v)).strip()


# ------------------------------------------------------------------ cue words of each kind
# Most specific first: the first kind whose words the question has wins. A rollout id
# ("M/l2-s1000107-r1") and a named failure, run, round or dataset are read apart (``_named``).
_COST = dict(FOCUS)["cost"]
_REPEATS = dict(FOCUS)["repeats"]
KIND_RX: list[tuple[str, re.Pattern[str]]] = [
    ("benchmark", re.compile(r"benchmark|checkpoint (?:gốc )?(?:của )?tác giả|authors?'?s? checkpoint|checkpoint of the authors|ψ\s*0|ψ₀|\bpsi[\s_-]?0\b|\bpaper\b|hai bàn|two[\s-]table|kết quả chuẩn|bảng 60 lượt|60[- ]rollout table", re.I)),
    ("train_log", re.compile(r"\blogs?\b|\bloss\b|w&b|wandb|weights (?:&|and) biases|train (?:mấy|bao nhiêu) bước|bao nhiêu bước train|how many (?:training )?steps|training (?:curve|speed|log|steps)|đường loss|tốc độ train|throughput|\bema50\b", re.I)),
    ("cost", re.compile(_COST.pattern + r"|sổ chi phí|\bledger\b", re.I)),
    ("condition", re.compile(_REPEATS.pattern + r"|\bseeds?\b|điều kiện|\bconditions?\b", re.I)),
    ("rollouts", re.compile(r"\blượt\b|\brollouts?\b|\btrials?\b|phân bố|\bdistribution\b|độ lệch|khoảng cách|\bcm\b|góc lệch|\byaw\b|thời gian mô phỏng|\bsim(?:ulated)? time\b|tệ nhất|\bworst\b|\bfarthest\b|xa nhất", re.I)),
    ("dataset", re.compile(r"bộ dữ liệu|tập dữ liệu|tập train|\bdatasets?\b|thẻ dữ liệu|data card|\bepisodes?\b|\bcatalog\b|nguồn gốc dữ liệu|\blineage\b", re.I)),
    ("project", re.compile(r"dự án|\bproject\b|tiến độ|tình hình|đang ở đâu|where (?:does|do|is) .{0,30}stand|\broadmap\b|còn thiếu gì|what is missing", re.I)),
    ("round", re.compile(r"\bvòng\b|\brounds?\b|báo cáo vòng", re.I)),
]
# a question about the next steps, with no round or run named, is about the project
_NEXT = dict(FOCUS)["next"]

# a rollout id as the rollout tools write it: run/l<level>-s<seed>[-r<repeat>], repeat 0 unwritten
ROLLOUT_RX = re.compile(r"(?<![\w/])([A-Za-z][\w]*)/l(\d)-s(\d+)(?:-r(\d))?(?![\w-])")
_LEVEL_L_RX = re.compile(r"(?<![\w-])L([0-9])(?![\w-])")
_REPEAT_RX = re.compile(r"(?:lượt lặp|lần lặp|lặp lại lần|\brepeat)\s*(?:thứ\s*)?(\d)\b", re.I)
# "run X", "model X", "policy X": a name the question gives as a run
_RUN_WORD_RX = re.compile(r"(?<![\w])(?:run|model|policy|bản)\s+([A-Za-z][A-Za-z0-9_]{0,7})(?![\w])", re.I)
# model names that follow "model" and are no run (the base model of the task)
_MODEL_NAME_RX = re.compile(r"psi[_-]?0[\w.-]*|pi[_-]?0[\w.-]*", re.I)
# the field a question asks for is not a filter: "ở seed nào" asks which seed
_ASKS_FIELD = {
    "seed": re.compile(r"seed (?:nào|gì)|which seeds?|what seeds?", re.I),
    "level": re.compile(r"mức (?:nào|gì)|which levels?", re.I),
    "rollout": re.compile(r"lượt (?:nào|gì)|which rollouts?", re.I),
    "repeat": re.compile(r"(?:lượt|lần) lặp (?:nào|thứ mấy)|which repeats?", re.I),
}
# a follow-up points back at the last object ("lỗi này", "những lượt đó", "còn mức 1 thì sao")
_BACK_RX = re.compile(r"(?<![\w])(?:này|đó|ấy|kia|vậy|nó|chúng|thì sao)(?![\w])|^\s*còn\b|\b(?:it|its|this|that|these|those|them|there|same|what about|how about)\b", re.I)
FOLLOW_MAX = 90  # as ``llm.FOLLOW_MAX_CHARS``: longer, a question names its own topic

# failure labels in the words a question uses (the scorer codes and the FAIL names too)
_FAIL_WORDS: dict[str, str] = {
    "L-PLACE-POSE": r"đặt lệch|lệch vị trí|đặt sai chỗ|misplac\w*|place pose|placement error",
    "L-TRAY-TILT": r"khay nghiêng|nghiêng khay|bị nghiêng|\btilt\w*",
    "L-TIMEOUT": r"hết giờ|quá giờ|time ?out|timed out",
    "L-PART-DROP": r"rơi khay|làm rơi|\bdrop(?:s|ped)?\b",
    "L-ONE-HAND": r"một tay|one[\s-]hand",
}
FAIL_RX: list[tuple[str, re.Pattern[str]]] = [
    (code, re.compile(r"(?<![\w-])" + re.escape(code) + r"(?![\w-])|" + "|".join(re.escape(w) for w in FAIL.get(code, ())) + "|" + words, re.I))
    for code, words in _FAIL_WORDS.items()
]

# which object fields each kind keeps from the previous turn or the route (named ones stay)
KEEP: dict[str, frozenset[str]] = {
    "run": frozenset({"run", "round"}),
    "round": frozenset({"round", "level"}),
    "rollouts": frozenset({"run", "round", "level", "seed", "repeat", "failure"}),
    "rollout": frozenset({"run", "round", "level", "seed", "repeat", "failure", "rollout"}),
    "condition": frozenset({"run", "round", "level", "seed", "failure"}),
    "dataset": frozenset({"dataset", "run"}),
    "train_log": frozenset({"run", "round"}),
    "benchmark": frozenset({"run", "round", "level"}),
    "cost": frozenset({"run", "round"}),
    "project": frozenset(),
    "none": frozenset(),
}

# the lookups to call first for each kind; names of ``registry.TOOLS`` (test_focus checks them)
PRELOAD: dict[str, list[str]] = {
    "run": ["run_card"],
    "round": ["round_report"],
    "rollouts": ["rollouts"],
    "rollout": ["rollout_get"],
    "condition": ["conditions"],
    "dataset": ["dataset_stats"],
    "train_log": ["train_log"],
    "benchmark": ["benchmark"],
    "cost": ["ledger_query"],
    "project": ["project_status"],
    "none": [],
}
# the page a route opens gives the kind when the question's words give none
_PAGE_KIND = {"data": "dataset", "eval": "rollouts", "sim": "rollouts", "follow": "rollouts", "runs": "run",
              "cost": "cost", "report": "round", "diagnose": "round"}  # fmt: skip


# ------------------------------------------------------------------ the parts of a question
def _blocked(q: str) -> bool:
    """A hidden or held object is named, or the seed cannot say which ones are."""
    try:
        return asks_hidden(q) or asks_held(q)
    except ManifestUnreadable:
        return True


def _run_pattern(run: str) -> re.Pattern[str]:
    """A run id as a word: plain letters ("M") in their own case, or in any case after "run";
    other ids ("C_70") in any case, with or without the underscore."""
    if re.fullmatch(r"[A-Z][A-Za-z]{0,3}", run):
        return re.compile(rf"(?<![\w/])(?:{re.escape(run)}|(?i:(?:run|model|policy|bản)\s+{re.escape(run)}))(?![\w/])")
    body = r"[_\s-]?".join(re.escape(p) for p in run.split("_"))
    return re.compile(rf"(?<![\w/])(?:{body})(?![\w/])", re.I)


def _runs_in(q: str, runs: Sequence[str]) -> list[str]:
    return [r for r in runs if _run_pattern(r).search(q)]


def _unknown_run(q: str, runs: Sequence[str], datasets: dict[str, str]) -> bool:
    """The question gives a run name ("run X") that is no presented run, no model family of one
    ("policy C" for C_70, C_ALL), no planned run (K) and no dataset."""
    low = {r.lower() for r in runs}
    for m in _RUN_WORD_RX.finditer(q):
        c = m.group(1)
        looks = (len(c) == 1 and c.lower() not in {"a", "i"}) or bool(re.search(r"[A-Z0-9_]", c))
        if not looks or c.lower() in low or norm(c) in datasets or _MODEL_NAME_RX.fullmatch(c):
            continue
        if any(r.lower().startswith(c.lower() + "_") for r in runs):
            continue  # a family of presented runs
        try:
            if c in names_planned(f"run {c}"):
                continue
        except ManifestUnreadable:
            return True
        return True
    return False


_ID_TOKEN_RX = re.compile(r"(?<![\w/-])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+(?![\w/-])")


def _unknown_id(q: str, runs: Sequence[str], rounds: Sequence[str], datasets: dict[str, str]) -> bool:
    """The question writes an object id ("abc-x9": parts joined by - or _, a digit, a part of three
    letters or more) that is no presented run, round or dataset: a name the console does not show,
    which only the chat's guards may answer."""
    known = {r.lower() for r in (*runs, *rounds)}
    for m in _ID_TOKEN_RX.finditer(q):
        tok = m.group(0)
        if not re.search(r"\d", tok) or not re.search(r"[A-Za-z]{3}", tok):
            continue  # "H1-H3", "two-table", "L-PLACE-POSE" are no object ids
        if tok.lower() in known or norm(tok) in datasets or _MODEL_NAME_RX.fullmatch(tok):
            continue
        if any(_run_pattern(r).fullmatch(tok) for r in runs):
            continue
        return True
    return False


def _rounds_in(q: str, rounds: Sequence[str]) -> list[str]:
    out = [r for r in rounds if re.search(r"(?<![\w-])" + re.escape(r) + r"(?![\w-])", q, re.I)]
    try:
        out += [r for r in rounds_named(q) if r in rounds]  # "vòng 1", "vòng đồ gá", "jig"
    except ManifestUnreadable:
        pass
    return list(dict.fromkeys(out))


def _datasets_in(q: str, datasets: dict[str, str], runs: Sequence[str]) -> list[str]:
    """Dataset ids or aliases written as id-looking tokens (as ``registry._dataset_in``), never a
    token that is a run name."""
    low = {r.lower() for r in runs}
    hit: list[str] = []
    for tok in re.findall(r"[A-Za-z0-9_+\-]+", q):
        looks = bool(re.search(r"[0-9_\-]", tok)) or (tok.isupper() and len(tok) >= 3)
        if looks and tok.lower() not in low and norm(tok) in datasets:
            hit.append(datasets[norm(tok)])
    return list(dict.fromkeys(hit))


def _failure_in(q: str) -> str | None:
    return next((code for code, rx in FAIL_RX if rx.search(q)), None)


def _route(route: Any, runs: Sequence[str], rounds: Sequence[str], datasets: dict[str, str]) -> tuple[str, dict[str, Any]]:
    """(page, object fields) of a route such as ``#/data/S70`` or ``#/follow?round=r&level=2&seed=s``;
    a value the seed does not present is dropped."""
    r = str(route or "").strip().lstrip("#").lstrip("/")
    path, _, query = r.partition("?")
    parts = [p for p in path.split("/") if p]
    page = parts[0] if parts else ""
    qs = {k: v[0] for k, v in parse_qs(query).items() if v}
    out: dict[str, Any] = {}
    if page == "data" and len(parts) > 1 and norm(parts[1]) in datasets and not _blocked(parts[1]):
        out["dataset"] = datasets[norm(parts[1])]
    if qs.get("round") in rounds:
        out["round"] = qs["round"]
    if qs.get("run") in runs:
        out["run"] = qs["run"]
    for k in _INT_FIELDS:
        if str(qs.get(k, "")).isdigit():
            out[k] = int(qs[k])
    return page, out


def _default_datasets() -> dict[str, str]:
    from .resolve import dataset_items

    out: dict[str, str] = {}
    for iid, names in dataset_items():
        for n in [iid, *names]:
            if n and norm(n):
                out.setdefault(norm(n), iid)
    return out


def _default_rounds() -> list[str]:
    return [str(r.get("id")) for r in manifest().get("rounds") or [] if isinstance(r, dict) and r.get("id")]


def _follow_up(q: str) -> bool:
    if not 0 < len(q.strip()) <= FOLLOW_MAX:
        return False
    if _BACK_RX.search(q):
        return True
    from .llm import is_follow_up  # lazy: llm is the turn and will import this module

    return is_follow_up(q)


# ------------------------------------------------------------------ resolve
def resolve(
    question: Any,
    route: Any = None,
    previous: Focus | str | None = None,
    *,
    runs: Iterable[str] | None = None,
    rounds: Iterable[str] | None = None,
    datasets: Iterable[str] | None = None,
) -> Focus:
    """The object ``question`` asks about. ``runs``, ``rounds`` and ``datasets`` are what may be
    named (default: ``known_runs()``, the index rounds, the catalog ids and aliases); ``previous``
    is the last turn's focus (a ``Focus`` or its row)."""
    q = re.sub(r"^\[Pinned context:[^\]]*\]\s*", "", str(question or "")).strip()
    if not q or _blocked(q):
        return Focus()
    try:
        run_ids = [str(r) for r in (known_runs() if runs is None else runs) if r]
        round_ids = [str(r) for r in (_default_rounds() if rounds is None else rounds) if r]
        ds = _default_datasets() if datasets is None else {norm(d): str(d) for d in datasets if d and norm(d)}
    except ManifestUnreadable:
        return Focus()
    if not run_ids:
        return Focus()  # the seed presents no run: nothing may be named
    prev = Focus.parse(previous) if isinstance(previous, str) else previous

    # 1. the objects the question names
    named: dict[str, Any] = {}
    text = q
    if m := ROLLOUT_RX.search(q):
        run = next((r for r in run_ids if r.lower() == m.group(1).lower()), None)
        if run is None:
            return Focus()  # a rollout of a run that is not presented
        named.update(rollout=m.group(0) if m.group(1) == run else run + m.group(0)[len(m.group(1)):],
                     run=run, level=int(m.group(2)), seed=int(m.group(3)), repeat=int(m.group(4) or 0))  # fmt: skip
        text = ROLLOUT_RX.sub(" ", q)
    if _unknown_run(text, run_ids, ds) or _unknown_id(text, run_ids, round_ids, ds):
        return Focus()
    many_runs = False
    if "run" not in named:
        found = _runs_in(text, run_ids)
        if len(found) == 1:
            named["run"] = found[0]
        many_runs = len(found) > 1
    found_rounds = _rounds_in(text, round_ids)
    if len(found_rounds) == 1:
        named["round"] = found_rounds[0]
    if found_ds := _datasets_in(text, ds, run_ids):
        named["dataset"] = found_ds[0]
    if "level" not in named and (lv := LEVEL_RX.search(text) or _LEVEL_L_RX.search(text)):
        named["level"] = int(lv.group(1))
    if "seed" not in named and (sd := SEED_RX.search(text)):
        named["seed"] = int(sd.group(0))
    if "repeat" not in named and (rp := _REPEAT_RX.search(text)):
        named["repeat"] = int(rp.group(1))
    if fl := _failure_in(text):
        named["failure"] = fl

    # 2. the kind its words ask for
    kind = "rollout" if "rollout" in named else next((k for k, rx in KIND_RX if rx.search(text)), "")
    if kind in ("", "round", "project") and named.get("failure"):
        kind = "rollouts"  # a failure label is read through the rollouts that have it
    if kind in ("", "round") and "seed" in named:
        kind = "condition"
    if not kind and "dataset" in named:
        kind = "dataset"
    try:
        planned = bool(names_planned(text))
    except ManifestUnreadable:
        return Focus()
    if not kind and (planned or (_NEXT.search(text) and not named.get("run") and "round" not in named)):
        kind = "project"
    if kind in ("", "run") and many_runs:
        kind = "round"  # two runs side by side are read from their round
    if not kind and RANK_RX.search(text) and "run" not in named:
        kind = "round"
    if not kind and "run" in named:
        kind = "run"
    if kind == "round" and "run" in named:
        kind = "run"  # one run named in its round: the run is the object

    # 3. a follow-up keeps the previous object; the route fills what is still missing
    inherit = (
        prev is not None
        and prev.kind != "none"
        and not any(f in named for f in ("run", "round", "rollout", "dataset"))
        and (prev.run is None or prev.run in run_ids)
        and _follow_up(q)
    )
    page, from_route = _route(route, run_ids, round_ids, ds)
    if not kind:
        kind = prev.kind if inherit and prev is not None else ""
    if not kind:
        kind = "condition" if page == "follow" and "seed" in from_route else _PAGE_KIND.get(page, "")
    if not kind:
        return Focus()

    keep = KEEP[kind]
    base: dict[str, Any] = {}
    if inherit and prev is not None:
        base = {k: v for k, v in prev.objects().items() if k in keep}
    for k, v in from_route.items():
        if k in keep:
            base.setdefault(k, v)
    for f, rx in _ASKS_FIELD.items():
        if rx.search(q):
            base.pop(f, None)
    vals = {**base, **named}
    used_prev = inherit and prev is not None and any(vals.get(k) == v and k not in named for k, v in prev.objects().items())
    return Focus(kind=kind, inherited_from="previous" if used_prev else None, **vals)


def preload(focus: Focus) -> list[str]:
    """The lookups to call first for ``focus``: round_report only for a round, a dataset search
    when a dataset question names none."""
    if focus.kind == "dataset" and not focus.dataset:
        return ["catalog_search"]
    return list(PRELOAD.get(focus.kind, []))


# ------------------------------------------------------------------ the last turns, in short
SUMMARY_Q_CHARS = 200
SUMMARY_NUMBERS = 6
_NUM_RX = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?:\s*/\s*\d+(?:[.,]\d+)*)?(?:\s?(?:%|cm|°|CU|USD|VND)(?![\w]))?")


def _numbers(answer: str) -> list[str]:
    s = re.sub(r"\]\([^)]*\)", "]", str(answer or ""))  # link targets carry ids, not facts
    s = re.sub(r"#/\S+", " ", s)
    s = re.sub(r"(?m)^\s*\d+[.)]\s", " ", s)  # list numbering
    return list(dict.fromkeys(m.group(0).strip() for m in _NUM_RX.finditer(s)))[:SUMMARY_NUMBERS]


def _short(q: str) -> str:
    s = re.sub(r"\s+", " ", re.sub(r"^\[Pinned context:[^\]]*\]\s*", "", q)).strip()
    return s if len(s) <= SUMMARY_Q_CHARS else s[: SUMMARY_Q_CHARS - 1].rstrip() + "…"


def summarize_turns(pairs: Sequence[Sequence[Any]], limit: int = 2) -> str:
    """The last ``limit`` question/answer pairs as rows for the model's context: the question, its
    FOCUS row and at most six numbers of the answer, never the answer's text. A pair is
    ``(question, answer)`` or ``(question, answer, focus)``; a missing focus is resolved here, each
    pair after the one before it. A question about a hidden or held object keeps none of its words."""
    items = [p for p in pairs if p and len(p) >= 2]
    prev: Focus | None = None
    rows: list[list[str]] = []
    for p in items:
        q, a = str(p[0] or ""), str(p[1] or "")
        if _blocked(q):
            rows.append(["TURN | q=(not presented)", Focus().row()])
            prev = None
            continue
        given = p[2] if len(p) > 2 else None
        f = Focus.parse(given) if isinstance(given, str) else given if isinstance(given, Focus) else resolve(q, previous=prev)
        out = [f"TURN | q={_cell(_short(q))}", f.row()]
        if nums := _numbers(a):
            out.append("NUMBERS | " + "; ".join(_cell(n) for n in nums))
        rows.append(out)
        prev = f
    keep = rows[-limit:] if limit > 0 else []
    for i, r in enumerate(keep):
        r[0] = r[0].replace("TURN | ", f"TURN | ago={len(keep) - i} | ", 1)
    return "\n".join(line for r in keep for line in r)
