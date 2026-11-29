"""``story.json · jig``: the round on the jig scene (``tray-jig-r1``, story DA-53).

The round is the one of ``seed/tasks.yaml`` listing ``story.jig``; without it the block is ``{}``.
Its eval numbers are **copied** from the ``results.json`` that
``python -m flywheel_psi0.tray.eval_results ... --repeats 3 --json results.json`` writes beside
each run's outcome folder (shape of ``eval_results.py`` at commit 2b67d2ba, 26/11/2026). The
console never recomputes a rate or an interval (the console imports no adapter; import-linter
"Console reads files, never lanes or adapters"). The index only compares a copied CI lower bound
with a threshold declared in ``tasks.yaml`` and writes a code ("met", "not_met", "better",
"worse", "not_distinguished"); the sentences are the pages'. Words that compare these runs with the
DA-34 runs are never written here (rule 4 of ``jig-m-rules``).

Shape::

    jig = {
      "round": "tray-jig-r1", "scene": "jig2", "doc": ..., "source": "seed/tasks.yaml ...",
      "rules": {whole_task, per_level, place, read_at, source{vi,en}},   # from tasks.yaml
      "eval_set": {"path", "conditions_sha256", "sha_ok"}, "rollouts_expected", "scorer_version",
      "runs": [train entries in manifest order (story.round_runs)],
      "log_run": the run id whose VM log the two next keys are (None without one),
      "train_log_tail": [...], "vm_phases": {...},
      "evals": [one per shown run, manifest order:
        {"run", "role", "status": "ready" | "missing" | "blocked" | "withheld",
         "results_source": "fwdata/<outcome>/results.json",
         "command": results_cmd                 # only when "missing"
         "problems": [codes, e.g. "rollouts 179 != 180"],
         "headline": {n, conditions, successes, p, ci, wilson, wilson_method, failures,
                      step_pass},               # copied verbatim
         "levels": {"1": {...same...}, "2": {...}},
         "place": {"p", "successes", "n", "ci"},   # headline step_pass.place; ci copied from
                                                    # headline.step_ci.place, else None
         "bootstrap_seed", "scorer_version", "plan_mismatch",
         "readings": [{"rule": "1", "scope": "whole_task", "threshold", "lower", "verdict"},
                      {"rule": "2", "scope": "level", "level": "1", ...}, {... "level": "2"},
                      {"rule": "3", "scope": "place", "threshold", "lower",
                       "verdict", "why": "no_ci" when results.json has no place CI}]}],
      "paired": None when the variant or the baseline is hidden, else
                {"variant", "baseline", "status", "source", "command" (when missing), "problems",
                 "headline", "by_level",         # copied from paired.repeats of the variant
                 "readings": [{"rule": "n2", "scope": "whole_task", "diff", "ci", "ci_vs_0",
                               "verdict": "better" | "worse" | "not_distinguished" | None},
                              {"rule": "n3", "scope": "level", "level": "2", ...}]},
      "featured": after_round's run id if shown and its eval is ready, else the baseline's if
                  ready, else None,
      # descriptive, from the runs' outcome folders (scores.jsonl, outcomes.jsonl): no interval
      "steps", "outcomes": [per run: counts, step pass, repeat spread, relaxed placement,
                  "repeats": [{"repeat", "n", "successes", "levels": {"1": {n, successes}}}]
                  (absent unless outcomes.jsonl matches scores.jsonl one to one by episode_id)],
      "rollouts", "conditions", "live_evals", "agentqa", "cuts", "m_cut",
      # a rollout (and its condition's trial) of a run with ``videos`` in tasks.yaml carries
      # ``video: {left, right}`` (``/evalmedia/<run>/<i>/<side>`` URLs) when its (level, seed,
      # repeat) has one row in the manifest with the same outcome; the outcome row gets
      # ``videos: {source, rows, matched}``
      "next_cut", "n_ckpt_done",          # of the after-round run; None when it is hidden
      "active_sessions",
      "compare60": the 60-rollout table (``compare60``; set by ``story.build``), or None,
    }

Runs in the round's ``withhold_runs`` (Hiếu, 28/11/2026: run N) are never written: no eval, train
entry, outcome row, rollout, condition, cut, log, paired block, live eval watcher or Colab session
whose name matches the round's session patterns, and no Agent QA cluster of the run
(``hidden.py``; ``story.build`` also runs the whole document through ``hidden.story``).

A reading is given only when the file meets every condition before reading (story DA-53 "Luật
đọc"): ``rollouts`` equals the round's ``rollouts_expected``, ``missing`` is empty, the eval set's
``conditions.sha256`` file holds the declared value, ``bootstrap_seed`` equals the run's declared
seed and ``scorer_version`` the round's. Otherwise the status is "blocked", ``problems`` names
each broken condition, the numbers stay (copied) and every verdict is None with ``why``
"blocked". No ``results.json`` gives status "missing" with the command that writes it and no
number (never 0). A run listed in the round's ``withhold_eval`` gives only
``{"run", "role", "status": "withheld"}`` and none of its rollouts.

Rules 1 and 2 say "met" when the lower bound is **at or above** the threshold
(``docs/he/tray-jig.md`` §2: "từ 0,80 trở lên"). The lower bound is compared after rounding to 9
decimals, which only absorbs float noise of a mean of per-condition rates. Rule 3 reads the CI of
the ``place`` step from ``headline.step_ci.place`` (a bootstrap CI of the per-condition place
rates, resampled within each level, as ``eval_results.bootstrap_ci``; audit 02 P1-10, F2). A
``results.json`` without it gives the rate and no verdict (``why: "no_ci"``; story DA-53,
"Điều chỉnh" point 3).
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from flywheel.console.index import colab, hidden
from flywheel.console.index.tasks import Round, Run

RESULTS = "results.json"
# copied verbatim from results.json (headline and each level)
FIGURE_KEYS = (
    "n", "conditions", "successes", "p", "ci", "wilson", "wilson_method", "failures", "step_pass",
    "step_ci",
)  # fmt: skip
CI_VS_0 = {"above": "better", "below": "worse", "contains": "not_distinguished"}
# jig-n-rules rule 3: N against M on level 2 alone ("Đây là nơi dữ liệu thêm nhắm tới")
PAIRED_LEVEL = "2"
_RELAXED_CM = (5.0, 7.5, 10.0, 15.0, 20.0)
# a condition's trial: these keys of its rollouts (``video`` only when the rollout has one)
_TRIAL_KEYS = ("repeat", "success", "dist_cm", "yaw_deg", "sim_s", "failure", "video")


# ------------------------------------------------------------------ file helpers
def _jl(p: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        with p.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except OSError:
        pass
    return rows


def _dict(p: Path) -> dict[str, Any]:
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _obj(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _ci(v: Any) -> list[float] | None:
    if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return [float(v[0]), float(v[1])]
    return None


# ------------------------------------------------------------------ eval set
def _sha_ok(fw: Path, rnd: Round) -> tuple[bool, str | None]:
    """The eval set's ``conditions.sha256`` file holds the declared value; else the problem."""
    f = fw / (rnd.eval_set or "") / "conditions.sha256"
    try:
        text = f.read_text(encoding="utf-8").split()
    except OSError:
        return False, "conditions.sha256 absent"
    if not text or text[0].lower() != rnd.conditions_sha256:
        return False, "conditions.sha256 mismatch"
    return True, None


# ------------------------------------------------------------------ one run's results.json
def _figures(d: Any) -> dict[str, Any]:
    return {k: d.get(k) for k in FIGURE_KEYS} if isinstance(d, dict) else {}


def _verdict(lower: float | None, threshold: float) -> str | None:
    if lower is None:
        return None
    return "met" if round(lower, 9) >= threshold else "not_met"


def _readings(
    rnd: Round, headline: dict[str, Any], levels: dict[str, Any], blocked: bool
) -> list[dict[str, Any]]:
    rules = rnd.rules or {}

    def one(rule: str, scope: str, threshold: float, ci: Any, **extra: Any) -> dict[str, Any]:
        bounds = _ci(ci)
        lower = bounds[0] if bounds else None
        r: dict[str, Any] = {"rule": rule, "scope": scope, **extra, "threshold": threshold}
        r["lower"] = lower
        if blocked:
            r |= {"verdict": None, "why": "blocked"}
        elif lower is None:
            r |= {"verdict": None, "why": "no_ci"}
        else:
            r["verdict"] = _verdict(lower, threshold)
        return r

    out = [one("1", "whole_task", rules.get("whole_task", 0.0), headline.get("ci"))]
    for lv in sorted(levels):
        out.append(one("2", "level", rules.get("per_level", 0.0), levels[lv].get("ci"), level=lv))
    out.append(one("3", "place", rules.get("place", 0.0), _place_ci(headline)))
    return out


def _place_ci(headline: dict[str, Any]) -> list[float] | None:
    """The CI of the ``place`` step: ``headline.step_ci.place`` of results.json, else None."""
    return _ci(_obj(headline.get("step_ci")).get("place"))


def _place(headline: dict[str, Any]) -> dict[str, Any]:
    p = (headline.get("step_pass") or {}).get("place")
    n = headline.get("n")
    ci = _place_ci(headline)
    if isinstance(p, (int, float)) and isinstance(n, int) and not isinstance(n, bool):
        return {"p": p, "successes": round(p * n), "n": n, "ci": ci}
    return {"p": None, "successes": None, "n": None, "ci": None}


def _eval(fw: Path, rnd: Round, run: Run, sha_problem: str | None) -> dict[str, Any]:
    src = f"{run.outcome}/{RESULTS}"
    head: dict[str, Any] = {"run": run.id, "role": run.role}
    if run.id in rnd.withhold_eval:
        return head | {"status": "withheld"}
    head["results_source"] = f"fwdata/{src}"
    f = fw / src
    if not f.is_file():
        return head | {"status": "missing", "command": run.results_cmd, "problems": []}
    doc = _dict(f)
    problems: list[str] = []
    if not doc:
        problems.append("results.json unreadable")
    rollouts = doc.get("rollouts")
    if rollouts != rnd.rollouts_expected:
        problems.append(f"rollouts {rollouts} != {rnd.rollouts_expected}")
    missing = doc.get("missing")
    if not isinstance(missing, list) or missing:
        problems.append("missing rollouts")
    if sha_problem:
        problems.append(sha_problem)
    seed = doc.get("bootstrap_seed")
    if seed != run.bootstrap_seed:
        problems.append(f"bootstrap_seed {seed} != {run.bootstrap_seed}")
    version = doc.get("scorer_version")
    if version != rnd.scorer_version:
        problems.append(f"scorer_version {version} != {rnd.scorer_version}")
    headline = _figures(doc.get("headline"))
    if _ci(headline.get("ci")) is None:
        problems.append("headline without ci")
    raw_levels = _obj(doc.get("levels"))
    want = [str(x) for x in rnd.raw.get("eval", {}).get("levels") or []]
    levels = {
        lv: _figures(raw_levels.get(lv)) for lv in want if isinstance(raw_levels.get(lv), dict)
    }
    if want and len(levels) != len(want):
        problems.append(f"levels {sorted(levels)} != {want}")
    blocked = bool(problems)
    return head | {
        "status": "blocked" if blocked else "ready",
        "problems": problems,
        "headline": headline,
        "levels": levels,
        "place": _place(headline),
        "bootstrap_seed": seed,
        "scorer_version": version,
        "plan_mismatch": doc.get("plan_mismatch"),
        "readings": _readings(rnd, headline, levels, blocked),
    }


# ------------------------------------------------------------------ N against M
def _paired_reading(rule: str, scope: str, d: Any, blocked: bool, **extra: Any) -> dict[str, Any]:
    d = d if isinstance(d, dict) else {}
    where = d.get("ci_vs_0")
    r: dict[str, Any] = {"rule": rule, "scope": scope, **extra, "diff": d.get("diff"),
                         "ci": d.get("ci"), "ci_vs_0": where}  # fmt: skip
    if blocked:
        return r | {"verdict": None, "why": "blocked"}
    if where not in CI_VS_0:
        return r | {"verdict": None, "why": "no_ci"}
    return r | {"verdict": CI_VS_0[where]}


def _paired(fw: Path, rnd: Round, evals: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """``paired.repeats`` of the after-round run's results.json (written with ``--baseline``);
    None when the after-round run is hidden (``withhold_runs``)."""
    var, base = rnd.shown_after_round, rnd.baseline
    if var is None:
        return None
    head: dict[str, Any] = {"variant": var, "baseline": base}
    ev, eb = evals.get(var) or {}, evals.get(base) or {}
    if "withheld" in (ev.get("status"), eb.get("status")):
        return head | {"status": "withheld"}
    run = next(r for r in rnd.runs if r.id == var)
    src = f"{run.outcome}/{RESULTS}"
    head["source"] = f"fwdata/{src}"
    rep = _obj(_obj(_dict(fw / src).get("paired")).get("repeats"))
    if ev.get("status") == "missing" or not rep.get("headline"):
        return head | {"status": "missing", "command": run.results_cmd, "problems": []}
    problems = [f"{var}: {p}" for p in ev.get("problems") or []]
    problems += [f"{base}: {p}" for p in eb.get("problems") or []]
    if eb.get("status") == "missing":
        problems.append(f"{base}: results.json missing")
    blocked = bool(problems)
    by_level = _obj(rep.get("by_level"))
    return head | {
        "status": "blocked" if blocked else "ready",
        "problems": problems,
        "headline": rep.get("headline"),
        "by_level": by_level,
        "readings": [
            _paired_reading("n2", "whole_task", rep.get("headline"), blocked),
            _paired_reading("n3", "level", by_level.get(PAIRED_LEVEL), blocked, level=PAIRED_LEVEL),
        ],  # fmt: skip
    }


# ------------------------------------------------------------------ eval videos
EVALMEDIA = "/evalmedia"  # the server's mount (server/evalmedia.py); never a file path


def video_rows(file: Path) -> list[dict[str, Any]]:
    """The well-formed rows of a ``videos.json``: integer ``i``, ``level``, ``seed`` and
    ``repeat``, a boolean ``success`` and non-empty ``left`` and ``right`` paths. ``[]`` when the
    file is missing or unreadable. Shared with the server's ``/evalmedia/`` whitelist."""
    try:
        doc = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out: list[dict[str, Any]] = []
    for row in doc if isinstance(doc, list) else []:
        if not isinstance(row, dict):
            continue
        ints = [row.get(k) for k in ("i", "level", "seed", "repeat")]
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in ints):
            continue
        if not isinstance(row.get("success"), bool):
            continue
        if all(isinstance(row.get(k), str) and row[k] for k in ("left", "right")):
            out.append(row)
    return out


def _videos(fw: Path, run: Run) -> dict[tuple[int, int, int], dict[str, Any]]:
    """Rows of the run's ``videos.json`` keyed ``(level, seed, repeat)``; ``{}`` when the run
    declares none or the file cannot be read (then no rollout gets a ``video``). A key or an
    ``i`` given twice is dropped: it could name either video."""
    if not run.videos:
        return {}
    rows = video_rows(fw / run.videos)
    keys = Counter((r["level"], r["seed"], r["repeat"]) for r in rows)
    ids = Counter(r["i"] for r in rows)
    return {
        (r["level"], r["seed"], r["repeat"]): r
        for r in rows
        if keys[(r["level"], r["seed"], r["repeat"])] == 1 and ids[r["i"]] == 1
    }


def _video(run: Run, row: dict[str, Any] | None, success: bool) -> dict[str, str] | None:
    """``{left, right}`` media URLs of one rollout; None without a row or when the row's
    outcome is not the scorer's (a video of another rollout must never be shown)."""
    if row is None or row.get("success") is not success:
        return None
    base = f"{EVALMEDIA}/{run.id}/{int(row['i'])}"
    return {"left": f"{base}/left", "right": f"{base}/right"}


# ------------------------------------------------------------------ descriptive outcome rows
def _outcome(
    fw: Path, run: Run, step_ids: tuple[str, ...]
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    """Counts, step pass, repeat spread and per-rollout physics of one run's outcome folder.

    Descriptive only: no interval and no verdict (those come from ``results.json``).
    """
    folder = fw / (run.outcome or "")
    srows = _jl(folder / "scores.jsonl")
    if not srows:
        return None, [], []
    orows = _jl(folder / "outcomes.jsonl")
    vids = _videos(fw, run)
    n = len(srows)
    rollouts: list[dict[str, Any]] = []
    by_lvl: dict[str, dict[str, Any]] = {}
    lvl_hits: dict[str, list[int]] = {}
    lvl_fails: dict[str, Counter[str]] = defaultdict(Counter)
    fails: Counter[str] = Counter()
    hits = [0] * len(step_ids)
    groups: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    relaxed = {str(t): 0 for t in _RELAXED_CM}
    reach_b = 0
    reach_idx = step_ids.index("reach_b") if "reach_b" in step_ids else 4
    for i, sr in enumerate(srows):
        orr = orows[i] if i < len(orows) else {}
        lv_int = int(sr.get("level") or orr.get("level") or 0)
        lv = str(lv_int or "?")
        seed = int(orr.get("seed") or 0)
        raw_rep = orr.get("repeat")
        rep = int(raw_rep) if isinstance(raw_rep, (int, float, str)) else i % 3
        ok = sr.get("success") is True
        fk = None if ok else str(sr.get("failure_kind") or sr.get("failure_class") or "OTHER")
        slot = by_lvl.setdefault(lv, {"n": 0, "successes": 0})
        slot["n"] += 1
        if ok:
            slot["successes"] += 1
        elif fk:
            fails[fk] += 1
            lvl_fails[lv][fk] += 1
        status = sr.get("step_status")
        lh = lvl_hits.setdefault(lv, [0] * len(step_ids))
        passed: list[bool] = []
        if isinstance(status, list):
            for k in range(min(len(step_ids), len(status))):
                passed.append(status[k] == "pass")
                if passed[-1]:
                    hits[k] += 1
                    lh[k] += 1
        reached_b = reach_idx < len(passed) and passed[reach_idx]
        reach_b += reached_b
        fin = _obj(orr.get("final"))
        dist_m, yaw, tpos = (
            fin.get("place_distance_m"), fin.get("place_yaw_error_deg"), fin.get("tray_pos_m")
        )  # fmt: skip
        dist_cm = round(float(dist_m) * 100.0, 2) if isinstance(dist_m, (int, float)) else None
        yaw_deg = round(float(yaw), 2) if isinstance(yaw, (int, float)) else None
        tray_z = (
            round(float(tpos[2]), 4)
            if isinstance(tpos, list) and len(tpos) >= 3 and isinstance(tpos[2], (int, float))
            else None
        )
        if ok:
            for t in _RELAXED_CM:
                relaxed[str(t)] += 1
        elif fk == "L-PLACE-POSE" and reached_b and dist_cm is not None and yaw_deg is not None:
            for t in _RELAXED_CM:
                if yaw_deg <= 10.0 and dist_cm <= t:
                    relaxed[str(t)] += 1
        verdict = _obj(orr.get("verdict"))
        latch = verdict.get("step_latch_t")
        rec = {
            "i": i,
            "ep": str(sr.get("episode_id") or f"{run.id}/{i}"),
            "run": run.id,
            "level": lv_int,
            "seed": seed,
            "repeat": rep,
            "success": ok,
            "failure": fk,
            "sim_s": round(float(orr["sim_time_s"]), 2)
            if isinstance(orr.get("sim_time_s"), (int, float))
            else None,
            "dist_cm": dist_cm,
            "yaw_deg": yaw_deg,
            "tray_z": tray_z,
            "steps": passed,
            "latch_t": [round(float(x), 2) if isinstance(x, (int, float)) else None for x in latch]
            if isinstance(latch, list)
            else [],
        }
        video = _video(run, vids.get((lv_int, seed, rep)), ok) if vids else None
        if video is not None:
            rec["video"] = video
        rollouts.append(rec)
        if seed:
            groups[(lv_int, seed)].append(rec)
    for lv, slot in by_lvl.items():
        slot["p"] = round(slot["successes"] / slot["n"], 4) if slot["n"] else None
        slot["failures"] = dict(lvl_fails[lv].most_common())
    conditions: list[dict[str, Any]] = []
    spread: dict[str, list[int]] = {}
    for (lv_int, seed), items in sorted(groups.items()):
        k_ok = sum(1 for x in items if x["success"])
        bucket = spread.setdefault(str(lv_int), [0, 0, 0, 0])
        if 0 <= k_ok <= 3:
            bucket[3 - k_ok] += 1
        dists = [x["dist_cm"] for x in items if x["dist_cm"] is not None]
        yaws = [x["yaw_deg"] for x in items if x["yaw_deg"] is not None]
        fc = Counter(x["failure"] for x in items if x["failure"])
        conditions.append(
            {
                "run": run.id,
                "level": lv_int,
                "seed": seed,
                "pass_k": k_ok,
                "n_rep": len(items),
                "dist_cm_mean": round(sum(dists) / len(dists), 2) if dists else None,
                "yaw_deg_mean": round(sum(yaws) / len(yaws), 2) if yaws else None,
                "top_failure": fc.most_common(1)[0][0] if fc else None,
                "trials": [
                    {k: x[k] for k in _TRIAL_KEYS if k in x}
                    for x in sorted(items, key=lambda z: z["repeat"])
                ],
            }
        )
    succ = sum(1 for r in rollouts if r["success"])
    row = {
        "run": run.id,
        "eval_id": folder.name,
        "source": f"fwdata/{run.outcome}/scores.jsonl",
        "scorer_version": str(srows[0].get("scorer_version") or ""),
        "n": n,
        "successes": succ,
        "p": round(succ / n, 4),
        "levels": dict(sorted(by_lvl.items())),
        "step_pass": {s: round(hits[k] / n, 4) for k, s in enumerate(step_ids)},
        "levels_step_pass": {
            lv: {s: round(h[k] / max(1, int(by_lvl[lv]["n"])), 4) for k, s in enumerate(step_ids)}
            for lv, h in sorted(lvl_hits.items())
        },
        "repeat_dist": spread,
        "reach_b": reach_b,
        "relaxed": relaxed,
        "failures": dict(fails.most_common()),
    }
    if run.videos:
        row["videos"] = {
            "source": f"fwdata/{run.videos}",
            "rows": len(vids),
            "matched": sum(1 for r in rollouts if "video" in r),
        }
    reps = _repeats(srows, orows)
    if reps is not None:
        row["repeats"] = reps
    return row, rollouts, conditions


def _repeats(
    srows: list[dict[str, Any]], orows: list[dict[str, Any]]
) -> list[dict[str, Any]] | None:
    """Counts per repeat, the repeat read from the ``outcomes.jsonl`` row with the same
    ``episode_id`` as the ``scores.jsonl`` row. None (no guess) unless both files list the same
    ids once each and every outcome row has an integer ``repeat``."""
    sid = [r.get("episode_id") for r in srows]
    oid: dict[Any, Any] = {r.get("episode_id"): r.get("repeat") for r in orows}
    if (
        not orows
        or len(orows) != len(srows)
        or len(oid) != len(orows)
        or len(set(sid)) != len(sid)
        or set(sid) != set(oid)
        or not all(isinstance(v, int) and not isinstance(v, bool) for v in oid.values())
    ):
        return None
    reps: dict[int, dict[str, Any]] = {}
    for sr in srows:
        slot = reps.setdefault(oid[sr.get("episode_id")], {"n": 0, "successes": 0, "levels": {}})
        lv = slot["levels"].setdefault(str(sr.get("level") or "?"), {"n": 0, "successes": 0})
        ok = sr.get("success") is True
        for d in (slot, lv):
            d["n"] += 1
            d["successes"] += int(ok)
    return [
        {"repeat": k, "n": v["n"], "successes": v["successes"],
         "levels": dict(sorted(v["levels"].items()))}
        for k, v in sorted(reps.items())
    ]  # fmt: skip


LADDER_CM = ("5", "7.5", "10", "15", "20")  # place_error.RELAXED_M, in cm
LADDER_YAW_DEG = 10.0
LADDER_RULE = (
    "place_error.py tolerance_curve: success, or L-PLACE-POSE with dist ≤ t and yaw ≤ 10° "
    "(reach_b not required)"
)


# B4 (Hiếu, 29/11/2026): "Tới bàn B" of the ladder is the round-1 report's "Khay trên bàn B", the
# tray on table B at the end of the rollout (onb.py), never the count of rollouts past the reach_b
# step. Round 1 has it cited from docs/he/tray.md §20.18 (c). Run M's count is measured by the
# scorer and eval team (DA-42) into the file its manifest names (``on_table_b``, read by
# ``on_table_b`` below; the console cannot measure it: it reads files, never adapters). Until that
# file exists M's cell is missing.
ON_B_KEY = "demo.ladder.on_table_b"
_REACH_B_BASE = {
    "vi": "Tới bàn B: khay nằm trên bàn B ở cuối lượt (onb.py: tâm khay trong mặt bàn B, "
          "đáy cách mặt bàn không quá 3 cm; số của docs/he/tray.md §20.18 (c)), "
          "không phải số lượt qua bước tới bàn B.",
    "en": "Reached table B: the tray lies on table B at the end of the rollout (onb.py: "
          "tray centre inside table B's top, underside within 3 cm of it; figures of "
          "docs/he/tray.md §20.18 (c)), not the rollouts past the reach_b step.",
}
_REACH_B_NONE = {
    "vi": "Run M chưa có số đo theo cách này.",
    "en": "Run M has no count by this rule yet.",
}
REACH_B_RULE = {k: f"{_REACH_B_BASE[k]} {_REACH_B_NONE[k]}" for k in ("vi", "en")}


# M's count is by the jig rule (Hiếu, 29/11/2026): a tray resting on the jig's guides counts, so it
# is never like-for-like with round 1's onb.py 3 cm count; the note says so. The file's geometry
# text is English: the en note and the sources line show it, the vi note states the rule in its
# own words (Website, 29/11/2026)
_REACH_B_JIG = {
    "vi": "Run {run} (lần lặp 0) theo luật đồ gá: tâm khay trong mặt bàn B và đáy khay cao "
          "không quá chiều cao gờ dẫn, nên khay tựa trên gờ dẫn của đồ gá vẫn tính là trên "
          "bàn B; không so ngang được với số onb.py 3 cm của vòng 1. "
          "Số đo: {path}{rest}.",
    "en": "Run {run} (repeat 0) by the jig rule: tray centre inside table B's top and its "
          "underside no higher than the guides, so a tray resting on the jig's guides counts "
          "as on table B; not like-for-like with round 1's onb.py 3 cm count. "
          "Geometry: {geometry}. Measured in {path}{rest}.",
}


def reach_b_rule(run: str, m: dict[str, Any] | None) -> dict[str, str]:
    """The ladder's "Tới bàn B" note: ``REACH_B_RULE`` without a measurement of ``run``, else the
    round-1 rule, then ``run``'s jig rule, the file's geometry text, the file and every repeat's
    count from its totals, repeat 0 too ("lần lặp 0, 1, 2: 59, 59, 59"). Repeat 0 is also the
    cell; naming only repeats 1-2 let a reader take repeat 0 for 60/60 (R2 live, 29/11/2026)."""
    if not m:
        return dict(REACH_B_RULE)
    tot = m["totals"]
    reps = sorted(tot, key=int)
    counts = ", ".join(str(tot[k]["on_b"]) for k in reps)
    tail = {"vi": f"; lần lặp {', '.join(reps)}: {counts}" if reps else "",
            "en": f"; repeats {', '.join(reps)}: {counts}" if reps else ""}  # fmt: skip
    return {
        k: f"{_REACH_B_BASE[k]} "
        + _REACH_B_JIG[k].format(run=run, geometry=m["geometry"], path=m["path"], rest=tail[k])
        for k in ("vi", "en")
    }


class OnTableBError(ValueError):
    """A run's ``on-table-b.json`` the index refuses; ``fw console index`` stops with it and
    keeps the previous index."""


ON_B_REPEAT_N = 60  # rollouts per repeat of the jig baseline (story DA-53)
_ON_B_TEXT = ("rule", "script", "git_sha", "geometry")


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def on_table_b(fw: Path, run: Run | None, rollouts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The run's tray-on-table-B measurement, checked; None when the run names no file or the
    file does not exist yet. Raises ``OnTableBError`` naming the file and the first bad field.

    The file (written by the scorer and eval team, DA-42)::

        {"rule": str, "script": str, "git_sha": str, "geometry": str,
         "rows": [{"i", "level", "seed", "repeat": int, "on_b", "flat": bool}],
         "totals": {"0": {"on_b", "flat", "n": 60}, "1": {...}, "2": {...}}}

    Every rollout of the run in ``rollouts`` (``story.jig.rollouts``) has one row with its
    ``i``, ``level``, ``seed`` and ``repeat``, and no other row; ``flat`` implies ``on_b``; each
    repeat has ``ON_B_REPEAT_N`` rows and its totals are the rows' counts.
    """
    if run is None or not run.on_table_b:
        return None
    path = fw / run.on_table_b
    if not path.is_file():
        return None

    def bad(why: str) -> OnTableBError:
        return OnTableBError(f"fwdata/{run.on_table_b}: {why}")

    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise bad(f"not readable as JSON ({e})") from e
    if not isinstance(doc, dict):
        raise bad("expected a JSON object")
    for k in _ON_B_TEXT:
        if not isinstance(doc.get(k), str) or not doc[k].strip():
            raise bad(f"'{k}': expected a non-empty string")
    rows, totals = doc.get("rows"), doc.get("totals")
    if not isinstance(rows, list) or not rows:
        raise bad("'rows': expected a non-empty list")
    if not isinstance(totals, dict):
        raise bad("'totals': expected an object")
    mine = {
        r["i"]: (r.get("level"), r.get("seed"), r.get("repeat"))
        for r in rollouts
        if isinstance(r, dict) and r.get("run") == run.id and _int(r.get("i"))
    }  # fmt: skip
    seen: set[int] = set()
    counts: dict[str, dict[str, int]] = {}
    for j, r in enumerate(rows):
        w = f"rows[{j}]"
        if not isinstance(r, dict):
            raise bad(f"{w}: expected an object")
        for k in ("i", "level", "seed", "repeat"):
            if not _int(r.get(k)):
                raise bad(f"{w}.{k}: expected an integer, got {r.get(k)!r}")
        for k in ("on_b", "flat"):
            if not isinstance(r.get(k), bool):
                raise bad(f"{w}.{k}: expected true or false, got {r.get(k)!r}")
        if r["flat"] and not r["on_b"]:
            raise bad(f"{w}: flat but not on_b (flat counts trays on table B only)")
        i, key = r["i"], (r["level"], r["seed"], r["repeat"])
        if i in seen:
            raise bad(f"{w}.i: rollout {i} is listed twice")
        seen.add(i)
        if i not in mine:
            raise bad(f"{w}.i: run {run.id} has no rollout {i} in story.jig.rollouts")
        if mine[i] != key:
            raise bad(f"{w}: rollout {i} is (level, seed, repeat) {mine[i]} in story.jig.rollouts, "
                      f"the row says {key}")  # fmt: skip
        c = counts.setdefault(str(r["repeat"]), {"on_b": 0, "flat": 0, "n": 0})
        c["n"] += 1
        c["on_b"] += int(r["on_b"])
        c["flat"] += int(r["flat"])
    if seen != set(mine):
        gone = sorted(set(mine) - seen)
        raise bad(f"rows: {len(gone)} rollouts of run {run.id} have no row (i {gone[:10]})")
    if set(totals) != set(counts):
        raise bad(f"'totals': repeats {sorted(totals)}, the rows have repeats {sorted(counts)}")
    if "0" not in counts:
        raise bad("rows: no repeat 0 (the ladder reads repeat 0)")
    for rep in sorted(counts, key=int):
        c, t = counts[rep], totals[rep]
        if c["n"] != ON_B_REPEAT_N:
            raise bad(f"rows: repeat {rep} has {c['n']} rows, expected {ON_B_REPEAT_N}")
        if not isinstance(t, dict):
            raise bad(f"totals['{rep}']: expected an object")
        for k in ("on_b", "flat", "n"):
            if not _int(t.get(k)):
                raise bad(f"totals['{rep}'].{k}: expected an integer, got {t.get(k)!r}")
            if t[k] != c[k]:
                raise bad(f"totals['{rep}'].{k}: {t[k]}, the rows give {c[k]}")
    return {
        "path": f"fwdata/{run.on_table_b}",
        **{k: doc[k].strip() for k in _ON_B_TEXT},
        "totals": {rep: counts[rep] for rep in sorted(counts, key=int)},
    }


def _pct(xs: list[float], p: float) -> float | None:
    """``sorted[round(p * (n - 1))]``, 2 decimals."""
    if not xs:
        return None
    s = sorted(xs)
    return round(s[round(p * (len(s) - 1))], 2)


def _ladder_run(run: str, round_id: str, scene: str, scorer: str,
                rows: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
    """Counts of one run's 60 rollouts. ``rows``: ``{success, failure, reach_b, dist_cm,
    yaw_deg}``. ``relaxed`` follows ``place_error.tolerance_curve``; ``dev`` takes the rollouts
    that reached table B and have a distance."""

    def relaxed(r: dict[str, Any], cm: float) -> bool:
        if r["success"]:
            return True
        d, y = r.get("dist_cm"), r.get("yaw_deg")
        return (r.get("failure") == "L-PLACE-POSE" and d is not None and y is not None
                and d <= cm and y <= LADDER_YAW_DEG)  # fmt: skip

    dev = [r for r in rows if r.get("reach_b") and r.get("dist_cm") is not None]
    dists = [float(r["dist_cm"]) for r in dev]
    yaws = [float(r["yaw_deg"]) for r in dev if r.get("yaw_deg") is not None]
    return {
        "run": run,
        "round": round_id,
        "scene": scene,
        "scorer": scorer,
        "success": sum(bool(r["success"]) for r in rows),
        "relaxed": {t: sum(relaxed(r, float(t)) for r in rows) for t in LADDER_CM},
        "reach_b": sum(bool(r.get("reach_b")) for r in rows),
        "dev": {
            "n": len(dev),
            "dist_cm": {"p50": _pct(dists, 0.5), "p90": _pct(dists, 0.9)},
            "yaw_deg": {"p50": _pct(yaws, 0.5), "p90": _pct(yaws, 0.9)},
            "yaw_le_10": sum(y <= LADDER_YAW_DEG for y in yaws),
        },
    }


def ladder60(
    fw: Path, block: dict[str, Any], rnd: Round, pair_rnd: Round, earlier: list[str],
    on_b: dict[str, Any] | None = None, m_on_b: dict[str, Any] | None = None,
) -> dict[str, Any] | None:  # fmt: skip
    """Relaxed-tolerance ladder of the 60-rollout comparison (Hiếu, 28/11/2026): every run
    counted by the rule of ``place_error.py`` (``LADDER_RULE``), so both rounds count the same
    way. Round 1 reads ``<eval_dir>/place-error-<run>.json`` ``rows``; the jig baseline reads
    repeat 0 of ``block["rollouts"]`` (``reach_b`` = the first five scorer steps passed).
    Counts only; the pages format the shares. The 180-rollout ladder is not this one.

    ``reach_b`` of each run is the tray on table B at the end (``REACH_B_RULE``): ``on_b[run]``,
    the cited round-1 counts, for an ``earlier`` run; for the jig baseline repeat 0 of ``m_on_b``
    (``on_table_b``), None without it. ``dev`` still takes the rollouts past the reach_b step that
    have a distance."""
    on_b = on_b if isinstance(on_b, dict) else {}
    runs: list[dict[str, Any]] = []
    sources: list[str] = []
    for run in earlier:
        f = f"{pair_rnd.eval_dir}/place-error-{run}.json"
        rows = _dict(fw / f).get("rows")
        if not isinstance(rows, list) or not rows:
            return None
        norm = [
            {"success": bool(r.get("success")), "failure": r.get("failure"),
             "reach_b": bool(r.get("reach_b")),
             "dist_cm": None if r.get("distance_m") is None else float(r["distance_m"]) * 100,
             "yaw_deg": r.get("yaw_error_deg")}
            for r in rows if isinstance(r, dict)
        ]  # fmt: skip
        one = _ladder_run(run, pair_rnd.id, "không đồ gá", "bản 1", norm)
        k = on_b.get(run)
        one["reach_b"] = k if isinstance(k, int) and not isinstance(k, bool) else None
        runs.append(one)
        sources.append(f"fwdata/{f} rows")
    mine = [
        r for r in block.get("rollouts") or []
        if isinstance(r, dict) and r.get("run") == rnd.baseline and r.get("repeat") == 0
    ]  # fmt: skip
    if not mine:
        return None
    norm = [
        {"success": bool(r.get("success")), "failure": r.get("failure"),
         "reach_b": all((r.get("steps") or [False])[:5]) and len(r.get("steps") or []) >= 5,
         "dist_cm": r.get("dist_cm"), "yaw_deg": r.get("yaw_deg")}
        for r in mine
    ]  # fmt: skip
    scorer = f"bản {rnd.scorer_version}" if rnd.scorer_version else None
    base = _ladder_run(rnd.baseline, rnd.id, rnd.scene or "", scorer or "", norm)
    # the jig baseline's tray-on-B count, repeat 0 as every other row; missing without the file
    base["reach_b"] = m_on_b["totals"]["0"]["on_b"] if m_on_b else None
    runs.append(base)
    sources.append(
        "story.jig.rollouts (repeat 0; dev = rollouts past the reach_b step, steps[:5] all passed)"
    )
    if any(r["reach_b"] is not None for r in runs[:-1]):
        sources.append(f"seed/cited.yaml {ON_B_KEY} (docs/he/tray.md §20.18 (c), onb.py)")
    if m_on_b:
        sha = m_on_b["git_sha"][:12]
        sources.append(
            f"{m_on_b['path']} (repeat 0; rule: {m_on_b['rule']}; {m_on_b['script']} @ {sha})"
        )
    return {"rule": LADDER_RULE, "reach_b_rule": reach_b_rule(rnd.baseline, m_on_b), "n": len(mine),
            "thresholds_cm": list(LADDER_CM), "runs": runs, "sources": sources}  # fmt: skip


def compare60(
    block: dict[str, Any],
    rnd: Round | None,
    pair: dict[str, Any],
    pair_rnd: Round | None,
    fw: Path | None = None,
    on_b: dict[str, Any] | None = None,
    m_on_b: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Repeat 0 of the jig round's baseline beside the earlier round's runs, same size.

    Decision of Hiếu, 28/11/2026, point 3 (story DA-53, AC 11). Repeat 0 is fixed by its ordinal
    before reading, never the best repeat; every repeat is listed. The earlier rows are
    ``pair["runs"]`` of the round listing ``story.pair`` (``tray-r1``), restricted to its baseline
    and controls in display order, never a run of its ``withhold_eval`` nor a hidden run.
    Descriptive only (rule 4 of ``jig-m-rules``): no difference, interval or verdict. None unless
    repeat 0 exists and every earlier row has repeat 0's ``n``.
    """
    if not block or rnd is None or pair_rnd is None or not pair:
        return None
    run = rnd.baseline
    if run in rnd.withhold_runs:
        return None
    row = next((o for o in block.get("outcomes") or [] if o.get("run") == run), None)
    reps = (row or {}).get("repeats") or []
    r0 = next((r for r in reps if r["repeat"] == 0), None)
    if row is None or r0 is None:
        return None
    keep = {pair_rnd.baseline, *pair_rnd.controls}
    banned = set(pair_rnd.withhold_eval) | set(pair_rnd.withhold_runs) | set(rnd.withhold_runs)
    by = {r.get("run"): r for r in pair.get("runs") or [] if isinstance(r, dict)}
    earlier = [
        {"run": i, "n": by[i].get("n"), "successes": by[i].get("successes"), "p": by[i].get("p")}
        for i in (x.id for x in pair_rnd.runs)
        if i in keep and i not in banned and i in by
    ]
    if not earlier or any(e["n"] != r0["n"] for e in earlier):
        return None
    folder = (row.get("source") or "").removesuffix("/scores.jsonl")
    names = [str(e["run"]) for e in earlier]
    ladder = ladder60(fw, block, rnd, pair_rnd, names, on_b, m_on_b) if fw else None
    if ladder is not None:
        succ = [r["successes"] for r in reps]
        ladder["repeats_range"] = [min(succ), max(succ)]
        order = ("rule", "reach_b_rule", "n", "thresholds_cm", "repeats_range", "runs", "sources")
        ladder = {k: ladder[k] for k in order}
    return {
        "run": run,
        "repeat": 0,
        "n": r0["n"],
        "successes": r0["successes"],
        "p": round(r0["successes"] / r0["n"], 4) if r0["n"] else None,
        "levels": r0["levels"],
        "repeats": [{k: r[k] for k in ("repeat", "n", "successes")} for r in reps],
        "scorer_version": row.get("scorer_version"),
        "source": {"scores": f"{folder}/scores.jsonl", "outcomes": f"{folder}/outcomes.jsonl"},
        "earlier": earlier,
        "earlier_scorer": pair.get("scorer_version"),
        "earlier_source": pair.get("source"),
        "earlier_doc": pair_rnd.raw.get("doc"),
        "ladder": ladder,
    }


def live_eval_watchers(fw: Path, now: float | None = None) -> list[dict[str, Any]]:
    """Eval watchers on Colab (``colab/*eval*/watch.log``), last line of each. ``state`` is the
    serve record's, else ``running``; a live state is kept only with a heartbeat (the serve
    record's ``beat``, else the mtime of ``watch.log``) in the last ``colab.STALE_AFTER_S``,
    else it is ``stale`` (``colab.live_state``)."""
    now = time.time() if now is None else now
    watchers: list[dict[str, Any]] = []
    for wlog in sorted(fw.glob("colab/*eval*/watch.log")):
        try:
            lines = [ln.strip() for ln in wlog.read_text(errors="replace").splitlines()]
            lines = [ln for ln in lines if ln]
        except OSError:
            continue
        if not lines:
            continue
        m = re.search(r"lanes=(\d+)\s+complete=(\d+)\s+rows=(\d+)", lines[-1])
        serve = list(wlog.parent.glob("*serve*.json"))
        sdoc = _dict(serve[0]) if serve else {}
        beat = sdoc.get("beat")
        if not isinstance(beat, (int, float)) or isinstance(beat, bool):
            try:
                beat = wlog.stat().st_mtime
            except OSError:
                beat = None
        watchers.append(
            {
                "folder": wlog.parent.name,
                "session": sdoc.get("name") or wlog.parent.name,
                "state": colab.live_state(sdoc.get("state") or "running", beat, now),
                "beat": colab.beat_iso(beat),
                "gpu": sdoc.get("gpu") or "L4",
                "lanes": int(m.group(1)) if m else None,
                "complete": int(m.group(2)) if m else None,
                "rows": int(m.group(3)) if m else None,
            }
        )
    return watchers


def agentqa_assemblies(fw: Path) -> list[dict[str, Any]]:
    """Agent QA cases on the jig runs (``agentqa/cases/jig-*/assembly.json``)."""
    out: list[dict[str, Any]] = []
    for af in sorted(fw.glob("agentqa/cases/jig-*/assembly.json")):
        asm = _dict(af)
        run_doc = _dict(af.parent / "run.json")
        if not asm:
            continue
        clusters: list[dict[str, Any]] = []
        for item in asm.get("clusters") or []:
            if not isinstance(item, dict):
                continue
            cl = item.get("cluster") or {}
            hyps = [h for h in (item.get("hypotheses") or []) if isinstance(h, dict)]
            top = hyps[0] if hyps else {}
            clusters.append(
                {
                    "cluster_id": cl.get("cluster_id"),
                    "run": cl.get("run"),
                    "step": cl.get("step"),
                    "label": cl.get("label"),
                    "level": cl.get("level"),
                    "size": cl.get("size"),
                    "hypothesis_id": top.get("hypothesis_id"),
                    "rule_id": top.get("rule_id"),
                    "title": top.get("title"),
                    "diagnosis": top.get("diagnosis"),
                    "group": top.get("group"),
                    "support_count": len(top.get("support") or []),
                }
            )
        not_judged = [
            {"what": nj.get("what"), "reason": nj.get("reason")}
            for nj in (asm.get("not_judged") or [])
            if isinstance(nj, dict) and nj.get("fact_id")
        ]
        out.append(
            {
                "case_id": af.parent.name,
                "run_id": asm.get("run_id") or run_doc.get("run_id"),
                "status": asm.get("status") or run_doc.get("status"),
                "started_at": run_doc.get("started_at"),
                "source": f"fwdata/{af.relative_to(fw)}",
                "clusters": clusters,
                "not_judged": not_judged[:8],
            }
        )
    out.sort(key=lambda x: (x.get("status") == "complete", str(x.get("started_at") or "")))
    return out


def _cut(fw: Path, run: Run) -> dict[str, Any] | None:
    doc = _dict(fw / run.cut) if run.cut else {}
    if not doc:
        return None
    return {k: doc.get(k) for k in ("name", "files", "bytes")} | {"source": f"fwdata/{run.cut}"}


# ------------------------------------------------------------------ the block
def build(
    fw: Path,
    rnd: Round | None,
    runs: list[dict[str, Any]],
    train_log_tail: list[str],
    vm_phases: dict[str, float],
    step_ids: tuple[str, ...],
    sessions: list[dict[str, Any]],
    log_run: str | None = None,
) -> dict[str, Any]:
    """The ``jig`` block of ``story.json`` for the round listing ``story.jig`` (``{}`` if none).

    ``runs``, ``train_log_tail`` and ``vm_phases`` are the round's training runs and VM log read
    by ``story.round_runs`` and ``story._train_log``; ``log_run`` names whose log it is. A run in
    ``withhold_runs`` is left out of everything (module docstring).
    """
    if rnd is None:
        return {}
    hide = hidden.of_round(rnd)
    shown = rnd.shown_runs
    runs = [e for e in runs if not hide.run(e.get("branch"))]
    if hide.run(log_run):
        log_run, train_log_tail, vm_phases = None, [], {}
    sha_ok, sha_problem = _sha_ok(fw, rnd)
    evals = [_eval(fw, rnd, r, sha_problem) for r in shown]
    by_id = {e["run"]: e for e in evals}
    ready = {e["run"] for e in evals if e["status"] == "ready"}
    after_id = rnd.shown_after_round
    featured = next((x for x in (after_id, rnd.baseline) if x is not None and x in ready), None)
    outcomes: list[dict[str, Any]] = []
    rollouts: list[dict[str, Any]] = []
    conditions: list[dict[str, Any]] = []
    for r in shown:
        if r.id in rnd.withhold_eval:
            continue
        row, rr, cc = _outcome(fw, r, step_ids)
        if row is not None:
            outcomes.append(row)
            rollouts += rr
            conditions += cc
    cuts = {r.id: c for r in shown if (c := _cut(fw, r)) is not None}
    after = next((e for e in runs if after_id is not None and e.get("branch") == after_id), {})
    watchers = hidden.off_sessions(live_eval_watchers(fw), hide, "folder", "session")
    watchers = [w for w in watchers if w.get("state") != "stale"]  # a dead watcher is not live
    running = [s for s in sessions if s.get("state") == "running"]
    return {
        "round": rnd.id,
        "scene": rnd.scene,
        "doc": rnd.raw.get("doc"),
        "source": f"seed/tasks.yaml round {rnd.id}; fwdata/<outcome>/{RESULTS}",
        "rules": rnd.rules,
        "eval_set": {
            "path": f"fwdata/{rnd.eval_set}",
            "conditions_sha256": rnd.conditions_sha256,
            "sha_ok": sha_ok,
        },
        "rollouts_expected": rnd.rollouts_expected,
        "scorer_version": rnd.scorer_version,
        "runs": runs,
        "log_run": log_run,
        "train_log_tail": train_log_tail,
        "vm_phases": vm_phases,
        "evals": evals,
        "paired": _paired(fw, rnd, by_id),
        "featured": featured,
        "steps": list(step_ids),
        "outcomes": outcomes,
        "rollouts": rollouts,
        "conditions": conditions,
        "live_evals": watchers,
        "agentqa": hidden.agentqa(agentqa_assemblies(fw), hide),
        "cuts": cuts,
        "m_cut": cuts.get(rnd.baseline),  # kept for the pages until task 2.4
        "next_cut": cuts.get(after_id) if after_id is not None else None,
        "n_ckpt_done": after.get("ckpt_step"),
        "active_sessions": hidden.off_sessions(running, hide, "session"),
        "compare60": None,  # story.build sets it (needs the story.pair round's block)
    }
