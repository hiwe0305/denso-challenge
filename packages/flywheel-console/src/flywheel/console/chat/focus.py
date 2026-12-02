# ruff: noqa: E501  (one pattern per line: the cue words of a kind stay together)
"""The object a chat question is about (design 29/11/2026 §4, P2-1): one ``FOCUS`` row.

``resolve`` reads the question, the page route and the previous turn's focus, in code and with no
model call, and returns a ``Focus``: what kind of object the question asks about (a run, a round,
the rollouts, one rollout, a condition, a dataset, a training log, a benchmark, the cost, the
project) and which one (run, round, level, seed, repeat, failure label, rollout id, dataset id).
A short follow-up ("Lỗi này tập trung ở seed nào?") keeps the previous object and changes the
kind; "Còn C_70 thì sao?" keeps the previous kind and filters and swaps the run. Two runs or two
rounds named fill ``compare_runs`` / ``compare_rounds``. ``preload`` names the lookups to call
first (round_report for a round, or a run question about marks or failures), and
``summarize_turns`` writes the last question/answer pairs in a few rows for the model.

``kind=none`` means **no focus**: the turn runs as it does today, with today's guards. It never
means "refuse"; the existing guards (hidden, held, identity, prompt) decide refusals. A question
with no object gets it, and so does every question that names something the console does not
present: a hidden run (``withhold_runs``: run N, DA-50, its ``da50-*`` sessions, its ``jig-n``
folders), a run whose test result is not presented (``withhold_eval``), a run name, story id or
object id the index does not show, and every question while the seed cannot be read.

The turn (``llm.py``) resolves the newest question after its guards with the previous turn's
focus (the FOCUS row the client keeps on the answer, or the earlier questions resolved again),
loads ``preload`` after the lookups it forces today, tells the model the row and the last two
turns in short, and hands the object to the lookups as ``focus`` (``tools_objects``).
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
OBJECT_FIELDS = ("run", "round", "level", "seed", "repeat", "failure", "rollout", "dataset", "story")
# what a comparison sets side by side: the runs, and the rounds they come from (or the rounds named)
LIST_FIELDS = ("compare_runs", "compare_rounds")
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
    story: str | None = None  # a story id the index shows ("DA-47")
    compare_runs: tuple[str, ...] = ()
    compare_rounds: tuple[str, ...] = ()
    # two or more levels named ("level 1, level 2 của run M", live 2/12/2026): shown, never a
    # filter; ``level`` stays None so no lookup reads only the first one
    levels: tuple[int, ...] = ()
    inherited_from: str | None = None  # "previous" when a follow-up kept the last turn's object

    def row(self) -> str:
        """``FOCUS | kind=rollouts | run=M | level=2 | failure=L-PLACE-POSE``: empty fields left out."""
        cells = [f"kind={self.kind}"]
        for f in (*OBJECT_FIELDS, *LIST_FIELDS, "levels", "inherited_from"):
            v = getattr(self, f)
            if isinstance(v, tuple):
                v = ",".join(str(x) for x in v)
            if v is not None and v != "":
                cells.append(f"{f}={_cell(v)}")
        return "FOCUS | " + " | ".join(cells)

    def objects(self) -> dict[str, Any]:
        """The object fields that are set (a comparison's lists when not empty)."""
        return {f: getattr(self, f) for f in (*OBJECT_FIELDS, *LIST_FIELDS) if getattr(self, f) not in (None, ())}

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
            elif k in LIST_FIELDS:
                vals[k] = tuple(x.strip() for x in v.split(",") if x.strip())
            elif k == "levels":
                vals[k] = tuple(int(x) for x in v.split(",") if x.strip().isdigit())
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
# runs' success counts or which run is highest are about the runs, not the rollouts: the round's
# report (#289). Mirrors ``registry._RUN_LEVEL_RX``; test_focus checks the two stay equal.
RUN_LEVEL_RX = re.compile(r"\brun nào\b|\bwhich runs?\b|số lượt|cao nhất|tốt nhất|nhiều nhất|nhiều lượt|"
                          r"\bmost\b|\bbest\b|\bhighest\b|\bnumber of\b", re.I)  # fmt: skip
# a run question about marks, levels or success also reads the round's report (checklist question 1)
MARKS_RX = re.compile(r"đạt mốc|\bmốc\b|\bmức\b|thành công|\bCI\b|số lượt|\bsuccess\w*|\blevels?\b|threshold|\bmarks?\b|\bmeets?\b", re.I)
# a why-it-fails or failure question about a run also reads the round's failure lookups
WHY_FAIL_RX = re.compile(dict(FOCUS)["why"].pattern + "|" + dict(FOCUS)["fail"].pattern, re.I)
# a story id as the docs write it: DA-47, S1-04
STORY_RX = re.compile(r"(?<![\w-])(?:[A-Za-z]{2,4}|[A-Za-z]\d)-\d{2,3}(?![\w-])")
# "còn C_70 thì sao", "what about C_70": the same question for another run
_SWAP_RX = re.compile(r"^\s*còn\b|thì sao|what about|how about|\band for\b", re.I)

# a rollout id as the rollout tools write it: run/l<level>-s<seed>[-r<repeat>], repeat 0 unwritten
ROLLOUT_RX = re.compile(r"(?<![\w/])([A-Za-z][\w]*)/l(\d)-s(\d+)(?:-r(\d))?(?![\w-])")
_LEVEL_L_RX = re.compile(r"(?<![\w-])L([0-9])(?![\w-])")
# levels written as a list ("mức 1, 2", "level 1 và 2", "levels 1 and 2"), never "mức 0,8"
_LEVEL_LIST_RX = re.compile(r"\b(?:mức|levels?)\s+\d(?:\s*(?:/|&|và|and|or|hoặc)\s*\d|,\s+\d)+(?![.,]?\d)", re.I)


def levels_in(text: str) -> list[int]:
    """Every level the text names, in order, each once: "level 1, level 2", "mức 1, 2", "L1, L2"."""
    found = [(m.start(), int(m.group(1))) for rx in (LEVEL_RX, _LEVEL_L_RX) for m in rx.finditer(text)]
    found += [(m.start(), int(d)) for m in _LEVEL_LIST_RX.finditer(text) for d in re.findall(r"\d", m.group(0))]
    return list(dict.fromkeys(lv for _, lv in sorted(found)))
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
    "round": frozenset({"round", "level", *LIST_FIELDS}),
    "rollouts": frozenset({"run", "round", "level", "seed", "repeat", "failure"}),
    "rollout": frozenset({"run", "round", "level", "seed", "repeat", "failure", "rollout"}),
    "condition": frozenset({"run", "round", "level", "seed", "failure"}),
    "dataset": frozenset({"dataset", "run"}),
    "train_log": frozenset({"run", "round"}),
    "benchmark": frozenset({"run", "round", "level"}),
    "cost": frozenset({"run", "round"}),
    "project": frozenset({"story"}),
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
    """The runs ``q`` names, in the order it names them."""
    at = {r: m.start() for r in runs if (m := _run_pattern(r).search(q))}
    return sorted(at, key=lambda r: at[r])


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


def _unknown_id(q: str, runs: Sequence[str], rounds: Sequence[str], datasets: dict[str, str], stories: Sequence[str] = ()) -> bool:
    """The question writes an object id ("abc-x9": parts joined by - or _, a digit, a part of three
    letters or more) that is no presented run, round or dataset: a name the console does not show,
    which only the chat's guards may answer."""
    known = {r.lower() for r in (*runs, *rounds, *stories)}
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


def _default_stories() -> list[str]:
    """The story ids the index shows (``tasks.json`` and ``story.json``, both without the hidden
    runs), never a hidden story (``withhold_runs[].stories``)."""
    import json

    from .common import hidden_runs, story

    hide = hidden_runs()
    text = json.dumps(manifest(), ensure_ascii=False) + json.dumps(story(), ensure_ascii=False)
    ids = dict.fromkeys(m.group(0).upper() for m in STORY_RX.finditer(text))
    return [s for s in ids if not hide.story(s)]


def _run_rounds(rounds: Sequence[str]) -> dict[str, str]:
    """{run: round} of the index rounds among ``rounds``; a run of two rounds keeps the first."""
    out: dict[str, str] = {}
    try:
        for r in manifest().get("rounds") or []:
            if isinstance(r, dict) and str(r.get("id")) in rounds:
                for x in r.get("runs") or []:
                    if isinstance(x, dict) and x.get("id"):
                        out.setdefault(str(x["id"]), str(r["id"]))
    except ManifestUnreadable:
        return {}
    return out


def _round_short(rid: str, lang: str = "vi") -> str:
    """A round as the answers call it: "vòng 1" / "round 1" when its title opens with its number
    ("Vòng 1 Failure → Data …"), else its id."""
    try:
        for r in manifest().get("rounds") or []:
            if isinstance(r, dict) and str(r.get("id")) == rid:
                n, title = r.get("number"), r.get("title")
                vi = str(title.get("vi") if isinstance(title, dict) else title or "")
                if isinstance(n, int) and re.match(rf"vòng {n}\b", vi, re.I):
                    return f"vòng {n}" if lang != "en" else f"round {n}"
    except ManifestUnreadable:
        pass
    return rid


def _and(items: Sequence[str], lang: str) -> str:
    word = " và " if lang != "en" else " and "
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + word + items[-1]


def compare_words(f: Focus, lang: str = "vi") -> str:
    """A comparison's object in a few words, for the answer's opening and "Đối tượng: …":
    "M so với 4 run vòng 1" (the first run from another round than the others), "C_70 và C_ALL"
    (runs of one round), "vòng tray-r1 và vòng tray-jig-r1" (rounds without runs). Empty when the
    focus is no comparison or its runs mix rounds another way."""
    en = lang == "en"
    runs = list(f.compare_runs)
    if not runs:
        if len(f.compare_rounds) < 2:
            return ""
        return _and([("round " if en else "vòng ") + r for r in f.compare_rounds], lang)
    try:
        where = _run_rounds(list(f.compare_rounds) or _default_rounds())
    except ManifestUnreadable:
        where = {}
    homes = [where.get(r) for r in runs]
    first, rest = runs[0], runs[1:]
    rest_homes = set(homes[1:])
    if rest and len(rest_homes) == 1 and None not in rest_homes and homes[0] and homes[0] not in rest_homes:
        if len(rest) == 1:
            return f"{first} beside {rest[0]}" if en else f"{first} so với {rest[0]}"
        short = _round_short(str(homes[1]), lang)
        if en:
            return f"{first} beside the {len(rest)} {short.replace(' ', '-')} runs" if short.startswith("round ") else f"{first} beside the {len(rest)} runs of {short}"
        return f"{first} so với {len(rest)} run {short}"
    if len(set(homes)) == 1:
        return _and(runs, lang)
    return ""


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
    stories: Iterable[str] | None = None,
) -> Focus:
    """The object ``question`` asks about. ``runs``, ``rounds``, ``datasets`` and ``stories`` are
    what may be named (default: ``known_runs()``, the index rounds, the catalog ids and aliases, the
    story ids the index shows); ``previous`` is the last turn's focus (a ``Focus`` or its row).
    ``kind=none`` is no focus, never a refusal (see the module docstring)."""
    q = re.sub(r"^\[Pinned context:[^\]]*\]\s*", "", str(question or "")).strip()
    if not q or _blocked(q):
        return Focus()
    try:
        run_ids = [str(r) for r in (known_runs() if runs is None else runs) if r]
        round_ids = [str(r) for r in (_default_rounds() if rounds is None else rounds) if r]
        ds = _default_datasets() if datasets is None else {norm(d): str(d) for d in datasets if d and norm(d)}
        story_ids: list[str] = []
        if STORY_RX.search(q):  # read the index only when the question writes a story id
            story_ids = [str(x).upper() for x in (_default_stories() if stories is None else stories) if x]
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
    for sm in STORY_RX.finditer(text):
        if sm.group(0).upper() not in story_ids and norm(sm.group(0)) not in ds:
            return Focus()  # a story the index does not show
        if sm.group(0).upper() in story_ids:
            named.setdefault("story", sm.group(0).upper())
    if _unknown_run(text, run_ids, ds) or _unknown_id(text, run_ids, round_ids, ds, story_ids):
        return Focus()
    if "run" not in named:
        found = _runs_in(text, run_ids)
        if len(found) == 1:
            named["run"] = found[0]
        elif len(found) > 1:
            named["compare_runs"] = tuple(found)
    found_rounds = _rounds_in(text, round_ids)
    if len(found_rounds) == 1:
        named["round"] = found_rounds[0]
    elif len(found_rounds) > 1:
        named["compare_rounds"] = tuple(found_rounds)
    if found_ds := _datasets_in(text, ds, run_ids):
        named["dataset"] = found_ds[0]
    if "level" not in named and (lvs := levels_in(text)):
        if len(lvs) == 1:
            named["level"] = lvs[0]
        else:
            named["levels"] = tuple(lvs)  # several levels: none of them filters a lookup
    if "seed" not in named and (sd := SEED_RX.search(text)):
        named["seed"] = int(sd.group(0))
    if "repeat" not in named and (rp := _REPEAT_RX.search(text)):
        named["repeat"] = int(rp.group(1))
    if fl := _failure_in(text):
        named["failure"] = fl
    # a run's round comes from the data: a run named with a round it is not in ("M so với các run
    # vòng 1") sets that run beside the round's runs, never M "in" round 1 (R2, the 60-rollout ladder)
    cross = False
    if "run" in named and "round" in named and "rollout" not in named:
        where = _run_rounds(round_ids)
        home, there = where.get(named["run"]), named["round"]
        if home and home != there:
            others = [r for r in run_ids if where.get(r) == there and r != named["run"]]
            named["compare_runs"] = (named.pop("run"), *others)
            named["compare_rounds"] = (home, named.pop("round"))
            cross = True

    # 2. the kind its words ask for (``cue``); a run named alone gives "run" further down
    cue = "rollout" if "rollout" in named else next((k for k, rx in KIND_RX if rx.search(text)), "")
    if cue in ("", "round", "project") and named.get("failure"):
        cue = "rollouts"  # a failure label is read through the rollouts that have it
    if cue in ("", "round") and "seed" in named:
        cue = "condition"
    if cue == "rollouts" and RUN_LEVEL_RX.search(text) and not {"seed", "rollout"} & set(named):
        # the runs' success counts or which run is highest: the round's report, not the rollouts
        if "run" not in named:
            cue = "round"
        elif not named.get("failure"):
            cue = "run"  # one run's success count: its card and the round's report
    if not cue and "dataset" in named:
        cue = "dataset"
    if not cue and "story" in named:
        cue = "project"
    try:
        planned = bool(names_planned(text))
    except ManifestUnreadable:
        return Focus()
    if not cue and (planned or (_NEXT.search(text) and not named.get("run") and "round" not in named)):
        cue = "project"
    if not cue and RANK_RX.search(text) and "run" not in named:
        cue = "round"

    compare = "compare_runs" in named or "compare_rounds" in named
    if compare and (cross or cue in ("", "round", "run")):
        cue = "round"
        if "compare_runs" in named:
            where = _run_rounds(round_ids)
            homes = list(dict.fromkeys(where.get(r, "") for r in named["compare_runs"]))
            if len(homes) == 1 and homes[0]:
                named.setdefault("round", homes[0])  # runs of one round: that round's report
            else:
                named["compare_rounds"] = tuple(h for h in homes if h)  # the ladder across rounds
                named.pop("round", None)

    # 3. a follow-up keeps the previous object; the route fills what is still missing
    usable_prev = prev is not None and prev.kind != "none" and (prev.run is None or prev.run in run_ids)
    own = {"round", "rollout", "dataset", "story", "compare_runs", "compare_rounds"} & set(named)
    # "Còn C_70 thì sao?": the same question for another run, the previous kind and filters kept
    swap = bool(usable_prev and "run" in named and not own and _SWAP_RX.search(q) and _follow_up(q))
    # a short question that names no object of its own and asks about rollouts or conditions
    # ("Mở video lượt tệ nhất cho tôi" after "lỗi đặt lệch của M", S1) keeps the previous object;
    # other kinds need a word that points back, so a checklist asked in one conversation ("Run nào
    # tốt nhất?", "Tổng chi phí cả dự án?") never takes the run of the question before (Hiếu 29/11)
    bare = not named and cue in ("rollouts", "rollout", "condition") and 0 < len(q.strip()) <= FOLLOW_MAX
    inherit = bool(usable_prev and "run" not in named and not own and (bare or _follow_up(q)))
    kind = cue
    if not kind and swap and prev is not None:
        kind = "rollouts" if prev.kind == "rollout" else prev.kind
    if not kind and "run" in named:
        kind = "run"
    if kind == "round" and "run" in named and not compare:
        kind = "run"  # one run named in its round: the run is the object
    page, from_route = _route(route, run_ids, round_ids, ds)
    if not kind and inherit and prev is not None:
        kind = prev.kind
    if not kind:
        kind = "condition" if page == "follow" and "seed" in from_route else _PAGE_KIND.get(page, "")
    if not kind:
        return Focus()

    keep = KEEP[kind]
    base: dict[str, Any] = {}
    if (inherit or swap) and prev is not None:
        drop = {"run", "rollout"} if swap else set()
        if RUN_LEVEL_RX.search(q):
            drop |= {"run", "rollout"}  # a question across runs ("run nào", "cao nhất") never keeps one run
        base = {k: v for k, v in prev.objects().items() if k in keep and k not in drop}
    for k, v in from_route.items():
        if k in keep:
            base.setdefault(k, v)
    for f, rx in _ASKS_FIELD.items():
        if rx.search(q):
            base.pop(f, None)
    if "levels" in named:
        base.pop("level", None)  # the levels the question names, not one kept from before or the page
    vals = {**base, **named}
    used_prev = (inherit or swap) and prev is not None and any(vals.get(k) == v and k not in named for k, v in prev.objects().items())
    return Focus(kind=kind, inherited_from="previous" if used_prev else None, **vals)


def preload(focus: Focus, question: Any = None) -> list[str]:
    """The lookups to call first for ``focus``. round_report is preloaded only for a round, or for a
    run when ``question`` asks about marks, levels, success or why it fails; a why-it-fails or
    failure question about a run also reads round_diagnosis and failure_table. Runs of two rounds
    read the 60-rollout ladder and the rounds side by side; two rounds named read the rounds side
    by side. A dataset question that names no dataset searches the catalog."""
    if focus.kind == "dataset" and not focus.dataset:
        return ["catalog_search"]
    if focus.kind == "round" and not focus.round:
        if focus.compare_runs and focus.compare_rounds:
            return ["compare_runs_60", "rounds_side_by_side"]
        if len(focus.compare_rounds) > 1:
            return ["rounds_side_by_side"]
    if focus.kind == "run":
        q = str(question or "")
        why = bool(WHY_FAIL_RX.search(q))
        out = list(PRELOAD["run"])
        if why or MARKS_RX.search(q):
            out.append("round_report")
        if why:
            out += ["round_diagnosis", "failure_table"]  # why it fails: the diagnosis and the labels
        return out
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
