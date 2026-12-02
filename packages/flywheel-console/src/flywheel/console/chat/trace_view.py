# ruff: noqa: E501  (view sentences and their vi/en pairs stay on one line each)
"""What "Quá trình suy luận" shows of each step of a turn (Hiếu, 29/11/2026): readable sentences
built from the trace, never raw rows, JSON, section names or key=value. Every text goes through
the answer's guards (``Guard``): a held result is rewritten, a hidden run's line goes, a model,
vendor or gateway name is masked and the rows' own names are scrubbed.

A view is ``{"lines": [str], "pairs": [{"before", "after", "why"}], "text": str}`` (each key
only when it has content); ``tool_gist`` is one line. The trace record itself is not changed:
the view rides on the SSE events that already carry each step.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from typing import Any

from flywheel.console.chat import critique

View = dict[str, Any]


def _say(lang: str, vi: str, en: str) -> str:
    return en if lang == "en" else vi


def _en(n: int, one: str, many: str) -> str:
    """An English count with its noun: "1 run", "5 runs" (Vietnamese has no plural)."""
    return f"{n} {one if n == 1 else many}"


class Guard:
    """The answer's guards for a text the trace box shows.

    ``held_fix`` rewrites a held result (``held_guard.fix`` with the W5 sentence), ``hidden`` is
    true for a text that names a hidden run, ``data`` are the name stems the tool rows write (a
    model they name may be quoted) and ``names`` the rows' section names."""

    def __init__(self, *, held_fix: Callable[[str], str] | None = None, hidden: Callable[[str], bool] | None = None,
                 data: Collection[str] = (), names: Collection[str] = ()) -> None:  # fmt: skip
        self.held_fix = held_fix
        self.hidden = hidden
        self.data = set(data)
        self.names = set(names)

    def _clean(self, line: str) -> str:
        """A line without a hidden run (empty), a model name or the rows' own names."""
        if self.hidden is not None and self.hidden(line):
            return ""
        s = critique.unnamed(line, self.data)
        found = critique._internal(s, self.names, self.data)
        return critique._scrub(s, found) if found else s

    def line(self, text: str) -> str:
        """One line as it may be shown (a claim, a fix, a gist); empty when nothing may be shown of it."""
        s = str(text or "")
        if self.held_fix is not None:
            s = self.held_fix(s)
        return " ".join(self._clean(s).replace("**", "").split())  # shown as text: no bold markers

    def text(self, text: str) -> str:
        """A text of many lines (the draft): the held guard over the whole of it, then each line."""
        s = str(text or "")
        if self.held_fix is not None:
            s = self.held_fix(s)
        out = []
        for ln in s.split("\n"):
            kept = self._clean(ln).replace("**", "") if ln.strip() else ""
            if kept.strip() or not ln.strip():
                out.append(kept.rstrip())
        return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()



def _view(lines: Iterable[str] = (), pairs: Iterable[dict[str, str]] = (), text: str = "") -> View:
    out: View = {}
    ls = [x for x in lines if x]
    ps = [p for p in pairs if p.get("before")]
    if ls:
        out["lines"] = ls
    if ps:
        out["pairs"] = ps
    if text:
        out["text"] = text
    return out


# ------------------------------------------------------------------ A. understanding the question
# the analysis skills (``chat/skills/<id>.md``) by a short readable name: never the skill's body
SKILL_NAMES: dict[str, tuple[str, str]] = {
    "run_deep_dive": ("Trọn chuỗi một run", "One run end to end"),
    "failure_analysis": ("Phân tích lỗi", "Failure analysis"),
    "rollout_drilldown": ("Xem từng lượt thi", "Rollout by rollout"),
    "condition_seed": ("Điều kiện và seed", "Conditions and seeds"),
    "training_log": ("Đọc log training", "Training log"),
    "data_card": ("Thẻ bộ dữ liệu", "Dataset card"),
    "data_to_result": ("Dữ liệu và kết quả", "Data and results"),
    "compare_side_by_side": ("Đặt cạnh nhau", "Side by side"),
    "benchmark": ("Kết quả chuẩn", "Benchmarks"),
    "video_request": ("Video lượt thi", "Rollout videos"),
    "cost": ("Chi phí", "Cost"),
    "project_next": ("Bước tiếp theo", "Next steps"),
}
# the focus kinds (``chat/focus.py``) in words, for a focus that names no object
KIND_NAMES: dict[str, tuple[str, str]] = {
    "run": ("run", "run"), "round": ("vòng", "round"), "rollouts": ("các lượt thi", "rollouts"),
    "rollout": ("một lượt thi", "one rollout"), "condition": ("các điều kiện thi", "conditions"),
    "dataset": ("bộ dữ liệu", "datasets"), "train_log": ("log training", "training log"),
    "benchmark": ("kết quả chuẩn", "benchmarks"), "cost": ("chi phí", "cost"), "project": ("dự án", "the project"),
}  # fmt: skip


def failure_name(code: str, lang: str = "vi") -> str:
    """A failure label in words ("đặt lệch"); the code itself when it has none."""
    from flywheel.console.chat.tools_round import FAIL

    pair = FAIL.get(str(code))
    return (pair[1] if lang == "en" else pair[0]).lower() if pair else str(code)


def kind_name(kind: str, lang: str = "vi") -> str:
    pair = KIND_NAMES.get(str(kind))
    return _say(lang, *pair) if pair else str(kind)


def skill_name(skill_id: str, lang: str = "vi") -> str:
    pair = SKILL_NAMES.get(str(skill_id))
    return _say(lang, *pair) if pair else ""


def focus_line(f: Any, lang: str = "vi") -> str:
    """"Đối tượng: run M, mức 2, nhãn L-PLACE-POSE (kế thừa từ câu trước)." for a ``Focus``;
    empty for no focus."""
    if f is None or getattr(f, "kind", "none") == "none":
        return ""
    from flywheel.console.chat import focus as _focus  # lazy: focus reads the index

    parts: list[str] = []
    cmp = _focus.compare_words(f, lang) if isinstance(f, _focus.Focus) else ""
    if f.rollout:
        parts.append(_say(lang, "lượt ", "rollout ") + f.rollout)
    elif f.run:
        parts.append(f"run {f.run}")
    if cmp:
        parts.append(cmp)
    elif f.compare_runs:
        parts.append(_say(lang, "các run ", "runs ") + ", ".join(f.compare_runs))
    if f.round:
        parts.append(_say(lang, "vòng ", "round ") + f.round)
    if f.compare_rounds and not cmp:
        parts.append(_say(lang, "các vòng ", "rounds ") + ", ".join(f.compare_rounds))
    if not f.rollout:
        if f.level is not None:
            parts.append(_say(lang, "mức ", "level ") + str(f.level))
        elif getattr(f, "levels", ()):
            parts.append(_say(lang, "mức ", "levels ") + ", ".join(str(x) for x in f.levels))
        if f.seed is not None:
            parts.append(f"seed {f.seed}")
        if f.repeat is not None:
            parts.append(_say(lang, "lượt lặp ", "repeat ") + str(f.repeat))
    if f.failure:
        parts.append(_say(lang, "nhãn ", "label ") + f.failure)
    if f.dataset:
        parts.append(_say(lang, "bộ dữ liệu ", "dataset ") + f.dataset)
    if f.story:
        parts.append(f.story)
    if not parts:
        parts.append(kind_name(f.kind, lang))
    tail = _say(lang, " (kế thừa từ câu trước)", " (kept from the question before)") if f.inherited_from == "previous" else ""
    return _say(lang, "Đối tượng: ", "Object: ") + ", ".join(parts) + tail + "."


def understand_view(u: dict[str, Any], planned: Sequence[str], g: Guard, lang: str = "vi", *,
                    focus: Any = None, skills: Sequence[str] = ()) -> View:  # fmt: skip
    """Step A: what the question asks, its parts, the object (the turn's ``focus`` when it has one,
    else the objects the reading found), the skills routed (``skills``: ids, shown by a short name)
    and the lookups planned (``planned``: readable tool labels). Sentences, never the JSON, a
    skill's text or the prompt."""
    lines: list[str] = []
    has_focus = focus is not None and getattr(focus, "kind", "none") != "none"
    fl = g.line(focus_line(focus, lang))
    q = g.line(str(u.get("question") or ""))
    if q:
        lines.append(_say(lang, "Câu hỏi: ", "The question: ") + (q if q[-1:] in ".?!" else q + "."))
    subs = [g.line(str(s)) for s in u.get("sub_questions") or []]
    subs = [s for s in subs if s]
    if subs:
        lines.append(_say(lang, "Gồm các ý: ", "Its parts: ") + "; ".join(s.rstrip(".?") for s in subs) + ".")
    o = u.get("objects") or {}
    objs = ([_say(lang, f"run {r}", f"run {r}") for r in o.get("runs") or []]
            + [_say(lang, f"mức {x}", f"level {x}") for x in o.get("levels") or []]
            + [f"seed {x}" for x in o.get("seeds") or []]
            + [_say(lang, f"vòng {x}", f"round {x}") for x in o.get("rounds") or []])  # fmt: skip
    objs = [x for x in (g.line(x) for x in objs) if x]
    if fl:
        lines.append(fl)
    elif objs and not has_focus:  # a focus whose line the guard took leaves no object line at all
        lines.append(_say(lang, "Đối tượng: ", "Objects: ") + ", ".join(objs) + ".")
    names = [n for n in (g.line(skill_name(x, lang)) for x in skills) if n]
    if names:
        lines.append(_say(lang, "Kịch bản: ", "Playbook: ") + ", ".join(names) + ".")
    need = [g.line(str(s)) for s in u.get("data_needed") or []]
    need = [s for s in need if s]
    if need:
        lines.append(_say(lang, "Cần dữ liệu: ", "Data needed: ") + "; ".join(s.rstrip(".") for s in need) + ".")
    if planned:
        lines.append(_say(lang, "Định tra: ", "Lookups planned: ") + ", ".join(planned) + ".")
    return _view(lines)


# ------------------------------------------------------------------ B. a lookup in one line
_ROW_RX = re.compile(r"^([A-Z][A-Z0-9_]*) \|")
_CELL_RX = re.compile(r"\|\s*([\w.-]+)=([^|]*)")
# a readable word for the sections the gist names, by how often they come back
_SECTION_SAY = {
    "RESULT": ("kết quả", "results"), "LEVEL": ("kết quả theo mức", "results by level"), "PLACE_STEP": ("bước đặt", "the place step"),
    "FAILURES": ("lỗi", "failures"), "FAILURE": ("lỗi", "failures"), "LIMITS": ("giới hạn", "limits"),
    "SIDE_BY_SIDE": ("đặt cạnh nhau", "side by side"), "DISTANCE_BAND": ("dải khoảng cách", "distance bands"),
    "REPEAT": ("lượt lặp", "repeats"), "REPEAT_LEVEL": ("lượt lặp theo mức", "repeats by level"),
    "WEAK": ("điểm yếu", "weak points"), "RELAXED_SUCCESS": ("thành công khi nới ngưỡng", "success at relaxed thresholds"),
    "COST": ("chi phí", "cost"), "CLUSTER": ("nhóm lỗi", "failure groups"), "CHECK": ("phép kiểm", "checks"),
    "TICKETS": ("phiếu", "tickets"), "TICKET": ("phiếu", "tickets"), "ROLLOUT": ("lượt thi", "rollouts"),
    "FAILED_STEP": ("bước hỏng", "failed steps"), "EVENT": ("mốc dự án", "project events"),
    "COMPARISON": ("phép so sánh", "comparisons"), "SESSION": ("phiên", "sessions"), "TRAIN": ("tiến độ train", "training"),
    "MEASURE": ("chỉ số", "measures"), "DEVIATION": ("độ lệch", "deviation"), "ORDER": ("thứ tự trong vòng", "order in the round"),
}  # fmt: skip


def _cells(row: str) -> dict[str, str]:
    return {k: v.strip() for k, v in _CELL_RX.findall(row)}


def tool_gist(name: str, model_text: str, known: Sequence[str], g: Guard, lang: str = "vi") -> str:
    """What a lookup brought back, in one line: "bảng 60 lượt: 5 run × 6 chỉ số, độ lệch, thứ tự
    vòng 1 ở 5 ngưỡng". Runs are named only when the seed lists them as shown (``known``)."""
    text = str(model_text or "")
    rows = [ln for ln in text.splitlines() if ln.strip()]
    if not rows:
        return _say(lang, "không có dòng nào", "no rows")
    first = _cells(rows[0])
    if rows[0].startswith("MISSING |"):
        rnd = first.get("round")
        return g.line(_say(lang, f"vòng {rnd} không có dữ liệu từng lượt", f"round {rnd} has no per-rollout data")
                      if rnd else _say(lang, "không có dữ liệu cho câu này", "no data for this question"))  # fmt: skip
    if rows[0].startswith(("ERROR |", "Tool ")) or rows[0].lower().startswith("error"):
        return _say(lang, "tra cứu không chạy được", "the lookup failed")
    sections: dict[str, int] = {}
    runs: list[str] = []
    rounds: list[str] = []
    for ln in rows:
        m = _ROW_RX.match(ln)
        if not m:
            continue
        sec = m.group(1)
        sections[sec] = sections.get(sec, 0) + 1
        cells = _cells(ln)
        cand = [cells.get("run", "")] + [k for k in cells if k in known]
        cand += [x.strip() for x in cells.get("runs", "").split(",")]
        for r in cand:
            if r in known and r not in runs:
                runs.append(r)
        rnd = cells.get("round") or (cells.get("id") if sec == "ROUND" else None)
        if rnd and re.fullmatch(r"[a-z][\w-]*-r\d+", rnd) and rnd not in rounds:
            rounds.append(rnd)
    runs = [r for r in runs if g.line(r)]
    if name == "compare_runs_60" and sections.get("MEASURE"):
        parts = [_say(lang, f"bảng 60 lượt: {len(runs)} run × {sections['MEASURE']} chỉ số",
                      f"60-rollout table: {_en(len(runs), 'run', 'runs')} × {_en(int(sections['MEASURE']), 'measure', 'measures')}")]  # fmt: skip
        if sections.get("DEVIATION"):
            parts.append(_say(lang, "độ lệch", "deviation"))
        if sections.get("ORDER"):
            parts.append(_say(lang, f"thứ tự trong vòng ở {sections['ORDER']} ngưỡng", f"order in the round at {_en(int(sections['ORDER']), 'threshold', 'thresholds')}"))
        return g.line(", ".join(parts))
    said = [s for s, _ in sorted(sections.items(), key=lambda x: -x[1]) if s in _SECTION_SAY][:4]
    words = list(dict.fromkeys(_SECTION_SAY[s][1 if lang == "en" else 0] for s in said))
    head = []
    if rounds:
        head.append(_say(lang, "vòng ", "round ") + ", ".join(rounds))
    if runs:
        head.append(_say(lang, f"{len(runs)} run ({', '.join(runs)})", f"{_en(len(runs), 'run', 'runs')} ({', '.join(runs)})"))
    out = " · ".join(head)
    if words:
        out = (out + ": " if out else "") + ", ".join(words)
    return g.line(out) or _say(lang, f"{len(rows)} dòng", _en(len(rows), "row", "rows"))


# ------------------------------------------------------------------ C to E of a deep answer
def draft_view(draft: str, numbers: int, g: Guard, lang: str = "vi") -> View:
    """Step C: the draft, shown collapsed inside the step."""
    return _view([_say(lang, f"Bản nháp có {numbers} số, chưa gửi.", f"The draft has {_en(numbers, 'number', 'numbers')}; not sent yet.")],
                 text=g.text(draft))  # fmt: skip


def _source(issue: dict[str, Any], lang: str) -> str:
    return _say(lang, "người soát", "reviewer") if issue.get("source") == "review" else _say(lang, "kiểm bằng mã", "code check")


def critique_view(issues: Sequence[dict[str, Any]], g: Guard, lang: str = "vi", *, review: bool = True) -> View:
    """Step D: each point as claim → problem → fix, with where it came from."""
    lines = [_say(lang, f"{len(issues)} điểm cần sửa.", f"{_en(len(issues), 'point', 'points')} to fix.") if issues
             else _say(lang, "Không thấy điểm nào sai.", "Nothing found wrong.")]  # fmt: skip
    if not review:
        lines.append(_say(lang, "Người soát không trả lời kịp; chỉ có phần kiểm bằng mã.", "The reviewer did not answer in time; code checks only."))
    for i in issues:
        claim, problem, fix = (g.line(str(i.get(k) or "")) for k in ("claim", "problem", "fix"))
        if not (claim or problem):
            continue
        bits = [b for b in (f"“{claim}”" if claim else "", problem, _say(lang, "Sửa: ", "Fix: ") + fix if fix else "") if b]
        lines.append(" → ".join(bits) + f" ({_source(i, lang)})")
    return _view(lines)


def _pairs(before: str, after: str) -> list[tuple[str, str | None]]:
    """(line before, its line after or None when it went) for each line the cut changed. The cut
    keeps the order of the lines and changes each on its own (``critique.plan_drops``): a line is
    the same, cut (most of its words stay) or gone."""
    a = [ln for ln in before.split("\n") if ln.strip()]
    b = [ln for ln in after.split("\n") if ln.strip()]
    out: list[tuple[str, str | None]] = []
    j = 0
    for i, ln in enumerate(a):
        if j < len(b) and b[j] == ln and b[j:].count(ln) <= a[i:].count(ln):
            j += 1
            continue
        if j < len(b) and difflib.SequenceMatcher(None, ln, b[j], autojunk=False).ratio() >= 0.4 and b[j:].count(b[j]) > a[i + 1 :].count(b[j]):
            out.append((ln, b[j]))
            j += 1
            continue
        out.append((ln, None))
    return out


def revise_view(fixed: Sequence[str], revised: str, final: str, issues: Sequence[dict[str, Any]], g: Guard,
                lang: str = "vi") -> View:  # fmt: skip
    """Step E: what the revise fixed, then each line the code still cut or dropped, before → after
    with the reason (the code's finding on that line)."""
    lines = []
    if fixed:  # the points themselves are under "Tự phản biện"
        lines.append(_say(lang, f"Đã viết lại theo {len(fixed)} điểm phản biện.", f"Rewritten for {_en(len(fixed), 'review point', 'review points')}."))
    why = {}
    for i in issues:
        ln = i.get("line")
        if isinstance(ln, str) and ln not in why:
            why[ln] = g.line(str(i.get("problem") or ""))
    pairs = []
    for old, new in _pairs(revised, final):
        b = g.line(old)
        if not b:
            continue
        a = g.line(new) if new else ""
        pairs.append({"before": b, "after": a or _say(lang, "(bỏ cả dòng)", "(line dropped)"),
                      "why": why.get(old) or _say(lang, "vẫn sai sau khi sửa", "still wrong after the revise")})  # fmt: skip
    if pairs:
        lines.append(_say(lang, f"Mã kiểm lại bản đã sửa và cắt {len(pairs)} dòng:", f"The code checked the revised text and cut {_en(len(pairs), 'line', 'lines')}:"))
    return _view(lines, pairs)


# ------------------------------------------------------------------ a quick answer's checks
def fix_view(before: Sequence[str], after: Sequence[str], dropped: int, why: str | None, g: Guard,
             lang: str = "vi") -> View:  # fmt: skip
    """The correction pass of a quick answer: the numbers the first answer left unverified, the
    sentences written again from the rows, and the ones dropped because still unverified."""

    def nums(xs: Sequence[str]) -> str:
        return ", ".join(x for x in (g.line(str(u)) for u in xs) if x)

    lines = [_say(lang, f"Số chưa kiểm chứng ở bản đầu: {nums(before)}.", f"Unverified in the first answer: {nums(before)}.")]
    if why:
        lines.append(_say(lang, "Không viết lại được; bản đầu chỉ được kiểm bằng mã.", "Could not rewrite it; the first answer is checked by code only."))
    else:
        lines.append(_say(lang, "Viết lại các câu chứa các số đó từ dữ liệu tra cứu.", "Rewrote the sentences holding them from the lookups."))
    if after:
        lines.append(_say(lang, f"Vẫn chưa kiểm chứng: {nums(after)}.", f"Still unverified: {nums(after)}."))
    if dropped:
        lines.append(_say(lang, f"Bỏ {dropped} câu chứa số chưa kiểm chứng.", f"Dropped {_en(dropped, 'sentence', 'sentences')} with an unverified number."))
    elif not after:
        lines.append(_say(lang, "Mọi số đã khớp dữ liệu tra cứu.", "Every number now matches the lookups."))
    return _view(lines)


def checks_view(numbers: Sequence[dict[str, Any]], unverified: Sequence[str], findings: Sequence[dict[str, Any]],
                g: Guard, lang: str = "vi") -> View:  # fmt: skip
    """The code checks of a quick answer: the numbers held against the rows, the ones left
    unverified, and what the code found (the text stays as it is)."""
    n = len(numbers)
    ok = sum(1 for x in numbers if x.get("grounded"))
    lines = [_say(lang, f"Đối chiếu {n} số với dữ liệu tra cứu: {ok} khớp.", f"Checked {_en(n, 'number', 'numbers')} against the lookups: {ok} match.")]
    unv = [x for x in (g.line(str(u)) for u in unverified) if x]
    if unv:
        lines.append(_say(lang, "Chưa kiểm được: ", "Not verified: ") + ", ".join(unv) + ".")
    for i in findings:
        claim, problem = g.line(str(i.get("claim") or "")), g.line(str(i.get("problem") or ""))
        if claim or problem:
            lines.append(" → ".join(b for b in (f"“{claim}”" if claim else "", problem) if b) + f" ({_source(i, lang)})")
    if not findings:
        lines.append(_say(lang, "Không có cách nói bị cấm.", "No banned wording."))
    return _view(lines)
