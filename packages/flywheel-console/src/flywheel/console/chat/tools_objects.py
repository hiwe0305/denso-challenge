# ruff: noqa: E501  (one row per line)
"""Lookups by object (design 29/11/2026 §3, P1): rollouts, one rollout, conditions, a training
log, the benchmarks and one run end to end.

The deep test of 29/11/2026 found the index holds every rollout (``story.jig.rollouts``, 180 rows)
and every condition (``story.jig.conditions``, 60 rows), yet no chat tool gave them out, so the
model either said there was no per-rollout data or added up numbers itself. Each tool here returns:

- data rows with the object named on every row (``ROLLOUT | run=M | level=2 | seed=… | …``), so a
  number of the answer can be checked against the row of its own object;
- statistics computed by the code on the whole filtered set (counts, means, medians, p50/p90,
  distance bands that add up to n), so the model never has to add up.

Index only, safe for a hosted model. Holds, as for every chat tool: a run under ``withhold_eval``
(C70_R1) never gets a test result (its training numbers may appear); a hidden run or story
(``withhold_runs``) never appears. Words are in the user's language, numbers in the user's decimal
style, failure labels and steps in words; doc references go in ``Result["sources"]``.
"""

from __future__ import annotations

import re
import statistics
from typing import Any

from .common import (
    MODEL_CHARS,
    Result,
    cap,
    catalog,
    cols,
    fail,
    norm,
    result,
    story,
    table,
    to_int,
)
from .focus import levels_in
from .tools_project import (
    LOSS_NOTE,
    _Holds,
    _loss,
    _num,
    _phases,
    _points,
    _session_of,
    _sources,
    row,
)
from .tools_round import (
    FAIL,
    NOT_PRESENTED,
    SIDE_BY_SIDE,
    STEP,
    WITHHELD,
    Say,
    manifest,
    round_named,
    runs_named,
)

MAX_ROWS = 30
ROOM = 3 * MODEL_CHARS  # the statistics and up to 30 rows of one object type
LOSS_POINTS = 20
# the distance bands of a placement (cm): ≤ 5 is the success standard of the jig round
BANDS: tuple[tuple[float | None, float | None], ...] = ((None, 5.0), (5.0, 7.5), (7.5, 10.0), (10.0, None))
WITHIN_CM = (5.0, 7.5, 10.0)
FLAT_BAND = 0.25  # a tenth of the steps whose mean loss is within 25 % of the last tenth's reads as flat

# a failure label written in words in a question (vi, en), to its scorer code
_FAIL_WORDS = (
    ("L-PLACE-POSE", r"đặt lệch|lệch (chỗ|đích|vị trí)|misplac\w*|place pose|wrong place"),
    ("L-TRAY-TILT", r"nghiêng|\btilt\w*"),
    ("L-TIMEOUT", r"hết giờ|quá giờ|time ?out|timed out"),
    ("L-PART-DROP", r"rơi khay|làm rơi|\bdrop\w*"),
    ("L-ONE-HAND", r"một tay|one hand"),
)
_FAILED_RX = re.compile(r"lượt hỏng|lượt thất bại|bị hỏng|\bhỏng\b|thất bại|\bfail(ed|ures?|ing)?\b", re.I)
_RANGE_RX = re.compile(r"\d+(?:[,.]\d+)?\s*(?:đến|tới|-|–|to|and)\s*\d+(?:[,.]\d+)?\s*cm", re.I)
_VERSUS_RX = re.compile(r"so với|so sánh|khác (gì|nhau)|\bvs\.?\b|versus|compared?|against", re.I)
_SUCCESS_RX = re.compile(r"thành công|\bsuccess(es|ful)?\b|\bpassed\b", re.I)
_LEVEL_RX = re.compile(r"(?:mức|level|\bL)\s*([0-9])\b", re.I)
_SEED_RX = re.compile(r"(?<!\d)(1\d{6})(?!\d)")
_REPEAT_RX = re.compile(r"(?:lượt lặp|lần lặp|repeat)\s*(?:số\s*)?([0-9])\b", re.I)
_EP_RX = re.compile(r"\b([A-Za-z][\w]*/l\d-s\d+(?:-r\d)?)\b")
_SORTS = (
    ("sim_s", r"bao lâu|thời gian|mất bao|lâu nhất|nhanh nhất|\bsim_s\b|how long|duration|\btime\b|longest|slowest|fastest"),
    ("yaw_deg", r"\bgóc\b|\byaw\b|xoay|angle"),
    ("dist_cm", r"xa nhất|lệch (xa|nhiều)|độ lệch|khoảng cách|gần nhất|farthest|furthest|largest distance|distance|nearest|closest"),
)
_ASC_RX = re.compile(r"gần nhất|nhanh nhất|nhỏ nhất|ít nhất|nearest|closest|fastest|smallest|least", re.I)
# how many rows a question asks for ("xem video 2 rollout thất bại", "3 failed rollouts"); a
# count after "cả" / "all" ("hỏng cả 3 lượt") is the repeats of a condition, not a row limit
_LIMIT_RX = re.compile(r"(?<![\d.,])(?<!cả )(?<!hết )(?<!all )(?<!every )(\d{1,2})\s+(?:(?:failed|failing|successful)\s+)?"
                       r"(?:rollouts?|lượt(?! lặp)|videos?|clips?)\b", re.I)  # fmt: skip


# ------------------------------------------------------------------ helpers
def _word(say: Say, table_: dict[str, tuple[str, str]], code: Any) -> str | None:
    if code in (None, ""):
        return None
    w = table_.get(str(code))
    return w[0 if say.vi else 1] if w else str(code)


def _fail_code(v: Any) -> str | None:
    """A failure label given as a code or in words (vi, en)."""
    s = str(v or "").strip()
    if not s:
        return None
    if s.upper() in FAIL:
        return s.upper()
    for code, (vi, en) in FAIL.items():
        if s.lower() in (vi.lower(), en.lower()):
            return code
    return next((code for code, rx in _FAIL_WORDS if re.search(rx, s, re.I)), None)


def _quantile(xs: list[float], q: float) -> float | None:
    """Linear interpolation between the closest ranks (numpy's default)."""
    if not xs:
        return None
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _int(v: Any) -> int | None:
    """An integer filter value; None when absent or not a number (0 is a value: level 0, repeat 0)."""
    if v in (None, "") or isinstance(v, bool):
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    s = str(v or "").strip().lower()
    if s in ("true", "yes", "1", "success", "pass", "thành công", "có"):
        return True
    if s in ("false", "no", "0", "fail", "failure", "hỏng", "không"):
        return False
    return None


def _first_failed(steps: Any, names: list[str]) -> str | None:
    """The first step whose flag is False (the step the rollout failed at)."""
    if not isinstance(steps, list):
        return None
    return next((names[i] for i, ok in enumerate(steps) if ok is False and i < len(names)), None)


def _link(rid: Any, level: Any, seed: Any) -> str:
    return f"#/follow?round={rid}&level={level}&seed={seed}"


def _jig_scope(args: dict[str, Any], ctx: dict[str, Any], what: str) -> tuple[dict[str, Any], str] | Result:
    """``story.jig`` and its round, or a result that says the index has these rows for that round
    only (round 1 has no per-rollout rows; its follow page shows one case)."""
    j = story().get("jig") or {}
    rid = str(j.get("round") or "")
    q = str(ctx.get("question") or "")
    want = str(args.get("round") or "") or round_named(q, ctx.get("round"))
    if not j or not rid:
        return fail(f"The index has no {what} (story.jig; run: fw console index).")
    if want and want != rid:
        say = Say(ctx.get("lang"))
        line = row("MISSING", [("round", want), ("missing", what), ("index_has", say(f"chỉ vòng {rid}", f"round {rid} only")),
                               ("page", f"#/follow?round={want}")])  # fmt: skip
        out = result({"type": "text", "text": line}, line)
        out["round"] = want
        return out
    return j, rid


def _hold_answer(say: Say, run: str, holds: _Holds, rid: str) -> Result | None:
    """The fixed sentence for a held or hidden run asked for by name; None for a shown run."""
    if holds.hidden.run(run):
        text = say(*NOT_PRESENTED)
    elif run in holds.held:
        text = say(*WITHHELD)
    else:
        return None
    out = result({"type": "text", "text": text}, row("HELD", [("result", text)]))
    out["answer"] = text
    out["round"] = rid
    return out


def _focus(ctx: dict[str, Any]) -> dict[str, Any]:
    """The turn's object (``Focus.objects()``, set by the chat turn): the run and filters a
    follow-up keeps ("Lỗi này tập trung ở seed nào?" after "lỗi đặt lệch của M"). It only fills
    what the arguments and the question leave unsaid; empty when the turn has no focus."""
    f = ctx.get("focus")
    return f if isinstance(f, dict) else {}


def _focus_run(ctx: dict[str, Any], have: set[str]) -> str | None:
    run = _focus(ctx).get("run")
    return str(run) if run and str(run) in have else None


def _runs_wanted(args: dict[str, Any], ctx: dict[str, Any], have: set[str]) -> list[str]:
    run = str(args.get("run") or "").strip()
    if run:
        return [run]
    named = [r for r in runs_named(ctx.get("question")) if r in have]
    if not named and (fr := _focus_run(ctx, have)):
        named = [fr]
    return sorted(named)


# ------------------------------------------------------------------ rollouts
def _asked_failure(q: str) -> str | None:
    """The one failure label a question names (code or words); None for none or several."""
    hit = {code for code, rx in _FAIL_WORDS if re.search(rx, q, re.I)} | {c for c in FAIL if c in q.upper()}
    return hit.pop() if len(hit) == 1 else None


def _filters(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """The filters of ``args``; for a call the code makes (no arguments), read from the question.
    A question that sets two groups against each other ("lượt hỏng so với lượt thành công") gets
    no outcome or failure filter: both groups are in the statistics."""
    q = str(ctx.get("question") or "") if not args else ""
    # two groups set against each other, or a distance range ("5 đến 7,5 cm"): every rollout
    # counts, whatever its label ("đặt lệch 5 đến 7,5 cm" asks where trays ended, P4)
    versus = bool(_VERSUS_RX.search(q) or _RANGE_RX.search(q))
    f: dict[str, Any] = {}
    lv, seed, rep = args.get("level"), args.get("seed"), args.get("repeat")
    # one level named filters; two or more ("level 1, level 2 của run M") filter none, not the first
    named_lv = list(dict.fromkeys([m.group(1) for m in _LEVEL_RX.finditer(q)] + [str(x) for x in levels_in(q)]))
    if len(named_lv) == 1:
        lv = named_lv[0]
    if q and (m := _SEED_RX.search(q)):
        seed = m.group(1)
    if q and (m := _REPEAT_RX.search(q)):
        rep = m.group(1)
    fo = _focus(ctx) if not args else {}  # the turn's object fills what the question leaves unsaid
    lv = lv if lv is not None or len(named_lv) > 1 else fo.get("level")
    seed = seed if seed is not None else fo.get("seed")
    rep = rep if rep is not None else fo.get("repeat")
    f["level"], f["seed"], f["repeat"] = _int(lv), _int(seed), _int(rep)
    asked = None if versus else (_asked_failure(q) or (_fail_code(fo["failure"]) if fo.get("failure") else None))
    f["failure"] = _fail_code(args.get("failure")) if args.get("failure") else asked
    ok = _bool(args.get("success")) if args.get("success") not in (None, "") else None
    if q and not versus:
        failed, succ = bool(_FAILED_RX.search(q)), bool(_SUCCESS_RX.search(q))
        ok = False if failed and not succ else (True if succ and not failed else None)
    if f["failure"]:
        ok = False
    f["success"] = ok
    sort = str(args.get("sort") or "").strip().lower()
    if sort not in ("dist_cm", "yaw_deg", "sim_s"):
        sort = next((k for k, rx in _SORTS if re.search(rx, q, re.I)), "dist_cm")
    f["sort"] = sort
    order = str(args.get("order") or "").lower()
    f["asc"] = order == "asc" or (order != "desc" and bool(_ASC_RX.search(q)))
    # conditions: successes out of the repeats
    pk = args.get("passed")
    if q and re.search(r"hỏng (cả|hết|toàn bộ) (3|ba)|không (lượt|lần) nào thành công|failed (all|every) (3|three)|none of the (3|three)", q, re.I):
        pk = 0
    elif q and re.search(r"thành công (cả|hết) (3|ba)|passed (all|every) (3|three)|all (3|three) (repeats )?(passed|succeeded)", q, re.I):
        pk = 3
    f["passed"] = _int(pk)
    f["limit"] = _int(m.group(1)) if q and (m := _LIMIT_RX.search(q)) else None
    return f


_SCHEME_RX = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.I)
VIDEO_SIDES = ("left", "right")
VIDEO_NOTE = ("link video để người dùng tự xem; trợ lý không xem video, chỉ đọc số của lượt",
              "video links are for the user to watch; the assistant does not watch videos, it reads the rollout's numbers")  # fmt: skip


def videos(r: dict[str, Any], holds: _Holds) -> dict[str, str]:
    """The media links of a rollout (``rollout.video: {left, right}``, design 0.3 §7): only for a
    run whose result is shown, only links of the console itself (no scheme, no "//", no ".."); none
    when the index has no ``video`` key."""
    v = r.get("video")
    if not isinstance(v, dict) or not holds.shown(r.get("run")):
        return {}
    out: dict[str, str] = {}
    for side in VIDEO_SIDES:
        u = v.get(side)
        if isinstance(u, str) and u.strip() and not _SCHEME_RX.match(u.strip()) and ".." not in u:
            out[side] = u.strip()
    return out


def _rollout_row(say: Say, r: dict[str, Any], rid: str, steps: list[str], holds: _Holds, ep: bool = False) -> str:
    vid = videos(r, holds)
    return row("ROLLOUT", [
        ("run", r.get("run")), ("ep", r.get("ep") if ep else None), ("level", r.get("level")), ("seed", r.get("seed")), ("repeat", r.get("repeat")),
        ("success", say.yes(r.get("success"))), ("failure", _word(say, FAIL, r.get("failure"))),
        ("dist_cm", _num(say, r.get("dist_cm"))), ("yaw_deg", _num(say, r.get("yaw_deg"))), ("sim_s", _num(say, r.get("sim_s"))),
        ("failed_step", _word(say, STEP, _first_failed(r.get("steps"), steps))), ("link", _link(rid, r.get("level"), r.get("seed"))),
        ("video_left", vid.get("left")), ("video_right", vid.get("right")),
    ])  # fmt: skip


def _band_name(say: Say, lo: float | None, hi: float | None) -> str:
    if lo is None:
        return f"≤ {say.num(hi, 1)} cm".replace(",0 ", " ").replace(".0 ", " ")
    if hi is None:
        return f"> {say.num(lo, 1)} cm".replace(",0 ", " ").replace(".0 ", " ")
    return f"{say.num(lo, 1)}–{say.num(hi, 1)} cm".replace(",0–", "–").replace(".0–", "–").replace(",0 ", " ").replace(".0 ", " ")


def distance_bands(say: Say, rows: list[dict[str, Any]], run: Any = None) -> list[str]:
    """DISTANCE_BAND rows (≤ 5 / 5–7,5 / 7,5–10 / > 10 cm, adding up to n), DISTANCE_WITHIN
    (≤ 5, ≤ 7,5, ≤ 10 cm), and the rollouts without a distance. Every rollout counts, a success
    too: the distance is where the tray ended, not the verdict."""
    out: list[str] = []
    d = [(r.get("dist_cm"), bool(r.get("success"))) for r in rows]
    have = [(x, ok) for x, ok in d if isinstance(x, (int, float))]
    for lo, hi in BANDS:
        inb = [ok for x, ok in have if (lo is None or x > lo) and (hi is None or x <= hi)]
        out.append(row("DISTANCE_BAND", [("run", run), ("band", _band_name(say, lo, hi)), ("from_cm", say.num(lo, 1) if lo is not None else None),
                                         ("to_cm", say.num(hi, 1) if hi is not None else None), ("rollouts", len(inb)), ("successes", sum(inb))]))  # fmt: skip
    for t in WITHIN_CM:
        out.append(row("DISTANCE_WITHIN", [("run", run), ("within_cm", say.num(t, 1)), ("rollouts", sum(1 for x, _ in have if x <= t))]))
    std = 5.0  # the success standard of the jig round, the top of the first band
    out.append(row("DISTANCE_OUTSIDE", [("run", run), ("outside_cm", say.num(std, 1)), ("rollouts", sum(1 for x, _ in have if float(x) > std))]))
    gone = len(d) - len(have)
    out.append(row("DISTANCE_BANDS_TOTAL", [("run", run), ("rollouts", len(d)), ("with_distance", len(have)), ("without_distance", gone or None)]))
    return out


def _stats(say: Say, rows: list[dict[str, Any]], steps: list[str], run: Any) -> list[str]:
    n, k = len(rows), sum(1 for r in rows if r.get("success"))
    out = [row("STATS", [("run", run), ("rollouts", n), ("successes", k), ("failures", n - k)])]
    labels: dict[str, int] = {}
    for r in rows:
        if r.get("failure"):
            labels[str(r["failure"])] = labels.get(str(r["failure"]), 0) + 1
    for code, c in sorted(labels.items(), key=lambda kv: -kv[1]):
        far = max((float(x["dist_cm"]) for x in rows if x.get("failure") == code and isinstance(x.get("dist_cm"), (int, float))), default=None)
        out.append(row("FAILURE", [("run", run), ("failure", _word(say, FAIL, code)), ("rollouts", c), ("max_dist_cm", _num(say, far))]))
    out += distance_bands(say, rows, run)
    cells: dict[tuple[str, str, Any], int] = {}
    for r in rows:
        st = _first_failed(r.get("steps"), steps)
        if st and not r.get("success"):
            key = (str(r.get("failure") or ""), st, r.get("level"))
            cells[key] = cells.get(key, 0) + 1
    order = {s: i for i, s in enumerate(steps)}
    for (code, st, lv), c in sorted(cells.items(), key=lambda kv: (kv[0][0], order.get(kv[0][1], 99), str(kv[0][2]))):
        out.append(row("FAILED_STEP", [("run", run), ("failure", _word(say, FAIL, code) if code else None), ("step", _word(say, STEP, st)),
                                       ("level", lv), ("rollouts", c)]))  # fmt: skip
    for label, ok in ((say("thành công", "success"), True), (say("hỏng", "failure"), False)):
        t = [float(r["sim_s"]) for r in rows if bool(r.get("success")) == ok and isinstance(r.get("sim_s"), (int, float))]
        if t:
            out.append(row("SIM_TIME", [("run", run), ("outcome", label), ("rollouts", len(t)), ("mean_s", say.num(statistics.mean(t), 1)),
                                        ("median_s", say.num(statistics.median(t), 1)), ("max_s", say.num(max(t), 1))]))  # fmt: skip
    for code in sorted(labels, key=lambda c: -labels[c]):
        t = [float(r["sim_s"]) for r in rows if r.get("failure") == code and isinstance(r.get("sim_s"), (int, float))]
        if t:
            out.append(row("SIM_TIME_BY_FAILURE", [("run", run), ("failure", _word(say, FAIL, code)), ("rollouts", len(t)),
                                                   ("mean_s", say.num(statistics.mean(t), 1)), ("max_s", say.num(max(t), 1))]))  # fmt: skip
    dist = [float(r["dist_cm"]) for r in rows if isinstance(r.get("dist_cm"), (int, float))]
    yaw = [float(r["yaw_deg"]) for r in rows if isinstance(r.get("yaw_deg"), (int, float))]
    if dist or yaw:
        out.append(row("SPREAD", [("run", run), ("dist_p50_cm", _num(say, _quantile(dist, 0.5))), ("dist_p90_cm", _num(say, _quantile(dist, 0.9))),
                                  ("yaw_p50_deg", _num(say, _quantile(yaw, 0.5))), ("yaw_p90_deg", _num(say, _quantile(yaw, 0.9)))]))  # fmt: skip
    return out


def _shown_rollouts(j: dict[str, Any], holds: _Holds) -> list[dict[str, Any]]:
    return [r for r in j.get("rollouts") or [] if isinstance(r, dict) and holds.shown(r.get("run"))]


def rollouts(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """Every rollout of the jig round, filtered and sorted, at most 30 rows, with statistics on
    the whole filtered set."""
    say = Say(ctx.get("lang"))
    scope = _jig_scope(args, ctx, "per-rollout rows")
    if not isinstance(scope, tuple):
        return scope
    j, rid = scope
    holds = _Holds()
    steps = [str(s) for s in j.get("steps") or []]
    pool = _shown_rollouts(j, holds)
    runs = _runs_wanted(args, ctx, {str(r.get("run")) for r in j.get("rollouts") or []} | holds.held)
    for r in runs:
        if (held := _hold_answer(say, r, holds, rid)) is not None:
            return held
    f = _filters(args, ctx)
    # the scope the user named (run, level, seed, repeat), then the outcome filter on it: a count of
    # failures is read against its scope ("31/90 lượt hỏng ở mức 2"), never as k/k (Website, 29/11)
    in_scope = [r for r in pool if (not runs or r.get("run") in runs) and (f["level"] is None or r.get("level") == f["level"])
             and (f["seed"] is None or r.get("seed") == f["seed"]) and (f["repeat"] is None or r.get("repeat") == f["repeat"])]  # fmt: skip
    sel = [r for r in in_scope if (f["failure"] is None or r.get("failure") == f["failure"])
           and (f["success"] is None or bool(r.get("success")) == f["success"])]  # fmt: skip
    by_outcome = f["failure"] is not None or f["success"] is not None
    key = f["sort"]
    ranked = sorted((r for r in sel if isinstance(r.get(key), (int, float))), key=lambda r: float(r[key]), reverse=not f["asc"])
    ranked += [r for r in sel if not isinstance(r.get(key), (int, float))]
    limit = to_int(args.get("limit") or f["limit"], MAX_ROWS, 1, MAX_ROWS)
    run_label = ",".join(runs) if runs else ",".join(sorted({str(r.get("run")) for r in pool})) or None
    head = row("ROLLOUTS", [("round", rid), ("run", run_label), ("level", f["level"]), ("seed", f["seed"]), ("repeat", f["repeat"]),
                            ("failure", _word(say, FAIL, f["failure"])),
                            ("success", None if f["success"] is None else say.yes(f["success"])),
                            ("matching", len(sel)), ("scope_rollouts", len(in_scope) if by_outcome else None), ("of_rollouts", len(pool)),
                            ("listed", min(limit, len(sel))), ("sorted_by", f"{key} {'asc' if f['asc'] else 'desc'}")])  # fmt: skip
    # the statistics first (a long answer is cut at its end), then the rows
    lines = [head, *_stats(say, sel, steps, run_label)]
    if by_outcome:
        # STATS on the scope without the outcome filter; the other rows stay on the filtered set
        k = sum(1 for r in in_scope if r.get("success"))
        lines[1] = row("STATS", [("run", run_label), ("level", f["level"]), ("seed", f["seed"]), ("repeat", f["repeat"]),
                                 ("rollouts", len(in_scope)), ("successes", k), ("failures", len(in_scope) - k), ("matching", len(sel)),
                                 ("matching_is", say("số lượt khớp bộ lọc, trong rollouts của phạm vi", "rollouts that match the filter, out of the scope's rollouts"))])  # fmt: skip
    if len(sel) != len(pool):
        mine = [r for r in pool if not runs or r.get("run") in runs]
        lines += [x.replace("DISTANCE_BAND |", "DISTANCE_BAND_ALL |", 1).replace("DISTANCE_WITHIN |", "DISTANCE_WITHIN_ALL |", 1)
                  for x in distance_bands(say, mine, run_label) if not x.startswith("DISTANCE_BANDS_TOTAL")]  # fmt: skip
    lines.append(row("NOTE", [("distance", say("khoảng cách từ khay tới đích lúc kết thúc, đo ở mọi lượt, cả lượt thành công",
                                                "the distance of the tray from its target at the end, measured on every rollout, a success too")),
                              ("bands", say("DISTANCE_BAND trên tập đã lọc; DISTANCE_BAND_ALL trên mọi lượt của run", "DISTANCE_BAND on the filtered set; DISTANCE_BAND_ALL on every rollout of the run")
                               if len(sel) != len(pool) else None),
                              ("repeat", say("lượt lặp đánh số 0, 1, 2", "repeats are numbered 0, 1, 2")),
                              ("link", say("link mở trang theo dõi của điều kiện (mức, seed)", "the link opens the follow page of the condition (level, seed)")),
                              ("video", say(*VIDEO_NOTE) if any(videos(r, holds) for r in ranked[:limit]) else None)]))  # fmt: skip
    lines += [_rollout_row(say, r, rid, steps, holds) for r in ranked[:limit]]
    if not sel:
        lines.append(row("MISSING", [("missing", say("không lượt nào khớp bộ lọc", "no rollout matches the filters"))]))
    ui_rows = [{"run": r.get("run"), "level": r.get("level"), "seed": r.get("seed"), "repeat": r.get("repeat"), "success": say.yes(r.get("success")),
                "failure": _word(say, FAIL, r.get("failure")), "dist_cm": _num(say, r.get("dist_cm")), "yaw_deg": _num(say, r.get("yaw_deg")),
                "sim_s": _num(say, r.get("sim_s")), "failed_step": _word(say, STEP, _first_failed(r.get("steps"), steps))} for r in ranked[:limit]]  # fmt: skip
    ui = table(say("Các lượt thi", "Rollouts"), cols("run", "level", "seed", "repeat", "success", "failure", "dist_cm", "yaw_deg", "sim_s", "failed_step"),
               ui_rows, total=len(sel), link=f"#/follow?round={rid}", row_link=f"#/follow?round={rid}&level={{level}}&seed={{seed}}")  # fmt: skip
    out = result(ui, "\n".join(lines))
    out["model"] = cap("\n".join(lines), ROOM)
    out["round"] = rid
    out["sources"] = _sources(j.get("doc"))
    return out


def rollout_get(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """One rollout by ``ep`` (``M/l2-s1000107-r1``) or run, level, seed and repeat: the time each
    step latched, the step it failed at, distance, yaw, tray height and its link."""
    say = Say(ctx.get("lang"))
    scope = _jig_scope(args, ctx, "per-rollout rows")
    if not isinstance(scope, tuple):
        return scope
    j, rid = scope
    holds = _Holds()
    steps = [str(s) for s in j.get("steps") or []]
    q = str(ctx.get("question") or "")
    ep = str(args.get("ep") or "").strip() or ((m.group(1)) if (m := _EP_RX.search(q)) else "")
    runs = _runs_wanted(args, ctx, {str(r.get("run")) for r in j.get("rollouts") or []} | holds.held)
    if ep:
        runs = [ep.split("/", 1)[0]]
    for name in runs:
        if (held := _hold_answer(say, name, holds, rid)) is not None:
            return held
    f = _filters(args, ctx)
    pool = _shown_rollouts(j, holds)
    if ep:
        hit = [r for r in pool if str(r.get("ep")) == ep]
    else:
        rep = f["repeat"] if f["repeat"] is not None else 0
        hit = [r for r in pool if (not runs or r.get("run") in runs) and r.get("level") == f["level"] and r.get("seed") == f["seed"] and r.get("repeat") == rep]
    if len(hit) != 1:
        return fail("Give ep (e.g. M/l2-s1000107-r1) or run, level, seed and repeat of one rollout.")
    r = hit[0]
    lines = [_rollout_row(say, r, rid, steps, holds, ep=True), row("TRAY", [("run", r.get("run")), ("ep", r.get("ep")), ("tray_z_m", _num(say, r.get("tray_z"), 3))])]
    if videos(r, holds):
        lines.append(row("VIDEO", [("ep", r.get("ep")), ("note", say(*VIDEO_NOTE))]))
    flags, latch = r.get("steps") or [], r.get("latch_t") or []
    for i, st in enumerate(steps):
        ok = flags[i] if i < len(flags) else None
        t = latch[i] if i < len(latch) else None
        lines.append(row("STEP", [("ep", r.get("ep")), ("step", _word(say, STEP, st)), ("order", i + 1),
                                  ("passed", None if ok is None else say.yes(ok)), ("latched_at_s", _num(say, t))]))  # fmt: skip
    ui_rows = [{"step": _word(say, STEP, st), "passed": say.yes(flags[i]) if i < len(flags) else None,
                "latched_at_s": _num(say, latch[i]) if i < len(latch) else None} for i, st in enumerate(steps)]  # fmt: skip
    ui = table(str(r.get("ep")), cols("step", "passed", "latched_at_s"), ui_rows, link=_link(rid, r.get("level"), r.get("seed")))
    out = result(ui, "\n".join(lines))
    out["round"] = rid
    return out


# ------------------------------------------------------------------ conditions
def conditions(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """The conditions (seeds) of the jig round, hardest first: successes of the three repeats,
    the main failure, mean distance and yaw, the link; and the spread of successes by level."""
    say = Say(ctx.get("lang"))
    scope = _jig_scope(args, ctx, "per-condition rows")
    if not isinstance(scope, tuple):
        return scope
    j, rid = scope
    holds = _Holds()
    all_c = [c for c in j.get("conditions") or [] if isinstance(c, dict) and holds.shown(c.get("run"))]
    runs = _runs_wanted(args, ctx, {str(c.get("run")) for c in j.get("conditions") or []} | holds.held)
    for r in runs:
        if (held := _hold_answer(say, r, holds, rid)) is not None:
            return held
    f = _filters(args, ctx)
    pk_i = f["passed"]
    sel = [c for c in all_c if (not runs or c.get("run") in runs) and (f["level"] is None or c.get("level") == f["level"])
           and (f["seed"] is None or c.get("seed") == f["seed"]) and (pk_i is None or c.get("pass_k") == pk_i)
           and (f["failure"] is None or any((t or {}).get("failure") == f["failure"] for t in c.get("trials") or []))]  # fmt: skip
    sel.sort(key=lambda c: (c.get("pass_k") if isinstance(c.get("pass_k"), int) else 99, -float(c.get("dist_cm_mean") or 0)))
    limit = to_int(args.get("limit"), MAX_ROWS, 1, 60)
    run_label = ",".join(runs) if runs else ",".join(sorted({str(c.get("run")) for c in all_c})) or None
    lines = [row("CONDITIONS", [("round", rid), ("run", run_label), ("level", f["level"]), ("failure", _word(say, FAIL, f["failure"])),
                                ("passed", pk_i), ("matching", len(sel)), ("of_conditions", len(all_c)), ("listed", min(limit, len(sel))),
                                ("sorted_by", say("khó nhất trước (ít lượt thành công, lệch xa)", "hardest first (fewest successes, farthest)"))])]  # fmt: skip
    # the spread of successes by level, on the whole filtered set; checked against repeat_dist
    dist = next((o.get("repeat_dist") for o in j.get("outcomes") or [] if isinstance(o, dict) and (not runs or o.get("run") in runs)
                 and holds.shown(o.get("run"))), None)  # fmt: skip
    for lv in sorted({c.get("level") for c in sel}, key=str):
        here = [c for c in sel if c.get("level") == lv]
        n_rep = max((int(c.get("n_rep") or 0) for c in here), default=3) or 3
        counts = [sum(1 for c in here if c.get("pass_k") == k) for k in range(n_rep, -1, -1)]
        ref = (dist or {}).get(str(lv)) if isinstance(dist, dict) else None
        same = None if not isinstance(ref, list) or f["failure"] or f["seed"] or pk_i is not None else say.yes(list(ref) == counts)
        lines.append(row("PASS_SPREAD", [("run", run_label), ("level", lv), ("conditions", len(here)), ("repeats", n_rep),
                                         ("succeeded_in_all", counts[0]), ("succeeded_in_two", counts[1] if len(counts) > 1 else None),
                                         ("succeeded_in_one", counts[2] if len(counts) > 2 else None),
                                         ("succeeded_in_none", counts[-1]), ("matches_repeat_dist", same)]))  # fmt: skip
    # where a failure label concentrates: rollouts with it and conditions it hit, by level
    hits: dict[tuple[Any, str], list[int]] = {}
    for c in sel:
        per = [str((t or {}).get("failure")) for t in c.get("trials") or [] if (t or {}).get("failure")]
        for code in set(per):
            hits.setdefault((c.get("level"), code), []).append(per.count(code))
    for (lv, code), ks in sorted(hits.items(), key=lambda kv: (str(kv[0][0]), -sum(kv[1]))):
        if f["failure"] and code != f["failure"]:
            continue
        lines.append(row("TRIAL_FAILURES", [("run", run_label), ("level", lv), ("failure", _word(say, FAIL, code)), ("rollouts", sum(ks)),
                                            ("conditions", len(ks)), ("conditions_with_2_or_more", sum(1 for k in ks if k >= 2) or None)]))  # fmt: skip
    for c in sel[:limit]:
        fails = [str((t or {}).get("failure")) for t in c.get("trials") or [] if (t or {}).get("failure")]
        lines.append(row("CONDITION", [("run", c.get("run")), ("level", c.get("level")), ("seed", c.get("seed")), ("passed", c.get("pass_k")),
                                       ("repeats", c.get("n_rep")), ("top_failure", _word(say, FAIL, c.get("top_failure"))),
                                       ("failures", ", ".join(_word(say, FAIL, x) or x for x in fails) or None),
                                       ("dist_cm_mean", _num(say, c.get("dist_cm_mean"))), ("yaw_deg_mean", _num(say, c.get("yaw_deg_mean"))),
                                       ("link", _link(rid, c.get("level"), c.get("seed")))]))  # fmt: skip
    if not sel:
        lines.append(row("MISSING", [("missing", say("không điều kiện nào khớp bộ lọc", "no condition matches the filters"))]))
    ui_rows = [{"run": c.get("run"), "level": c.get("level"), "seed": c.get("seed"), "passed": f"{c.get('pass_k')}/{c.get('n_rep')}",
                "top_failure": _word(say, FAIL, c.get("top_failure")), "dist_cm_mean": _num(say, c.get("dist_cm_mean")),
                "yaw_deg_mean": _num(say, c.get("yaw_deg_mean"))} for c in sel[:limit]]  # fmt: skip
    ui = table(say("Các điều kiện thi", "Conditions"), cols("run", "level", "seed", "passed", "top_failure", "dist_cm_mean", "yaw_deg_mean"),
               ui_rows, total=len(sel), link=f"#/follow?round={rid}", row_link=f"#/follow?round={rid}&level={{level}}&seed={{seed}}")  # fmt: skip
    out = result(ui, "\n".join(lines))
    out["model"] = cap("\n".join(lines), ROOM)
    out["round"] = rid
    out["sources"] = _sources(j.get("doc"))
    return out


# ------------------------------------------------------------------ train_log
_METRIC_RX = re.compile(r"^wandb:\s+([\w./-]+)\s+(-?\d+(?:\.\d+)?(?:e-?\d+)?)\s*$")
_MORE_RX = re.compile(r"^wandb:\s+\+(\d+)\s*\.\.\.")
_END_RX = re.compile(r"(\d+)/(\d+)\s*\[([\d:]+)<[^,\]]*,\s*([\d.]+)it/s(?:,\s*loss=([\d.]+))?")
_EXIT_RX = re.compile(r"train exit (\d+)")


def _train_entries() -> list[tuple[str, dict[str, Any], str]]:
    """(round, entry, kind) of every training entry: the jig round's runs, then round 1's."""
    s = story()
    j = s.get("jig") or {}
    out = [(str(j.get("round") or ""), e, "jig") for e in j.get("runs") or [] if isinstance(e, dict) and e.get("branch")]
    pair = next((str(r.get("id")) for r in manifest().get("rounds") or [] if isinstance(r, dict)
                 and any(k in (r.get("index") or []) for k in ("story.pair", "story.runs"))), "")  # fmt: skip
    out += [(pair, e, "pair") for e in s.get("runs") or [] if isinstance(e, dict) and e.get("branch")]
    return out


def _tail_of(run: str, entry: dict[str, Any], kind: str) -> list[str] | None:
    """The log tail of this run: ``jig.train_log_tail`` for ``jig.log_run``; ``story.train_log_tail``
    when it names the run's job."""
    s = story()
    j = s.get("jig") or {}
    if kind == "jig" and str(j.get("log_run") or "") == run and isinstance(j.get("train_log_tail"), list):
        return [str(x) for x in j["train_log_tail"]]
    tail = s.get("train_log_tail")
    job = str(entry.get("job") or "")
    if isinstance(tail, list) and job and any(job in str(x) for x in tail):
        return [str(x) for x in tail]
    return None


def _vm_phases(run: str, entry: dict[str, Any], kind: str) -> Any:
    if isinstance(entry.get("vm_phases"), dict):
        return entry["vm_phases"]
    s = story()
    j = s.get("jig") or {}
    if kind == "jig" and str(j.get("log_run") or "") == run:
        return j.get("vm_phases")
    ph = s.get("vm_phases")
    if isinstance(ph, dict) and any(norm(k).endswith(norm(run)) for k in ph if k.startswith("setup")):
        return ph
    return None


def _sample(pts: list[tuple[float, float]], k: int) -> list[tuple[float, float]]:
    if len(pts) <= k:
        return pts
    idx = sorted({round(i * (len(pts) - 1) / (k - 1)) for i in range(k)})
    return [pts[i] for i in idx]


def _flat_from(pts: list[tuple[float, float]]) -> int | None:
    """The first step from which the mean loss of every tenth of the steps stays within 25 % of
    the last tenth's mean (FLAT_BAND); None for a short curve."""
    if len(pts) < 20:
        return None
    top = pts[-1][0]
    tenths = [[v for s, v in pts if i * top / 10 <= s < (i + 1) * top / 10 or (i == 9 and s == top)] for i in range(10)]
    means = [sum(t) / len(t) if t else None for t in tenths]
    last = means[-1]
    if not last:
        return None
    for i in range(10):
        rest = [m for m in means[i:] if m is not None]
        if rest and all(abs(m - last) <= FLAT_BAND * last for m in rest):
            return int(round(i * top / 10, -2)) if top >= 1000 else int(i * top / 10)
    return None


def train_log(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """The training log of one run: the loss sampled to ≤ 20 points, the eval/err metrics at the
    end of the W&B log, speed, VM phases and GPU. The loss never measures the result."""
    say = Say(ctx.get("lang"))
    holds = _Holds()
    entries = [(rid, e, kind) for rid, e, kind in _train_entries() if holds.trained(str(e.get("branch")))]
    have = {str(e.get("branch")) for _, e, _ in entries}
    want = str(args.get("run") or "").strip()
    if not want:
        named = sorted(r for r in runs_named(ctx.get("question")) if r in have)
        if not named and (fr := _focus_run(ctx, have)):
            named = [fr]
        cur = round_named(ctx.get("question"), ctx.get("round"))
        mine = [str(e.get("branch")) for rid, e, kind in entries if rid == cur and _tail_of(str(e.get("branch")), e, kind)]
        want = (named or mine or [str(story().get("jig", {}).get("log_run") or "")])[0]
    if holds.hidden.run(want):
        text = say(*NOT_PRESENTED)
        out = result({"type": "text", "text": text}, row("HELD", [("result", text)]))
        out["answer"] = text
        return out
    hit = next(((rid, e, kind) for rid, e, kind in entries if str(e.get("branch")) == want or norm(e.get("branch")) == norm(want)), None)
    if hit is None:
        return fail(f"No training log of run '{want}' in the index.", sorted(have))
    rid, e, kind = hit
    run = str(e.get("branch"))
    sess = _session_of(e, story()) or {}
    st, mx = e.get("step"), e.get("max_steps")
    done_n = st + 1 if isinstance(st, int) else e.get("ckpt_step")
    lines = [row("TRAIN_LOG", [("round", rid), ("run", run), ("steps", f"{done_n}/{mx}" if done_n is not None and mx else None),
                               ("machine", "Colab" if sess.get("gpu") else None), ("gpu", sess.get("gpu")),
                               ("steps_per_s", _num(say, e.get("steps_per_s"))), ("samples_per_s", _num(say, e.get("samples_per_s"))),
                               ("global_batch", e.get("global_batch_size")), ("vram_max_gb", _num(say, e.get("vram_max"))),
                               ("train_episodes", e.get("episodes"))])]  # fmt: skip
    lines.append(row("PHASES", [("run", run), *_phases(say, _vm_phases(run, e, kind), done_n, e.get("steps_per_s"))]))
    pts = _points(e.get("loss"))
    shown = _sample(pts, LOSS_POINTS)
    for s_, v in shown:
        lines.append(row("LOSS", [("run", run), ("step", int(s_)), ("value", _num(say, v, 4))]))
    val = _sample(_points(e.get("val")), LOSS_POINTS)
    for s_, v in val:
        lines.append(row("VAL_LOSS", [("run", run), ("step", int(s_)), ("value", _num(say, v, 4))]))
    flat = _flat_from(pts)
    lines.append(row("LOSS_SUMMARY", [("run", run), ("logged_points", len(pts)), ("shown_points", len(shown)), *_loss(say, e.get("loss")),
                                      ("loss_last", _num(say, e.get("loss_last"), 4)), ("val_last", _num(say, e.get("val_last"), 4)),
                                      ("flat_from_step", flat),
                                      ("flat_rule", say("trung bình từng phần mười số bước nằm trong 25 % của phần mười cuối", "the mean of each tenth of the steps within 25 % of the last tenth") if flat is not None else None)]))  # fmt: skip
    tail = _tail_of(run, e, kind)
    if tail:
        for ln in tail:
            if m := _METRIC_RX.match(ln.strip()):
                lines.append(row("METRIC", [("run", run), ("name", m.group(1)), ("value", m.group(2).replace(".", ",") if say.vi else m.group(2))]))
            elif m := _MORE_RX.match(ln.strip()):
                lines.append(row("METRIC_NOTE", [("run", run), ("more_metrics_not_in_tail", int(m.group(1)))]))
        end = next((m for ln in tail if (m := _END_RX.search(ln))), None)
        ex = next((m for ln in tail if (m := _EXIT_RX.search(ln))), None)
        covered = None
        if end:
            h, mi, se = ([0, 0] + [int(x) for x in end.group(3).split(":")])[-3:]
            covered = int((3600 * h + 60 * mi + se) * float(end.group(4)))
        if end or ex:
            resumed = covered is not None and end is not None and covered < 0.9 * int(end.group(1))
            lines.append(row("LOG_END", [("run", run), ("steps_done", int(end.group(1)) if end else None), ("steps_total", int(end.group(2)) if end else None),
                                         ("elapsed", end.group(3) if end else None), ("it_per_s", _num(say, float(end.group(4))) if end else None),
                                         ("loss_at_end", _num(say, float(end.group(5)), 3) if end and end.group(5) else None),
                                         ("exit_code", int(ex.group(1)) if ex else None),
                                         ("steps_at_bar_rate", covered if resumed else None),
                                         ("bar_reading", say("thời gian × tốc độ của thanh tiến trình phủ ít bước hơn số nó đếm: thanh bắt đầu từ một checkpoint, run đã chạy tiếp sau gián đoạn",
                                                             "the bar's elapsed time at its rate covers fewer steps than it counts: it started from a checkpoint, the run was resumed")
                                          if resumed else None)]))  # fmt: skip
        lines.append(row("LOG_SOURCE", [("run", run), ("tail_lines", len(tail)), ("kind", say("cuối log W&B", "end of the W&B log"))]))
    else:
        lines.append(row("MISSING", [("run", run), ("missing", "train_log_tail")]))
    lines.append(row("READING", [("text", say(*LOSS_NOTE)), ("eval_metrics", say("eval/err trong log là sai số trên dữ liệu train lúc train, không phải kết quả thi",
                                                                                  "eval/err in the log are errors on training data during training, not the test result"))]))  # fmt: skip
    ui: dict[str, Any] = {"type": "line", "title": say(f"Loss của {run}", f"Loss of {run}"), "x_label": "step", "y_label": "loss",
                          "series": [{"name": "loss", "points": [[int(a), b] for a, b in shown]}]}  # fmt: skip
    if val:
        ui["series"].append({"name": "val", "points": [[int(a), b] for a, b in val]})
    out = result(ui, "\n".join(lines))
    out["model"] = cap("\n".join(lines), ROOM)
    out["round"] = rid
    rnd = next((r for r in manifest().get("rounds") or [] if isinstance(r, dict) and str(r.get("id")) == rid), {})
    out["sources"] = _sources(rnd.get("doc"))
    return out


# ------------------------------------------------------------------ benchmark
def benchmark(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """The reference results: the authors' checkpoint on the two-table task, the earlier eval of
    policy C before round 1, and the 60-rollout table of M beside round 1 (summary only)."""
    say = Say(ctx.get("lang"))
    holds = _Holds()
    m = manifest()
    lines: list[str] = []
    srcs: list[Any] = []
    ui_rows: list[dict[str, Any]] = []
    for t in m.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        for ev in t.get("evals") or []:
            if not isinstance(ev, dict):
                continue
            k, n = ev.get("successes"), ev.get("n")
            lines.append(row("BENCH", [("task", t.get("id")), ("task_name", say.name(t.get("name"))), ("model", say.name(t.get("model")) or None),
                                       ("eval", ev.get("id")), ("what", say.name(ev.get("label"))), ("level", ev.get("level")),
                                       ("sim_mode", ev.get("sim_mode")), ("successes", k), ("n", n), ("rate", say.frac(k, n)),
                                       ("file", ev.get("source") or ev.get("fw"))]))  # fmt: skip
            ui_rows.append({"task": t.get("id"), "what": say.name(ev.get("label")), "result": f"{k}/{n}" if n else None, "rate": say.frac(k, n)})
            srcs.append(ev.get("doc"))
            paper = ev.get("paper")
            if isinstance(paper, dict) and paper:
                lines.append(row("PAPER", [("task", t.get("id")), ("eval", ev.get("id")), *((str(a), b) for a, b in paper.items())]))
            else:
                lines.append(row("PAPER", [("task", t.get("id")), ("eval", ev.get("id")), ("missing", "paper"),
                                           ("note", say("index không có số của paper cho phép thi này", "the index has no paper figure for this eval"))]))  # fmt: skip
    pe = story().get("eval") or {}
    for lv in pe.get("levels") or []:
        if isinstance(lv, dict):
            lines.append(row("PRE_ROUND_EVAL", [("policy", pe.get("policy")), ("level", lv.get("level")), ("successes", lv.get("successes")),
                                                ("n", lv.get("n")), ("rate", say.frac(lv.get("successes"), lv.get("n"))), ("ci_95", lv.get("wilson"))]))  # fmt: skip
    if pe.get("source"):
        srcs.append(pe.get("source"))
    c60 = (story().get("jig") or {}).get("compare60") or {}
    if c60.get("n") and holds.shown(c60.get("run")):
        reps = [r.get("successes") for r in c60.get("repeats") or [] if isinstance(r.get("successes"), int)]
        earlier = [e for e in c60.get("earlier") or [] if isinstance(e, dict) and holds.shown(e.get("run"))]
        lines.append(row("COMPARE60", [("run", c60.get("run")), ("repeat", c60.get("repeat")), ("successes", c60.get("successes")), ("n", c60.get("n")),
                                       ("repeats_lowest", min(reps) if reps else None), ("repeats_highest", max(reps) if reps else None),
                                       ("earlier", ", ".join(f"{e.get('run')} {e.get('successes')}/{e.get('n')}" for e in earlier) or None),
                                       ("more", "compare_runs_60")]))  # fmt: skip
        lines.append(row("SIDE_BY_SIDE", [("text", say(*SIDE_BY_SIDE))]))
        srcs.append(c60.get("earlier_doc"))
    if not lines:
        return fail("The index has no benchmark result (tasks[*].evals, story.eval, story.jig.compare60).")
    ui = table(say("Kết quả chuẩn", "Benchmarks"), cols("task", "what", "result", "rate"), ui_rows, link="#/tasks")
    out = result(ui, "\n".join(lines))
    out["sources"] = _sources(*srcs)
    return out


# ------------------------------------------------------------------ run_card
def _run_spec(run: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for rnd in manifest().get("rounds") or []:
        for x in (rnd or {}).get("runs") or []:
            if isinstance(x, dict) and str(x.get("id")) == run:
                return rnd, x
    return None


def parts_used(ds: str) -> list[tuple[str, str, list[int]]]:
    """(kind, story, sizes) of the parts a train set really used, from its card: full episodes of
    a release and segment cuts of a subset cut, grouped by the story that made them (M: DA-41
    356 + 142 full jig2 episodes, DA-46 377 + 162 place cuts). Empty without a card."""
    from .tools_data import _card, _catalog_id

    rows_ = {r["id"]: r for r in catalog().get("rows", []) if isinstance(r, dict) and r.get("id")}
    cid = _catalog_id(ds) or ds
    c = (_card(cid) if cid in rows_ else None) or {}
    used: dict[tuple[str, str], list[int]] = {}
    for part in (c.get("lineage") or {}).get("parts") or []:
        rel = _catalog_id((part or {}).get("release"))
        if rel and isinstance(part.get("n"), int):
            r = rows_.get(rel) or {}
            kind = "full" if r.get("kind") == "release" else "cut"
            used.setdefault((kind, str(r.get("story") or "")), []).append(int(part["n"]))
    return [(kind, st, ns) for (kind, st), ns in used.items()]


def data_used_rows(say: Say, run: str, ds: str) -> list[str]:
    """DATA_USED rows: what the run trained on by kind and story, beside the batch the story made
    (the batch is larger: 568 kept by DA-41, of which M used 498)."""
    from .tools_data import _catalog_id

    cid = _catalog_id(ds) or ds
    tl = [e for e in story().get("timeline") or [] if isinstance(e, dict)]
    out = []
    for kind, st, ns in parts_used(ds):
        batch = next((e for e in tl if e.get("story") == st), None)
        out.append(row("DATA_USED", [("run", run), ("train_set", cid), ("kind", say("episode đầy đủ", "full episodes") if kind == "full" else say("bản cắt đoạn", "segment cuts")),
                                     ("story", st or None), ("episodes", sum(ns)), ("parts", " + ".join(str(x) for x in ns)),
                                     ("batch", say.name((batch or {}).get("result")) or None)]))  # fmt: skip
    return out


def _data_rows(say: Say, run: str, ds: str, ctx: dict[str, Any]) -> list[str]:
    """The train set of a run: its card rows, then the parts it really used (``data_used_rows``)."""
    from .tools_data import _catalog_id, card_rows

    cid = _catalog_id(ds) or ds
    if cid not in {r.get("id") for r in catalog().get("rows", []) if isinstance(r, dict)}:
        return [row("DATA", [("run", run), ("train_set", ds), ("missing", "catalog row")])]
    return card_rows(cid, ctx) + data_used_rows(say, run, ds)


def run_card(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """One run end to end: its train set (the parts really used, QA), its training (steps, GPU,
    CU, loss trend), its test (headline, by level, the place step), failures, cost and sources."""
    say = Say(ctx.get("lang"))
    holds = _Holds()
    s = story()
    j = s.get("jig") or {}
    want = str(args.get("run") or "").strip()
    if not want:
        named = [r for r in sorted(runs_named(ctx.get("question"))) or [str(_focus(ctx).get("run") or "")] if r]
        want = (named or [str(j.get("featured") or j.get("log_run") or "")])[0]
    if holds.hidden.run(want):
        text = say(*NOT_PRESENTED)
        out = result({"type": "text", "text": text}, row("HELD", [("result", text)]))
        out["answer"] = text
        return out
    spec = _run_spec(want)
    if spec is None:
        return fail(f"No run '{want}' in the rounds of the index.")
    rnd, x = spec
    rid = str(rnd.get("id"))
    lines = [row("RUN_CARD", [("run", want), ("round", rid), ("role", say.role(x.get("role"))), ("train_set", x.get("train_set")),
                              ("scene", say.scene(rnd.get("scene")))])]  # fmt: skip
    srcs: list[Any] = [rnd.get("doc")]
    if x.get("train_set"):
        lines += _data_rows(say, want, str(x["train_set"]), ctx)
    # training: the jig round's run or round 1's
    entry = next((e for e in (j.get("runs") or []) + (s.get("runs") or []) if isinstance(e, dict) and e.get("branch") == want), None)
    if entry:
        sess = _session_of(entry, s) or {}
        st = entry.get("step")
        done_n = st + 1 if isinstance(st, int) else entry.get("ckpt_step")
        lines.append(row("TRAIN", [("run", want), ("steps", f"{done_n}/{entry.get('max_steps')}" if done_n is not None else None),
                                   ("gpu", sess.get("gpu")), ("steps_per_s", _num(say, entry.get("steps_per_s"))), *_loss(say, entry.get("loss")),
                                   ("more", "train_log")]))  # fmt: skip
    cost = j.get("cost") if j.get("round") == rid else None
    if isinstance(cost, dict):
        for part in ("train", "eval"):
            c = cost.get(part) or {}
            if c.get("cu") is not None:
                lines.append(row("COST", [("run", want), ("part", part), ("story", c.get("story")), ("cu", _num(say, c.get("cu"))),
                                          ("usd", _num(say, c.get("usd"))), ("kind", c.get("measure_kind"))]))  # fmt: skip
                srcs.append((c.get("doc") or {}).get("source"))
    # the test: never for a held run
    if want in holds.held:
        lines.append(row("RESULT", [("run", want), ("result", say(*WITHHELD))]))
    else:
        ev = next((e for e in j.get("evals") or [] if isinstance(e, dict) and e.get("run") == want), None) if j.get("round") == rid else None
        if ev:
            h = ev.get("headline") or {}
            lines.append(row("RESULT", [("run", want), ("round", rid), ("successes", h.get("successes")), ("n", h.get("n")),
                                        ("rate", say.frac(h.get("successes"), h.get("n"))), ("ci_95", say.ci(h.get("ci"))),
                                        ("conditions", h.get("conditions")), ("more", "round_report")]))  # fmt: skip
            for lv, v in sorted((ev.get("levels") or {}).items()):
                lines.append(row("RESULT_LEVEL", [("run", want), ("level", lv), ("successes", v.get("successes")), ("n", v.get("n")),
                                                  ("rate", say.frac(v.get("successes"), v.get("n"))), ("ci_95", say.ci(v.get("ci")))]))  # fmt: skip
            sp = (h.get("step_pass") or {}).get("place")
            if sp is not None:
                lines.append(row("PLACE_STEP", [("run", want), ("passed", say.rate(sp)), ("ci_95", say.ci((h.get("step_ci") or {}).get("place")))]))
            fails = h.get("failures") or {}
        else:
            pr = next((r for r in (s.get("pair") or {}).get("runs") or [] if isinstance(r, dict) and r.get("run") == want), None)
            fails = (pr or {}).get("failures") or {}
            if pr:
                lines.append(row("RESULT", [("run", want), ("round", rid), ("successes", pr.get("successes")), ("n", pr.get("n")),
                                            ("rate", say.frac(pr.get("successes"), pr.get("n"))), ("ci_95", say.ci(pr.get("wilson")))]))  # fmt: skip
        for code, c in sorted(fails.items(), key=lambda kv: -int(kv[1] or 0)):
            lines.append(row("FAILURE", [("run", want), ("failure", _word(say, FAIL, code)), ("rollouts", c)]))
    lines.append(row("READING", [("text", say(*LOSS_NOTE)), ("more", "rollouts, conditions, train_log, failure_table")]))
    out = result({"type": "text", "text": "\n".join(lines[:1])}, "\n".join(lines))
    out["model"] = cap("\n".join(lines), ROOM)
    out["round"] = rid
    out["sources"] = _sources(*srcs)
    return out
