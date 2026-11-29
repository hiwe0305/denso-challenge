# ruff: noqa: E501  (issue texts, phrase lists and issue records stay on one line each)
"""Self-critique of a deep answer (design 29/11/2026 §6, §6.1): the checks the code runs on an
answer, and the parsers of the two short model calls around the draft.

Pure logic: no model, no tool, no file but the seed manifest (``known_runs``, ``objects_in``),
which says which runs exist and which are hidden.

- ``objects_in``: the runs, levels and seeds a text names.
- ``check_numbers``: a number put on the wrong object. A clause that names a run, a level or a
  seed gives a count (k/n), a decimal or a percent that no row of the objects its line names
  gives, while a row of another object of the same kind does (a row with ``run=X``, ``ep=X/...``,
  ``level=N``, ``scope=mức N`` or ``seed=S``, or a cell ``X=value``): "M: 50/60" when 50/60 is
  C_70's is caught here, though ``ground`` passes it. A number no row gives at all, a derived
  count such as 90 - 59 = 31, is ``ground``'s (unverified), never a wrong object.
- ``banned``: wording the answer never uses: "đạt k/n", "video cho thấy", a ranking across rounds
  with different scenes (an answer that names two rounds), a cause stated without a
  control run, and the tool rows' own names (a section such as LOSS_SUMMARY, key=value, None).
- ``band_sums``: the parts of a declared band add up to its total, and the answer gives the total.
- ``parse_understand`` / ``parse_issues``: tolerant JSON readers; malformed output gives None.
- ``plan_drops``: the answer without the lines that stayed wrong after the revise, never emptying
  a part or a table: such a line stays, its numbers unverified (a banned phrase is cut instead).
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from typing import Any

from .common import ManifestUnreadable, hidden_runs, seed_manifest, withheld_runs
from .numbers import _matches, numbers_any, readings

Issue = dict[str, Any]

LEVEL_RX = re.compile(r"\b(?:mức|level)\s+(\d+)(?![.,]?\d)", re.I)
SEED_RX = re.compile(r"(?<![\w.,])\d{7}(?![\w]|[.,]\d)")
# a round named by its number ("vòng 1", "round 2"): an id, not a figure of the object; never
# "vòng 62,95 CU" (a figure of the whole round)
ROUND_RX = re.compile(r"\b(?:vòng|round)\s+\d+(?![.,]?\d)", re.I)
# a count "k/n", the thousands grouped by a space or not ("100 000/100 000")
_SIDE = r"(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+(?:[.,]\d+)*)"
FRACTION_RX = re.compile(rf"(?<![\w.,\-/]){_SIDE}/{_SIDE}(?![\w\-/])")
# where a clause ends inside a line: ", " "; " ". " (never a decimal comma), a dash between spaces,
# or a word that starts the other side of a comparison
CLAUSE_RX = re.compile(r"[,;.!?…](?=\s)|\s[—–]\s|\s(?:còn|trong khi|so với|while|whereas|against|versus|vs\.?)\s", re.I)
# a negation before a ranking word in its clause: "không phải xếp hạng", "chưa có kiểm định thứ hạng"
NEGATION_RX = re.compile(r"(?<!\w)(?:không|chưa|chẳng|not|no|without|never|cannot|can't)(?!\w)", re.I)
_FENCE = re.compile(r"^\s*```")
_SEP = re.compile(r"^:?-{2,}:?$")

# ------------------------------------------------------------------ banned wording (§6.1)
# "đạt 47/60", "đạt được 47/60", "đạt ở 161/180", "| đạt tại 161/180 lượt" (a table cell too: this
# check only reports it, the stream's W1 rewrite in wording.py still leaves cells alone); never
# "chưa đạt 3/5" nor "đạt mốc 70 %"
COUNT_VERB_RX = re.compile(
    r"(?<!chưa)(?<!not)(?:^|[\s,])(?:đạt(?:\s+được)?|met)\s+(?:(?:ở|tại|at)\s+)?\**\s*\d+\s*/\s*\d", re.I
)
VIDEO_RX = re.compile(r"\bvideos?\s+(?:này\s+)?cho\s+thấy|\bthe\s+videos?\s+(?:clearly\s+)?shows?\b", re.I)
RANKING = ("vị trí cao nhất", "vẫn cao nhất", "giữ mức cao nhất", "cao nhất ở mọi ngưỡng", "đứng đầu", "dẫn đầu", "xếp hạng", "thứ hạng", "tốt nhất", "cao nhất trong",
           "ranks first", "ranked first", "the best", "highest of", "ranking")  # fmt: skip
CAUSATION = ("không phải do thiếu dữ liệu", "không phải lỗi do thiếu dữ liệu", "lỗi kỹ năng",
             "nguyên nhân là", "not a data problem", "a skill error", "is caused by")  # fmt: skip
# an order said to hold: "thứ tự trong bảng không đổi", "thứ tự ... giữ nguyên", "the order is unchanged"
_ORDER_RX = re.compile(
    r"(?<!\w)thứ tự(?!\w)[^.;!?\n]{0,60}?(?<!\w)(?:không đổi|giữ nguyên)(?!\w)"
    r"|(?<!\w)(?:the\s+)?order(?!\w)[^.;!?\n]{0,30}?(?<!\w)(?:unchanged|stays the same|remains the same)(?!\w)",
    re.I,
)
_RANK_RX = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(p) for p in RANKING) + r")(?!\w)", re.I)
_CAUSE_RX = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(p) for p in CAUSATION) + r")(?!\w)", re.I)
# a paired comparison on the same conditions (pair_comparisons): the control the rows can give
_CONTROL_RX = re.compile(r"^COMPARISON \|.*\bvariant=[^|]+\|.*\bbaseline=[^|\s]", re.M)

_TEXT = {
    "number": ("Số {nums} là số của {other}, không có trong dòng dữ liệu của {obj}.",
               "{nums} is {other}'s number, not in the tool rows of {obj}."),
    "number_fix": ("Ghi đúng số của {obj} theo dòng dữ liệu, hoặc bỏ số này.",
                   "Give {obj}'s own number from the rows, or leave the number out."),
    "count_verb": ("Chữ 'đạt' đứng trước số lượt.", "'met' stands before a count."),
    "count_verb_fix": ("Viết '<run>: k/n lượt thành công'.", "Write '<run>: k/n successes'."),
    "video": ("Trợ lý không xem video, nên không mô tả điều video cho thấy.",
              "The assistant does not watch videos, so it cannot say what a video shows."),
    "video_fix": ("Chỉ đưa số bộ chấm đo (khoảng cách, góc, lỗi, bước).",
                  "Give only what the scorer measured (distance, yaw, failure, step)."),
    "ranking": ("Xếp hạng giữa hai vòng khác cảnh, khác bộ chấm.",
                "A ranking across rounds with a different scene and scorer."),
    "ranking_fix": ("Đặt số cạnh nhau, không xếp hạng.", "Put the numbers side by side, with no ranking."),
    "causation": ("Kết luận nguyên nhân khi chưa có run đối chứng.",
                  "A cause stated without a control run."),
    "causation_fix": ("Nói đây là giả thuyết; cần run đối chứng trên cùng điều kiện.",
                      "Say it is a guess; it needs a control run on the same conditions."),
    "internal": ("Câu trả lời nêu tên nội bộ của dòng dữ liệu ({phrase}).",
                 "The answer names a tool row's internal name ({phrase})."),
    "internal_fix": ("Nói bằng lời dòng đó đo gì, không nêu tên dòng hay khoá.",
                     "Say in words what the row measures, never the row's section or key."),
    "band_parts": ("Các phần {parts} không cộng ra tổng {total} của '{label}'.",
                   "The parts {parts} do not add up to the total {total} of '{label}'."),
    "band_parts_fix": ("Kiểm lại dòng dữ liệu của '{label}'.", "Check the rows of '{label}'."),
    "band_line": ("'{label}' có tổng {total}, câu trả lời ghi {nums}.",
                  "'{label}' totals {total}; the answer gives {nums}."),
    "band_line_fix": ("Ghi tổng {total}.", "Give the total {total}."),
}  # fmt: skip


def _say(key: str, lang: str, **kw: Any) -> str:
    vi, en = _TEXT[key]
    return (vi if lang == "vi" else en).format(**kw)


# ------------------------------------------------------------------ objects
def known_runs() -> list[str]:
    """The run ids of the seed that may be named: never a hidden run (``withhold_runs``) nor a
    held one (``withhold_eval``, whose lines ``held_guard`` rewrites). Empty when the seed cannot
    be read."""
    try:
        m = seed_manifest()
        gone, held = hidden_runs(), withheld_runs()
    except ManifestUnreadable:
        return []
    out: list[str] = []
    for r in m.rounds:
        for x in r.runs:
            if not gone.run(x.id) and x.id not in held and x.id not in out:
                out.append(str(x.id))
    return out


def _shown(runs: Iterable[str], hide: Any = None) -> list[str]:
    """``runs`` without a hidden run; with no ``hide`` given, the seed says which (none is kept
    while it cannot)."""
    if hide is None:
        try:
            hide = hidden_runs()
        except ManifestUnreadable:
            return []
    return [r for r in dict.fromkeys(str(x) for x in runs if x) if not hide.run(r)]


def _run_rx(runs: Sequence[str]) -> re.Pattern[str] | None:
    if not runs:
        return None
    alt = "|".join(re.escape(r) for r in sorted(runs, key=len, reverse=True))
    return re.compile(rf"(?<![\w])(?:{alt})(?![\w])")


def objects_in(text: str, runs: Iterable[str], hide: Any = None) -> dict[str, list[str]]:
    """{"runs", "levels", "seeds"} that ``text`` names: run ids as whole words (case as written),
    "mức N" / "level N", and seven-digit seeds. A hidden run is never returned."""
    shown = _shown(runs, hide)
    rx = _run_rx(shown)
    s = str(text or "")
    found = list(dict.fromkeys(m.group(0) for m in rx.finditer(s))) if rx else []
    return {
        "runs": found,
        "levels": list(dict.fromkeys(m.group(1) for m in LEVEL_RX.finditer(s))),
        "seeds": list(dict.fromkeys(m.group(0) for m in SEED_RX.finditer(s))),
    }


def _label(kind: str, val: str, lang: str) -> str:
    if kind == "level":
        return ("mức " if lang == "vi" else "level ") + val
    return f"{kind} {val}"


# ------------------------------------------------------------------ number-to-object (§6.1)
def _cells(row: str) -> list[tuple[str, str]]:
    out = []
    for c in row.split("|")[1:]:
        if "=" in c:
            k, v = c.split("=", 1)
            out.append((k.strip(), v.strip()))
    return out


NO_OBJECT = ("", "")  # the key of the rows that give their numbers to no object


def attribute(evidence_rows: Iterable[str], runs: Sequence[str]) -> dict[tuple[str, str], list[str]]:
    """{(kind, id): texts} of the tool rows: the texts whose numbers belong to each object.

    A row with ``run=X`` or ``ep=X/...`` gives all its numbers to run X (``ep`` also to the level
    and seed its id names), ``level=N`` to level N, ``seed=S`` to seed S; a cell ``X=value`` gives
    its value to run X, with the cells of the row that name no run (the measure, its threshold);
    a cell whose value is a run (``variant=C_70``) gives that run the cells named after it
    (``variant_successes``) and the cells of no role (``n``, ``diff_pts``); in a row with none of
    these, a text value that names exactly one run gives its numbers to it.
    The rows that give their numbers to no object are under ``NO_OBJECT``."""
    known = set(runs)
    rx = _run_rx(list(known))
    out: dict[tuple[str, str], list[str]] = {}

    def add(key: tuple[str, str], text: str) -> None:
        out.setdefault(key, []).append(text)

    for ev in evidence_rows:
        for row in str(ev or "").splitlines():
            if "|" not in row or "=" not in row:
                continue
            cells = _cells(row)
            whole: list[tuple[str, str]] = []
            for k, v in cells:
                if k == "run" and v in known:
                    whole.append(("run", v))
                elif k in ("ep", "episode") and "/" in v:
                    head = v.split("/", 1)[0].strip()
                    if head in known:
                        whole.append(("run", head))
                    if m := re.search(r"/l(\d+)\b|-l(\d+)\b", v):
                        whole.append(("level", m.group(1) or m.group(2)))
                    if m := re.search(r"(?<!\d)s?(\d{7})(?!\d)", v):
                        whole.append(("seed", m.group(1)))
                elif k == "level" and (m := re.search(r"\d+", v)):
                    whole.append(("level", m.group(0)))
                elif k == "scope" and (m := LEVEL_RX.search(v)):  # "FAILURES | run=M | scope=mức 2"
                    whole.append(("level", m.group(1)))
                elif k == "seed" and (m := re.search(r"\d{7}", v)):
                    whole.append(("seed", m.group(0)))
            for key in dict.fromkeys(whole):
                add(key, row)
            # a run in a role ("COMPARISON | variant=C_70 | baseline=C_ALL | variant_successes=10 |
            # baseline_successes=5 | n=60 | diff_pts=+8,3"): its own cells, and the shared ones
            roles = {k: v for k, v in cells if k not in ("run", "ep", "episode") and v in known}
            if not whole and roles:
                own = {k: [f"{c}={x}" for c, x in cells if c.startswith(k + "_")] for k in roles}
                common = [f"{c}={x}" for c, x in cells if c not in roles and not any(c.startswith(k + "_") for k in roles)]
                for k, r in roles.items():
                    add(("run", r), " | ".join(own[k] + common))
            if not whole and not roles:  # a text value that names one run (a NOTE the answer copies) is that run's
                for k, v in cells:
                    named = set(rx.findall(v)) if rx and k not in known else set()
                    if len(named) == 1:
                        add(("run", named.pop()), v)
            run_cells = [(k, v) for k, v in cells if k in known]
            if run_cells:
                shared = " | ".join(f"{k}={v}" for k, v in cells if k not in known)
                for k, v in run_cells:
                    add(("run", k), v + " | " + shared)
            if not whole and not run_cells and not roles:  # a row of no object: the dataset card, the train log
                add(NO_OBJECT, row)
    return out


def _values(texts: Iterable[str]) -> list[tuple[float, bool]]:
    """(value, is_percent) of every reading of every number in ``texts``."""
    return [(v, pct) for t in texts for tok in numbers_any(t) for v, pct, _ in readings(tok)]


def _backed(token: str, values: list[tuple[float, bool]]) -> bool:
    """``token`` is one of ``values``; a share ("mark=50 %") never backs a count ("50/60")."""
    for written, pct, dec in readings(token):
        cands = [(written, dec)] + ([(written / 100.0, dec + 2)] if pct else [])
        if any(_matches(w, d, v) for v, vpct in values if pct or not vpct for w, d in cands):
            return True
    return False


def _clean(text: str, rx: re.Pattern[str] | None) -> str:
    """The text without the objects' own ids: run ids, "mức N", seeds and "vòng N"."""
    s = rx.sub(" ", text) if rx else text
    s = LEVEL_RX.sub(" ", s)
    s = ROUND_RX.sub(" ", s)
    return SEED_RX.sub(" ", s)




def _table_cells(line: str) -> list[str]:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") else inner
    return inner.split("|")


Obj = tuple[str, str]


def _objs(d: dict[str, list[str]]) -> list[Obj]:
    return ([("run", r) for r in d["runs"]] + [("level", x) for x in d["levels"]]
            + [("seed", x) for x in d["seeds"]])  # fmt: skip


def _clauses(line: str) -> list[str]:
    """The clauses of a line: "M có 47/60, trong khi C_70 có 10/60" is two."""
    out, last = [], 0
    for m in CLAUSE_RX.finditer(line):
        out.append(line[last : m.start()])
        last = m.end()
    out.append(line[last:])
    return [c for c in out if c.strip()]


def _units(answer: str, runs: Sequence[str]) -> Iterator[tuple[str, str, list[Obj], list[Obj]]]:
    """(line, text, objects, named) for each part of the answer that is checked: a clause of a line
    with the objects it names, and every object of its line; or a table cell with the objects of
    its row and of its column header (both). Code blocks (```chart) are skipped: ``ground`` reads
    their values."""
    fence = False
    header: list[list[Obj]] | None = None
    for line in answer.split("\n"):
        if _FENCE.match(line):
            fence, header = not fence, None
            continue
        if fence:
            continue
        row_objs = _objs(objects_in(line, runs, _NONE))
        if not line.strip().startswith("|"):
            header = None
            for c in _clauses(line):
                yield line, c, _objs(objects_in(c, runs, _NONE)), row_objs
            continue
        cells = _table_cells(line)
        if all(_SEP.match(c.strip()) for c in cells if c.strip()):
            continue
        if header is None:  # the header row: checked as a line; its cells name the columns
            header = [_objs(objects_in(c, runs, _NONE)) for c in cells]
            yield line, line, row_objs, row_objs
            continue
        for j, c in enumerate(cells):
            col = header[j] if j < len(header) else []
            objs = list(dict.fromkeys(row_objs + col))
            yield line, c, objs, objs


class _NoHide:
    """Runs already filtered: nothing more is hidden."""

    @staticmethod
    def run(_: Any) -> bool:
        return False


_NONE = _NoHide()


def _candidates(text: str) -> list[tuple[str, str | None]]:
    """(number, denominator) of a clause that can name an object: the k of each count "k/n" (with
    its n), and each decimal or percent. A plain integer ("3", "21 giờ", "1 037") is left out:
    small integers sit in the rows of every object, so they never tell a wrong one."""
    out: list[tuple[str, str | None]] = []
    for m in FRACTION_RX.finditer(text):
        out.append((m.group(1), m.group(2)))
    rest = FRACTION_RX.sub(" ", text)
    for tok in numbers_any(rest):
        r = readings(tok)
        if r and any(pct or dec > 0 for _, pct, dec in r):
            out.append((tok, None))
    return out


def _count_in(text: str, k: str, n: str) -> bool:
    """``text`` gives the count k/n: as a fraction ("10/60"), or as two cells whose whole value is
    a number ("successes=10 | n=60"). A number inside a longer value ("Nới ≤ 10 cm") is no part
    of a count, and a count is exact: "yaw_p90_deg=9,61" is no 10."""

    def ints(tok: str) -> set[float]:
        return {v for v, pct, dec in readings(tok) if not pct and dec == 0}

    want_k, want_n = ints(k), ints(n)
    for m in FRACTION_RX.finditer(text):
        if ints(m.group(1)) & want_k and ints(m.group(2)) & want_n:
            return True
    whole: set[float] = set()
    for part in text.split("|"):
        v = part.split("=", 1)[1] if "=" in part else part
        toks = numbers_any(v)
        if len(toks) == 1 and toks[0].strip() == v.strip():
            whole |= ints(toks[0])
    return bool(whole & want_k and whole & want_n)


def _in_one(texts: Iterable[str], tok: str, den: str | None) -> bool:
    """One text gives ``tok``; for a count, gives k/n (``_count_in``)."""
    for t in texts:
        if _count_in(t, tok, den) if den is not None else _backed(tok, _values([t])):
            return True
    return False


def check_numbers(answer: str, evidence_rows: Iterable[str], runs: Iterable[str], *, lang: str = "vi",
                  hide: Any = None) -> list[Issue]:  # fmt: skip
    """One issue per number put on the wrong object: in a clause (or table cell) that names a run,
    a level or a seed, a count k/n, a decimal or a percent that

    - no row of an object its line names gives (for a cell: its row and column; for a count, k and
      n in one row),
    - no row of no object gives (the dataset card, the train log: rows not keyed to a run),
    - and a row of another object of the same kind, which the line does not name, does give
      (for a count, k and n in one row).

    A number no row gives is left to ``ground`` (unverified): a count derived from the rows
    (90 - 59 = 31 failures) is no wrong object. The objects' own ids (run ids, "mức N", seeds,
    "vòng N") are not numbers here."""
    shown = _shown(runs, hide)
    rows = [str(e) for e in evidence_rows if e]
    if not rows or not answer:
        return []
    texts = attribute(rows, shown)
    free = texts.get(NO_OBJECT, [])
    rx = _run_rx(shown)
    issues: list[Issue] = []
    seen: set[tuple[str, str]] = set()
    for line, text, objs, named in _units(answer, shown):
        if not objs:
            continue
        kinds = {k for k, _ in objs}
        others = [o for o in texts if o != NO_OBJECT and o[0] in kinds and o not in named]
        for tok, den in _candidates(_clean(text, rx)):
            if (line, tok) in seen:
                continue
            if any(_in_one(texts.get(o, []), tok, den) for o in named) or _in_one(free, tok, den):
                continue
            owner = next((o for o in others if _in_one(texts[o], tok, den)), None)
            if owner is None:
                continue
            seen.add((line, tok))
            obj = ", ".join(_label(k, v, lang) for k, v in objs)
            other = _label(owner[0], owner[1], lang)
            issues.append({"check": "number_object", "line": line, "number": tok, "object": obj, "other": other,
                           "claim": line.strip()[:200], "problem": _say("number", lang, nums=tok, obj=obj, other=other),
                           "fix": _say("number_fix", lang, obj=obj), "source": "code"})  # fmt: skip
    return issues


# ------------------------------------------------------------------ banned wording
def two_rounds(evidence_rows: Iterable[str]) -> bool:
    """The evidence holds runs of two rounds: a COMPARE60 row, rows of two ``round=`` values, or
    one row listing two ``rounds=``."""
    seen: set[str] = set()
    for ev in evidence_rows:
        for row in str(ev or "").splitlines():
            if row.startswith("COMPARE60 |") and "missing=" not in row:
                return True
            for k, v in _cells(row):
                if k == "round" and v:
                    seen.add(v)
                elif k == "rounds" and len({x.strip() for x in v.split(",") if x.strip()}) > 1:
                    return True
    return len(seen) > 1


def has_control(evidence_rows: Iterable[str]) -> bool:
    """The evidence holds a control run: a paired comparison of pair_comparisons (COMPARISON row
    with a variant and its baseline on the same conditions)."""
    return any(_CONTROL_RX.search(str(ev or "")) for ev in evidence_rows)


def _ranking(line: str) -> re.Match[str] | None:
    """The first ranking word of ``line`` that no negation before it in its clause takes back:
    "M vẫn đứng đầu" and "thứ hạng không đổi" rank; "không phải xếp hạng" and "chưa có kiểm định
    thứ hạng" do not."""
    for m in sorted([*_RANK_RX.finditer(line), *_ORDER_RX.finditer(line)], key=lambda x: x.start()):
        head = line[: m.start()]
        cut = max((x.end() for x in CLAUSE_RX.finditer(head)), default=0)
        if not NEGATION_RX.search(head[cut:]):
            return m
    return None


def run_rounds() -> tuple[dict[str, str], dict[str, str]]:
    """({run: its round id}, {round number as written: round id}) of the seed, hidden and held runs
    left out; both empty when the seed cannot be read."""
    try:
        m = seed_manifest()
        gone, held = hidden_runs(), withheld_runs()
    except ManifestUnreadable:
        return {}, {}
    runs = {str(x.id): str(r.id) for r in m.rounds for x in r.runs if not gone.run(x.id) and x.id not in held}
    return runs, {str(r.number): str(r.id) for r in m.rounds}


_ROUND_NO_RX = re.compile(r"\b(?:vòng|round)\s+(\d+)(?![.,]?\d)", re.I)
# a line that keeps itself to one round: "Trong nhóm vòng 1, C_70 …", "trong các run của vòng 1",
# "giữa các run tray-r1", "within round 1", "among the round-1 runs"
_SCOPE_RX = re.compile(
    r"(?<!\w)(?:trong|giữa)\s+(?:nhóm\s+)?(?:(?:các\s+)?run\s+(?:của\s+)?)?(?:vòng\s+(\d+)(?![.,]?\d)|([a-z][\w-]*-r\d+))"
    r"|(?<!\w)(?:within|among)\s+(?:the\s+)?(?:runs\s+of\s+)?round[\s-]+(\d+)",
    re.I,
)


def _one_round(line: str, runs: dict[str, str], numbers: dict[str, str]) -> bool:
    """The line keeps its ranking to one round: it says so ("trong nhóm vòng 1") and every run it
    names belongs to that round."""
    m = _SCOPE_RX.search(line)
    if m is None:
        return False
    rid = numbers.get(m.group(1) or m.group(3) or "") or (m.group(2) if m.group(2) in runs.values() else None)
    if rid is None:
        return False
    named = objects_in(line, list(runs), _NONE)["runs"]
    return all(runs.get(r) == rid for r in named)


_SENT_RX = re.compile(r"[.!?…]+\s+")
_ABBR_RX = re.compile(r"(?<!\w)(?:vs|v\.v|e\.g|i\.e|etc|cf)$", re.I)


def _sentences(text: str) -> list[str]:
    """The sentences of a text, each with its end mark and the space after it (joined back they
    give the text): a sentence ends at ".", "!", "?" or "…" before a space and a capital, a digit,
    "**" or a quote, never after "vs" or "v.v"."""
    out, last = [], 0
    for m in _SENT_RX.finditer(text):
        nxt = text[m.end() : m.end() + 1]
        if not (nxt.isupper() or nxt.isdigit() or nxt in "*\"“([") or _ABBR_RX.search(text[last : m.start()]):
            continue
        out.append(text[last : m.end()])
        last = m.end()
    out.append(text[last:])
    return [s for s in out if s]


def _parts(line: str) -> tuple[str, str, str]:
    """(head, space, text) of a line: a bold heading ("**Kết luận:**"), a bullet or a list number,
    the space after it, and the text that follows."""
    m = _LABEL_RX.match(line) or re.match(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?", line)
    head, body = line[: m.end()], line[m.end() :]  # type: ignore[union-attr]
    text = body.lstrip()
    return head, body[: len(body) - len(text)], text


def _rank_sentences(line: str, runs: dict[str, str], numbers: dict[str, str]) -> list[tuple[str, re.Match[str]]]:
    """(sentence, ranking word) for each sentence of a line that ranks across rounds: it holds a
    ranking word and does not keep itself to one round ("Trong nhóm run vòng 1, thứ tự giữ nguyên:
    C_70 cao nhất, rồi B_70 …" ranks inside round 1 though the sentence before it names M)."""
    if _one_round(line, runs, numbers):
        return []
    out = []
    for s in _sentences(_parts(line)[2]):
        m = _ranking(s)
        if m is not None and not _one_round(s, runs, numbers):
            out.append((s, m))
    return out


def _rounds_named(text: str, runs: dict[str, str], numbers: dict[str, str]) -> set[str]:
    """The rounds a text touches: those of the runs it names, the round ids it writes, and
    "vòng N" / "round N"."""
    out = {runs[r] for r in objects_in(text, list(runs), _NONE)["runs"] if r in runs}
    out |= {rid for rid in numbers.values() if re.search(rf"(?<![\w-]){re.escape(rid)}(?![\w-])", text)}
    out |= {numbers[m.group(1)] for m in _ROUND_NO_RX.finditer(text) if m.group(1) in numbers}
    return out


# the tool rows' own names, which an answer never writes: a key=value (never a one-letter one such
# as "n=60", never inside a link) and None
_KV_RX = re.compile(r"(?<![\w/?&#=.\-])[a-z][a-z0-9_]+=(?:None\b|[^\s|,;)]+)|=\s?None\b|\bNone\b")
_LINKS_RX = re.compile(r"\]\([^)]*\)|(?:https?://|#/|/evalmedia/)\S+")
_SECTION_RX = re.compile(r"[A-Z][A-Z0-9_]{2,}")
# who answers is the console's assistant: the model, its vendor and the gateway are never named
# (decision Q3, 28/11/2026); a doc name ("CLAUDE.md") and a path are not names
MODEL_RX = re.compile(
    r"(?<![\w/-])(?:"
    r"(?:claude|anthropic|opus|sonnet|haiku|fable|nemotron|qwen|gemini|chatgpt|openai)"
    r"(?:[\s-]+(?:code|\d+(?:\.\d+)*[a-z]?|super|nano|ultra|pro|flash|vl|instruct|coder|mini|max|plus)(?![\w-]))*"
    r"|gpt(?:-?[a-z0-9]+(?:\.\d+)*)*|sypham\w*(?:/[\w.-]+)?|ckey(?:\.vn)?(?:\s+gateway)?|(?:api\.)?xah(?:\.io)?"
    r")(?![\w-])(?!\.(?:md|py|json|ya?ml|txt)\b)",
    re.I,
)


_STEMS = ("claude", "anthropic", "opus", "sonnet", "haiku", "fable", "nemotron", "qwen", "gemini", "chatgpt", "openai",
          "gpt", "sypham", "ckey", "xah")  # fmt: skip


def _stem(name: str) -> str:
    """The name token a name is matched on: "Nemotron 3.5 Super" and "nemotron" are one."""
    n = re.sub(r"^api\.", "", name.lower())
    return next((s for s in _STEMS if n.startswith(s)), n)


def model_names(text: str, data: Collection[str] = ()) -> list[str]:
    """The model, vendor and gateway names a text writes, never in a link's target. A name whose
    token is in ``data`` (``name_stems`` of the turn's tool rows) is the console's data, not who
    answers: Agent QA runs ``fw agentqa run --model nemotron``."""
    s = _LINKS_RX.sub(" ", str(text or ""))
    found = dict.fromkeys(m.group(0).strip() for m in MODEL_RX.finditer(s))
    return [n for n in found if _stem(n) not in data]


def name_stems(rows: Iterable[str]) -> set[str]:
    """The name tokens the tool rows write: the answer may quote them."""
    return {_stem(n) for r in rows for n in model_names(str(r or ""))}


def name_tail(text: str) -> int:
    """How many characters at the end of a text still being written may yet be or become a name:
    its last word, when it holds a name or starts one ("Cla", "Nemo", "CLAUDE" before ".md")."""
    w = re.search(r"[^\s(\[\"'“*_`]*$", str(text or ""))
    word = w.group(0).lower() if w else ""
    last = re.split(r"[./-]", word)[-1]
    if any(s in word for s in _STEMS) or (last.isalpha() and any(s.startswith(last) for s in _STEMS)):
        return len(word)
    return 0


def unnamed(text: str, data: Collection[str] = ()) -> str:
    """The text with each model, vendor or gateway name written as "…" (what the trace shows),
    but for one the tool rows write."""
    return MODEL_RX.sub(lambda m: m.group(0) if _stem(m.group(0)) in data else "…", str(text or ""))


def sections(evidence_rows: Iterable[str]) -> set[str]:
    """The section names of the tool rows: the UPPER_CASE token before the first " |" of a row."""
    out: set[str] = set()
    for ev in evidence_rows:
        for row in str(ev or "").splitlines():
            head = row.split(" |", 1)[0].strip() if " |" in row else ""
            if _SECTION_RX.fullmatch(head):
                out.add(head)
    return out


def _internal(line: str, names: set[str], data: Collection[str] = ()) -> list[str]:
    """The internal names a line writes: section names of the rows, key=value, None, and a
    model, vendor or gateway name (Q3). Links and code blocks are not read."""
    text = _LINKS_RX.sub(" ", line)
    found = [m.group(0) for m in _KV_RX.finditer(text)]
    found += [m.group(0) for m in re.finditer(r"(?<![\w-])[A-Z][A-Z0-9_]{2,}(?![\w-])", text) if m.group(0) in names]
    found += model_names(line, data)
    return list(dict.fromkeys(x.strip() for x in found if x.strip()))


def banned(answer: str, evidence_rows: Iterable[str], *, lang: str = "vi") -> list[Issue]:
    """One issue per line with wording the answer never uses (§6.1), and one more per line that
    writes the rows' own names.

    A ranking word counts only in an answer that names two rounds: runs of two rounds, or a run
    and a round it does not belong to, anywhere in the answer (R2 names C_ALL ... M, so its
    conclusion "M ... tỉ lệ cao nhất trong bảng" ranks across rounds though its part names only M).
    Ranking the rollouts of one run ("lượt tệ nhất" of M) is the question itself."""
    rows = [str(e) for e in evidence_rows if e]
    control = has_control(rows)
    names = sections(rows)
    stems = name_stems(rows)  # a model the rows name is data the answer may quote
    lines = str(answer or "").split("\n")
    runs, numbers = run_rounds()
    touched: set[str] = set()
    for ln in lines:
        touched |= _rounds_named(ln, runs, numbers)
    out: list[Issue] = []
    fence = False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fence = not fence
            continue
        if fence:
            continue
        kind, m = None, None
        rank = _rank_sentences(line, runs, numbers) if len(touched) > 1 else []
        if m := COUNT_VERB_RX.search(line):
            kind = "count_verb"
        elif m := VIDEO_RX.search(line):
            kind = "video"
        elif rank:
            kind, m = "ranking", rank[0][1]
        elif not control and (m := _CAUSE_RX.search(line)):
            kind = "causation"
        if kind and m:
            it: Issue = {"check": "banned", "kind": kind, "line": line, "phrase": m.group(0).strip(" ,"),
                         "claim": line.strip()[:200], "problem": _say(kind, lang), "fix": _say(kind + "_fix", lang),
                         "source": "code"}  # fmt: skip
            if kind == "ranking":  # only these sentences rank across rounds; the cut keeps the others
                it["sentences"] = [s for s, _ in rank]
            out.append(it)
        if found := _internal(line, names, stems):
            out.append({"check": "banned", "kind": "internal", "line": line, "phrase": found[0], "phrases": found,
                        "claim": line.strip()[:200], "problem": _say("internal", lang, phrase=", ".join(found)),
                        "fix": _say("internal_fix", lang), "source": "code"})  # fmt: skip
    return out


# ------------------------------------------------------------------ band sums (hook)
def _ints(text: str) -> list[float]:
    return [r[0] for t in numbers_any(text) for r in readings(t)[:1]]


def band_sums(answer: str, declared: Iterable[Any], *, lang: str = "vi") -> list[Issue]:
    """Declared bands ({"label", "total", "parts"}, from a tool result's ``band_sums``): a band
    whose parts do not add up to its total, and an answer line that names the label with a number
    that is neither the total nor one of its parts."""
    out: list[Issue] = []
    lines = str(answer or "").split("\n")
    for b in declared or []:
        if not isinstance(b, dict) or not str(b.get("label") or "").strip():
            continue
        label = str(b["label"]).strip()
        try:
            total = float(b.get("total"))  # type: ignore[arg-type]
            parts = [float(x) for x in b.get("parts") or []]
        except (TypeError, ValueError):
            continue
        if parts and abs(sum(parts) - total) > 1e-9:
            ps = " + ".join(f"{p:g}" for p in parts)
            out.append({"check": "band_sums", "line": label, "claim": label,
                        "problem": _say("band_parts", lang, parts=ps, total=f"{total:g}", label=label),
                        "fix": _say("band_parts_fix", lang, label=label), "source": "code"})  # fmt: skip
        ok = {total, *parts}
        for line in lines:
            if label.lower() not in line.lower():
                continue
            bad = [v for v in _ints(_clean(line, None)) if not any(abs(v - x) < 1e-9 for x in ok)]
            if bad:
                nums = ", ".join(f"{v:g}" for v in bad)
                out.append({"check": "band_sums", "line": line, "claim": line.strip()[:200],
                            "problem": _say("band_line", lang, label=label, total=f"{total:g}", nums=nums),
                            "fix": _say("band_line_fix", lang, total=f"{total:g}"), "source": "code"})  # fmt: skip
    return out


# ------------------------------------------------------------------ model output
def _first_json(text: Any) -> Any:
    """The first ``{...}`` block of ``text`` that parses as JSON, else None."""
    s = str(text or "")
    dec = json.JSONDecoder()
    i = s.find("{")
    while i != -1:
        try:
            obj, _ = dec.raw_decode(s, i)
            return obj
        except ValueError:
            i = s.find("{", i + 1)
    return None


def _strs(v: Any, limit: int = 6, size: int = 200) -> list[str]:
    if isinstance(v, (str, int, float)) and not isinstance(v, bool):
        v = [v]
    if not isinstance(v, list):
        return []
    out = [str(x).strip()[:size] for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)]
    return [x for x in out if x][:limit]


_OBJ_KEYS = {"runs": ("runs", "run"), "levels": ("levels", "level"), "seeds": ("seeds", "seed"),
             "rounds": ("rounds", "round")}  # fmt: skip


def parse_understand(text: Any) -> dict[str, Any] | None:
    """{question, sub_questions, objects: {runs, levels, seeds, rounds}, data_needed} from the
    understand call; None when it gave no such JSON object."""
    d = _first_json(text)
    if not isinstance(d, dict) or not any(k in d for k in ("question", "sub_questions", "objects", "data_needed")):
        return None
    obj = d.get("objects")
    raw: dict[str, Any] = obj if isinstance(obj, dict) else {}
    objects = {k: next((_strs(raw[a], 8, 40) for a in alts if a in raw), []) for k, alts in _OBJ_KEYS.items()}
    q = d.get("question")
    return {
        "question": str(q).strip()[:400] if isinstance(q, (str, int, float)) else "",
        "sub_questions": _strs(d.get("sub_questions")),
        "objects": objects,
        "data_needed": _strs(d.get("data_needed")),
    }


def parse_issues(text: Any) -> list[Issue] | None:
    """[{q, claim, problem, fix, source: "review"}] from the reviewer's
    ``{"issues": [{"q": 1-6, "claim", "problem", "fix"}]}``; None when it gave no such object."""
    d = _first_json(text)
    if not isinstance(d, dict) or not isinstance(d.get("issues"), list):
        return None
    out: list[Issue] = []
    for it in d["issues"]:
        if not isinstance(it, dict):
            continue
        claim, problem, fix = (str(it.get(k) or "").strip()[:300] for k in ("claim", "problem", "fix"))
        if not (claim or problem):
            continue
        try:
            q: int | None = int(it.get("q"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            q = None
        out.append({"q": q if q is not None and 1 <= q <= 6 else None, "claim": claim, "problem": problem,
                    "fix": fix, "source": "review"})  # fmt: skip
    return out


# ------------------------------------------------------------------ dropping lines
_HEADING_RX = re.compile(r"^\s*(?:#{1,6}\s+\S|\*\*[^*\n]+\*\*\s*:?\s*$)")  # a heading alone on its line
_LABEL_RX = re.compile(r"^\s*(?:[-*]\s+)?\*\*[^*\n]+\*\*\s*:?")  # "**Kết luận:** text": heading and text
_BANNED_KINDS = ("ranking", "causation", "video")


def _layout(lines: list[str]) -> tuple[list[int], list[int], list[int]]:
    """For each line: its part (a new one at each heading or bold label), its table (-1 for none),
    and whether it is text of the part (1) or not (0: blank, a heading alone, a table header or
    separator row)."""
    part, table, body = [], [], []
    p, t, in_table, header_done, fence = 0, -1, False, False, False
    for ln in lines:
        s = ln.strip()
        if _FENCE.match(ln):
            fence = not fence
        is_row = s.startswith("|") and not fence
        if not is_row:
            in_table = False
        if _HEADING_RX.match(ln) or (_LABEL_RX.match(ln) and not is_row):
            p += 1
        if is_row and not in_table:
            in_table, header_done, t = True, False, t + 1
        part.append(p)
        table.append(t if is_row else -1)
        if not s or _HEADING_RX.match(ln):
            body.append(0)
        elif is_row:
            sep = all(_SEP.match(c.strip()) for c in _table_cells(ln) if c.strip())
            body.append(0 if sep or not header_done else 1)
            header_done = True
        else:
            body.append(1)
    return part, table, body


# what a kept text never ends on: a separator, a connective, or a subordinator left as a whole
# piece ("…; khi"), never one that ends an ordinary word ("lý do", "tự do", "đôi khi", "such as")
_DANGLING_RX = re.compile(r"(?:\s(?:còn|trong khi|so với|while|whereas|against|versus|vs\.?)|[,;:—–])\s*$"
                          r"|(?:^|[,;:—–]\s*)(?:khi|nếu|vì|do|sau khi|mỗi khi|rồi|when|if|as|since|after)\s*$", re.I)  # fmt: skip
# a leading subordinate phrase: a kept piece that opens with one and is followed by a cut clause
# hangs ("…; khi nới ngưỡng, <gone>." leaves "…; khi nới ngưỡng."), unless it has its own main
# clause ("Khi nới ngưỡng thì M …")
_SUBORD_RX = re.compile(r"^(?:khi|nếu|vì|do|sau khi|trong khi|mỗi khi|còn|rồi|when|if|as|while|since|after)(?!\w)", re.I)


_LEADING_RX = re.compile(r"^(?:nhưng|và|còn|song|but|and|yet)\s+", re.I)
# what is left after a cut that reads as a fragment: it opens with a connective ("…, rồi B_70")
# or is a bare list of run ids ("B_ALL, C_ALL")
_CONNECTIVE_RX = re.compile(r"^\s*(?:rồi|và|còn|sau đó|tiếp theo|then|and|followed by)(?!\w)", re.I)
_BARE_IDS_RX = re.compile(r"^[\s,;:]*[A-Z][A-Z0-9_]*(?:(?:\s*[,;/]\s*|\s+(?:và|rồi|and|then)\s+)[A-Z][A-Z0-9_]*)*[\s.!?…]*$")


def _fragment(rest: str) -> bool:
    return bool(_CONNECTIVE_RX.match(rest) or _BARE_IDS_RX.match(rest))


def _drop_clauses(text: str, has: Any) -> tuple[str, bool]:
    """(``text`` without its clauses (``CLAUSE_RX``) for which ``has`` is true, whether what is
    left is a fragment). The other clauses and their separators stay: "Từ các dòng LOSS, VAL_LOSS
    được trích, run M giảm mạnh." gives "run M giảm mạnh.". A fragment is a run of kept clauses
    after a cut one that opens with a connective or is a bare list of run ids: "Trong nhóm vòng 1,
    <gone>: C_70 cao nhất, rồi B_70, B_ALL, C_ALL." leaves "…, rồi B_70, B_ALL, C_ALL"."""
    pieces, last = [], 0
    for m in CLAUSE_RX.finditer(text):
        pieces.append((text[last : m.start()], m.group(0)))
        last = m.end()
    pieces.append((text[last:], ""))
    gone = [bool(has(seg)) for seg, _ in pieces]
    for i in range(len(pieces) - 2, -1, -1):  # right to left: "Khi A, nếu B, <gone>" loses both
        lead = _LEADING_RX.sub("", pieces[i][0].strip())
        if not gone[i] and gone[i + 1] and _SUBORD_RX.match(lead) and not re.search(r"\sthì\s", lead):
            gone[i] = True
    frag, i = False, 0
    while i < len(pieces):
        if not gone[i]:
            i += 1
            continue
        j = i
        while j < len(pieces) and gone[j]:
            j += 1
        k = j
        while k < len(pieces) and not gone[k]:
            k += 1
        rest = "".join(seg + sep for seg, sep in pieces[j:k])
        if i == 0:  # the first clause went: its "nhưng" / "và" goes with it (below)
            rest = _LEADING_RX.sub("", rest.lstrip())
        frag = frag or (j < len(pieces) and bool(rest.strip()) and _fragment(rest))
        i = k
    out: list[list[str]] = []
    for (seg, sep), g in zip(pieces, gone):
        if not g:
            out.append([seg, sep])
        elif out and sep.strip() and sep.strip()[0] in ".;!?…":  # "…**, <gone>; nhưng" gives "…**; nhưng"
            out[-1][1] = sep
    kept = "".join(seg + sep for seg, sep in out).strip()
    if out and gone[0]:  # the first clause went: no "nhưng ..." / "but ..." left in front
        kept = _LEADING_RX.sub("", kept)
        kept = kept[:1].upper() + kept[1:]
    while _DANGLING_RX.search(kept):
        kept = _DANGLING_RX.sub("", kept).rstrip()
    end = text.rstrip()[-1:] if text.rstrip()[-1:] in ".!?…" else ""
    if kept and end and not kept.endswith(end):
        kept += end
    return kept, frag or (any(gone) and bool(kept) and bool(_BARE_IDS_RX.match(kept)))


def _cut_text(text: str, sentence_hit: Any, clause_hit: Any, *, whole: bool) -> str | None:
    """``text`` without what ``sentence_hit`` / ``clause_hit`` find, never leaving a fragment; None
    when no clean cut is left. With ``whole``, a flagged sentence goes whole when the text has
    other sentences; a lone sentence (or, without ``whole``, any flagged one) loses its flagged
    clauses, and goes whole instead when that leaves a fragment and other text is left."""
    sents = _sentences(text)
    hits = [bool(sentence_hit(s)) for s in sents]
    if not any(hits):
        return text
    kept: list[str | None] = []
    for s, hit in zip(sents, hits):
        if not hit:
            kept.append(s)
        elif whole and len(sents) > 1:
            kept.append(None)
        else:
            kept.append(_cut_units(s, clause_hit))
    out = "".join(x for x in kept if x is not None).strip()
    return out if re.search(r"\w", out) else None


def _cut_units(s: str, has: Any) -> str | None:
    """A flagged sentence without its banned wording, None when no clean cut is left. A ";" ends a
    unit as a sentence end does: each unit loses its flagged clauses, and goes whole, with its
    "; ", when that leaves a fragment, a hanging lead or nothing and another unit is left. "…với
    vòng 1; khi nới ngưỡng, M vẫn giữ vị trí cao nhất …." gives "…với vòng 1."."""
    space = s[len(s.rstrip()) :]
    body = s.rstrip()
    end = body[-1] if body[-1:] in ".!?…" else ""
    units = re.split(r";\s+", body)  # the last keeps the end mark: a phrase may hold it ("exit_code=0.")
    if len(units) == 1:
        rest, frag = _drop_clauses(s, has)
        return None if frag or not re.search(r"\w", rest) else rest + space
    out: list[str] = []
    dropped = False
    for k, u in enumerate(units):
        last = k == len(units) - 1
        if not any(has(c) for c in _clauses(u)):
            if dropped and out and _fragment(u):  # "A; <gone>; rồi B_70, B_ALL"
                return None
            if dropped and not out:  # the first unit went: no "nhưng ..." left in front
                u = _LEADING_RX.sub("", u.lstrip())
                u = u[:1].upper() + u[1:]
            out.append(u[: len(u) - len(end)] if last and end and u.endswith(end) else u)
            continue
        rest, frag = _drop_clauses(u, has)
        rest = rest.rstrip(".!?…") if last else rest
        if frag or not re.search(r"\w", rest):
            dropped = True
            continue
        if out and u[:1].islower():  # a later unit keeps its small letter after "; "
            rest = rest[:1].lower() + rest[1:]
        out.append(rest)
    text = "; ".join(out)
    while _DANGLING_RX.search(text):
        text = _DANGLING_RX.sub("", text).rstrip()
    return text + end + space if re.search(r"\w", text) else None


def _kind_hit(kinds: set[str], sentences: Iterable[str] = ()) -> tuple[Any, Any]:
    """(whether a sentence, whether a clause holds one of the banned ``kinds``). A ranking word
    after a negation is none; with the ``sentences`` banned() flagged, a ranking counts only in
    those (a sentence kept to one round stays)."""
    flagged = set(sentences)

    def other(x: str) -> bool:
        return ("causation" in kinds and bool(_CAUSE_RX.search(x))) or ("video" in kinds and bool(VIDEO_RX.search(x)))

    def clause(x: str) -> bool:
        return ("ranking" in kinds and _ranking(x) is not None) or other(x)

    def sentence(x: str) -> bool:
        if not flagged:
            return clause(x)
        return ("ranking" in kinds and x in flagged) or other(x)

    return sentence, clause


def _cut_line(line: str, its: list[Issue], kinds: set[str]) -> str:
    """``line`` (not a table row) without its banned wording (``_cut_text`` with whole sentences);
    a bold heading and a bullet stay. Empty when no clean cut is left."""
    flagged = [str(s) for x in its if x.get("kind") == "ranking" for s in x.get("sentences") or []]
    sentence, clause = _kind_hit(kinds, flagged)
    head, space, text = _parts(line)
    rest = _cut_text(text, sentence, clause, whole=True)
    return head + space + rest if rest else ""


def _scrub(line: str, names: list[str]) -> str:
    """``line`` without the rows' own names: a bracket that holds one goes; then, in a table row,
    the name itself, elsewhere the clause that holds it. Empty when nothing but markup is left."""

    def has(x: str) -> bool:
        return any(n in x for n in names)

    def unnamed(x: str) -> str:  # the names themselves go, with a "theo" / "from" that leads to one
        for n in names:
            x = re.sub(rf"(?:\s+(?:theo|từ|trong|của|from|in|of|per|by)(?!\w))?\s*{re.escape(n)}", "", x, flags=re.I)
        return x

    out = re.sub(r"\s*\([^()]*\)", lambda m: "" if has(m.group(0)) else m.group(0), line)
    if has(out):
        if out.strip().startswith("|"):
            out = re.sub(r"\s*[,;]\s*(?=\|)", " ", unnamed(out))  # "| 100000/100000, |" gives "| 100000/100000 |"
        else:
            head, space, text = _parts(out)
            rest = _cut_text(text, has, has, whole=False)
            if rest is None and re.search(r"\w", text):  # a clause cut would leave a fragment: only the names go
                rest = re.sub(r"\s+([,;.!?…])", r"\1", unnamed(text)).strip()
            out = head + (space + rest if rest else "")
    bare = _LABEL_RX.sub("", out).replace("|", " ")
    return out.rstrip() if re.search(r"\w", bare) else ""


def plan_drops(answer: str, issues: Iterable[Issue]) -> dict[str, Any]:
    """What becomes of the lines the code found wrong (§6.1; "đạt k/n" is left to the wording):
    {"text", "dropped", "kept", "cut", "unverified"}.

    Banned wording (ranking, cause, video) is cut and the rest of the line stays: the whole
    sentence when the line has other sentences, else its clauses, unless that leaves a fragment
    ("…, rồi B_70, B_ALL"); the line goes when no clean cut is left. A line with a number on the wrong object goes. Never
    a line whose going would empty a part (every text line under its heading is wrong, or it is a
    "**Kết luận:** ..." line, heading and text in one) or a table (every body row is wrong): such a
    line stays, its flagged numbers unverified, its banned clauses cut where any text is left. The rows' own names ("internal") are
    scrubbed in place (``_scrub``), never a reason to drop a line that says more.

    ``unverified`` holds the numbers of a line dropped or kept for a number on the wrong object, and
    of a line kept as it was because no clean cut was left; a number that goes with cut wording or a
    scrubbed name is not one (R2 live 29/11: a cut ranking sentence put M's correct 47/60 there)."""
    lines = answer.split("\n")
    by_line: dict[str, list[Issue]] = {}
    scrub: dict[str, list[str]] = {}
    for it in issues:
        ln = it.get("line")
        if not (isinstance(ln, str) and ln.strip() and ln in lines) or it.get("kind") == "count_verb":
            continue
        if it.get("kind") == "internal":
            scrub.setdefault(ln, []).extend(str(x) for x in it.get("phrases") or [it.get("phrase")] if x)
        else:
            by_line.setdefault(ln, []).append(it)
    out: dict[str, Any] = {"text": answer, "dropped": [], "kept": [], "cut": [], "unverified": []}
    if not by_line and not scrub:
        return out
    part, table, body = _layout(lines)
    wrong = [ln in by_line for ln in lines]  # a line with only internal names is scrubbed, not wrong

    def empties(i: int) -> bool:
        if _LABEL_RX.match(lines[i]) and table[i] < 0:
            return True
        same = [j for j in range(len(lines)) if body[j] and (table[j] == table[i] if table[i] >= 0 else part[j] == part[i] and table[j] < 0)]
        return all(wrong[j] for j in same)

    new: list[str | None] = list(lines)
    unv: list[str] = []
    for i, ln in enumerate(lines):
        if not wrong[i]:
            continue
        its = by_line[ln]
        kinds = {str(x.get("kind")) for x in its if x.get("kind") in _BANNED_KINDS}
        nums = [x for x in its if x.get("kind") not in _BANNED_KINDS]
        keep = empties(i)  # a bold heading's line, or the last text of its part or table
        if nums and not keep:  # a number on the wrong object: the line goes
            new[i] = None
            out["dropped"].append(ln)
            unv += numbers_of([ln])
            continue
        if kinds:  # banned wording: its sentence or clauses go, the rest of the line stays
            row = ln.strip().startswith("|")
            cut = "" if row else _cut_line(ln, its, kinds)
            # a cut for wording makes no number wrong: what goes is gone, what stays is checked
            # against the rows like any other number, so neither is unverified here
            if cut and cut != ln:
                new[i] = cut
                out["cut"].append(ln)
            elif not keep:
                new[i] = None
                out["dropped"].append(ln)
                continue
            else:  # no clean cut: the line stays as it was, its numbers unverified
                out["kept"].append(ln)
                unv += numbers_of([ln])
        if nums:
            if ln not in out["kept"]:
                out["kept"].append(ln)
            for x in nums:
                unv += [str(x["number"])] if x.get("number") else numbers_of([ln])
    for i, ln in enumerate(lines):
        cur = new[i]
        if ln not in scrub or cur is None:
            continue
        clean = _scrub(cur, scrub[ln])
        if not clean and _LABEL_RX.match(cur) and not cur.strip().startswith("|"):
            clean = cur  # a bold heading's line never goes
        new[i] = clean if clean else None  # a name scrubbed, like wording cut: no number made unverified
        if ln not in out["cut"]:
            out["cut"].append(ln)
    text = "\n".join(x for x in new if x is not None)
    out["text"] = re.sub(r"\n{3,}", "\n\n", text).strip()
    out["unverified"] = list(dict.fromkeys(unv))
    return out


def numbers_of(lines: Iterable[str]) -> list[str]:
    """The numbers of the given lines, for ``unverified``."""
    out: list[str] = []
    for ln in lines:
        for t in numbers_any(str(ln)):
            if t not in out:
                out.append(t)
    return out


def summary(issues: Iterable[Issue]) -> list[Issue]:
    """The issues as the reasoning trace shows them: number issues of one line merged into one."""
    out: list[Issue] = []
    by_line: dict[str, Issue] = {}
    for it in issues:
        row = {k: it.get(k) for k in ("claim", "problem", "fix", "source")}
        if it.get("check") == "number_object":
            hit = by_line.get(it["line"])
            if hit is not None:
                hit["_nums"].append(it["number"])
                continue
            row["_nums"], row["_obj"], row["_other"] = [it["number"]], it.get("object"), it.get("other")
            by_line[it["line"]] = row
        out.append(row)
    for row in out:
        if "_nums" in row:
            nums = ", ".join(row.pop("_nums"))
            obj, other = row.pop("_obj"), row.pop("_other")
            lang = "vi" if str(row.get("problem") or "").startswith("Số") else "en"
            row["problem"] = _say("number", lang, nums=nums, obj=obj, other=other)
    return out
