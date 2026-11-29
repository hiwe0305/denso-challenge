# ruff: noqa: E501  (issue texts, phrase lists and issue records stay on one line each)
"""Self-critique of a deep answer (design 29/11/2026 §6, §6.1): the checks the code runs on an
answer, and the parsers of the two short model calls around the draft.

Pure logic: no model, no tool, no file but the seed manifest (``known_runs``, ``objects_in``),
which says which runs exist and which are hidden.

- ``objects_in``: the runs, levels and seeds a text names.
- ``check_numbers``: a line that names a run, a level or a seed gives only numbers that the tool
  rows give to that object (a row with ``run=X``, ``ep=X/...``, ``level=N`` or ``seed=S``, or a
  cell ``X=value``); "M: 50/60" when 50/60 is C_70's is caught here, though ``ground`` passes it.
- ``banned``: wording the answer never uses: "đạt k/n", "video cho thấy", a ranking across rounds
  with different scenes, and a cause stated without a control run.
- ``band_sums``: the parts of a declared band add up to its total, and the answer gives the total.
- ``parse_understand`` / ``parse_issues``: tolerant JSON readers; malformed output gives None.
- ``drop_lines``: the answer without the lines that stayed wrong after the revise.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from .common import ManifestUnreadable, hidden_runs, seed_manifest, withheld_runs
from .numbers import _matches, numbers_any, readings

Issue = dict[str, Any]

LEVEL_RX = re.compile(r"\b(?:mức|level)\s+(\d+)\b", re.I)
SEED_RX = re.compile(r"(?<![\w.,])\d{7}(?![\w]|[.,]\d)")
# a round named by its number ("vòng 1", "round 2"): an id, not a figure of the object
ROUND_RX = re.compile(r"\b(?:vòng|round)\s+\d+\b", re.I)
_FENCE = re.compile(r"^\s*```")
_SEP = re.compile(r"^:?-{2,}:?$")

# ------------------------------------------------------------------ banned wording (§6.1)
COUNT_VERB_RX = re.compile(
    r"(?<!chưa)(?<!not)(?<!\|)(?:^|[\s,])(?:đạt(?:\s+được)?|met)\s+\**\s*\d+\s*/\s*\d", re.I
)
VIDEO_RX = re.compile(r"\bvideos?\s+(?:này\s+)?cho\s+thấy|\bthe\s+videos?\s+(?:clearly\s+)?shows?\b", re.I)
RANKING = ("vị trí cao nhất", "đứng đầu", "xếp hạng", "thứ hạng", "tốt nhất", "cao nhất trong",
           "ranks first", "ranked first", "the best", "highest of", "ranking")  # fmt: skip
CAUSATION = ("không phải do thiếu dữ liệu", "không phải lỗi do thiếu dữ liệu", "lỗi kỹ năng",
             "nguyên nhân là", "not a data problem", "a skill error", "is caused by")  # fmt: skip
_RANK_RX = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(p) for p in RANKING) + r")(?!\w)", re.I)
_CAUSE_RX = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(p) for p in CAUSATION) + r")(?!\w)", re.I)
# a paired comparison on the same conditions (pair_comparisons): the control the rows can give
_CONTROL_RX = re.compile(r"^COMPARISON \|.*\bvariant=[^|]+\|.*\bbaseline=[^|\s]", re.M)

_TEXT = {
    "number": ("Số {nums} không có trong dòng dữ liệu của {obj}.",
               "{nums} is not in the tool rows of {obj}."),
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


def attribute(evidence_rows: Iterable[str], runs: Sequence[str]) -> dict[tuple[str, str], list[str]]:
    """{(kind, id): texts} of the tool rows: the texts whose numbers belong to each object.

    A row with ``run=X`` or ``ep=X/...`` gives all its numbers to run X (``ep`` also to the level
    and seed its id names), ``level=N`` to level N, ``seed=S`` to seed S; a cell ``X=value`` gives
    its value to run X, with the cells of the row that name no run (the measure, its threshold);
    in a row with none of these, a text value that names exactly one run gives its numbers to it."""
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
                elif k == "seed" and (m := re.search(r"\d{7}", v)):
                    whole.append(("seed", m.group(0)))
            for key in dict.fromkeys(whole):
                add(key, row)
            if not whole:  # a text value that names one run (a NOTE the answer copies) is that run's
                for k, v in cells:
                    named = set(rx.findall(v)) if rx and k not in known else set()
                    if len(named) == 1:
                        add(("run", named.pop()), v)
            run_cells = [(k, v) for k, v in cells if k in known]
            if run_cells:
                shared = " | ".join(f"{k}={v}" for k, v in cells if k not in known)
                for k, v in run_cells:
                    add(("run", k), v + " | " + shared)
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


def _units(answer: str, runs: Sequence[str]) -> Iterator[tuple[str, str, list[Obj]]]:
    """(line, text, objects) for each part of the answer that is checked: a line with the objects
    it names, or a table cell with the objects of its row and of its column header. Code blocks
    (```chart) are skipped: ``ground`` reads their values."""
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
            yield line, line, row_objs
            continue
        cells = _table_cells(line)
        if all(_SEP.match(c.strip()) for c in cells if c.strip()):
            continue
        if header is None:  # the header row: checked as a line; its cells name the columns
            header = [_objs(objects_in(c, runs, _NONE)) for c in cells]
            yield line, line, row_objs
            continue
        for j, c in enumerate(cells):
            col = header[j] if j < len(header) else []
            yield line, c, list(dict.fromkeys(row_objs + col))


class _NoHide:
    """Runs already filtered: nothing more is hidden."""

    @staticmethod
    def run(_: Any) -> bool:
        return False


_NONE = _NoHide()


def check_numbers(answer: str, evidence_rows: Iterable[str], runs: Iterable[str], *, lang: str = "vi",
                  hide: Any = None) -> list[Issue]:  # fmt: skip
    """One issue per number of a line (or table cell) that names a run, level or seed, when no
    tool row of any object it names gives that number. Lines that name no object are left to
    ``ground``. The objects' own ids (run ids, "mức N", seeds, "vòng N") are not numbers here."""
    shown = _shown(runs, hide)
    rows = [str(e) for e in evidence_rows if e]
    if not rows or not answer:
        return []
    vals = {o: _values(texts) for o, texts in attribute(rows, shown).items()}
    rx = _run_rx(shown)
    issues: list[Issue] = []
    seen: set[tuple[str, str]] = set()
    for line, text, objs in _units(answer, shown):
        if not objs:
            continue
        for tok in numbers_any(_clean(text, rx)):
            if not readings(tok):
                continue
            if any(_backed(tok, vals[o]) for o in objs if o in vals):
                continue
            if (line, tok) in seen:
                continue
            seen.add((line, tok))
            obj = ", ".join(_label(k, v, lang) for k, v in objs)
            issues.append({"check": "number_object", "line": line, "number": tok, "object": obj,
                           "claim": line.strip()[:200], "problem": _say("number", lang, nums=tok, obj=obj),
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


def banned(answer: str, evidence_rows: Iterable[str], *, lang: str = "vi") -> list[Issue]:
    """One issue per line with wording the answer never uses (§6.1)."""
    rows = [str(e) for e in evidence_rows if e]
    rank = two_rounds(rows)
    control = has_control(rows)
    out: list[Issue] = []
    for line in str(answer or "").split("\n"):
        kind, m = None, None
        if m := COUNT_VERB_RX.search(line):
            kind = "count_verb"
        elif m := VIDEO_RX.search(line):
            kind = "video"
        elif rank and (m := _RANK_RX.search(line)):
            kind = "ranking"
        elif not control and (m := _CAUSE_RX.search(line)):
            kind = "causation"
        if kind and m:
            out.append({"check": "banned", "kind": kind, "line": line, "phrase": m.group(0).strip(" ,"),
                        "claim": line.strip()[:200], "problem": _say(kind, lang), "fix": _say(kind + "_fix", lang),
                        "source": "code"})  # fmt: skip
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
def drop_lines(answer: str, lines: Iterable[str]) -> str:
    """``answer`` without the given lines (matched as whole lines, spaces aside)."""
    gone = {str(x).strip() for x in lines if str(x).strip()}
    if not gone:
        return answer
    kept = [ln for ln in answer.split("\n") if ln.strip() not in gone]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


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
            row["_nums"], row["_obj"] = [it["number"]], it.get("object")
            by_line[it["line"]] = row
        out.append(row)
    for row in out:
        if "_nums" in row:
            nums = ", ".join(row.pop("_nums"))
            obj = row.pop("_obj")
            lang = "vi" if str(row.get("problem") or "").startswith("Số") else "en"
            row["problem"] = _say("number", lang, nums=nums, obj=obj)
    return out
