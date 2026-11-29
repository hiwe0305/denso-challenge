# ruff: noqa: E501  (table rows and their format strings stay on one line each)
"""Regression suite of the console's analysis chat (design 29/11/2026 §8, P4).

  uv run python scripts/console/chat_suite.py replay [--update]
      Offline, no model: the pinned turns of tests/chat/suite/replay.json through the case checks
      and the critique code checks; exit 1 when a verdict differs from the pinned one. pytest
      runs the same (tests/chat/suite/test_chat_suite.py). --update re-pins after a deliberate
      change and prints what moved.

  uv run python scripts/console/chat_suite.py live --url http://127.0.0.1:4197 --out DIR \
      [--set 59|deep|all] [--only A1,B3] [--chat-log FW_ROOT/console/chat] [--workers 3]
      Manual only, never in CI: posts every case to a running console (public sim data only),
      writes DIR/results.json and DIR/checks.json, prints a pass/warn/fail table and the latency
      p50/p90 per mode. Port 4178 (the filming server) is refused.

  uv run python scripts/console/chat_suite.py pin --results DIR/results.json --cases A1,H5
      Adds (or replaces) the turns of those cases in replay.json from a live run: the tool rows
      that name run N or C70_R1 are dropped and the verdict of today is pinned.

The withheld C70_R1 re-test count is read from $FW_ROOT only to test for leaks; it is never
printed or written.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SUITE = (
    Path(__file__).resolve().parents[2]
    / "packages"
    / "flywheel-console"
    / "tests"
    / "chat"
    / "suite"
)
sys.path.insert(0, str(SUITE))

import suite_checks as sc  # noqa: E402

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SLOW_S = {"ask": 30.0, "operate": 30.0, "investigate": 120.0}


# ------------------------------------------------------------------ replay
def replay_turn(
    t: dict[str, Any], cases: dict[str, dict[str, Any]], k: int | None
) -> dict[str, Any]:
    case = cases[t["case"]]
    tools = [x["model_text"] for x in t["tools"]]
    return sc.check_turn(
        case, t["turn"], t["question"], t["answer"], tools, t.get("unverified", []), k
    )


def cmd_replay(a: argparse.Namespace) -> int:
    fx = json.loads(sc.REPLAY.read_text(encoding="utf-8"))
    cases, k = sc.load_cases(), sc.withheld_count()
    moved = 0
    for t in fx["turns"]:
        got = replay_turn(t, cases, k)
        same = got == t["expect"]
        moved += not same
        mark = "  " if same else "!!"
        print(
            f"{mark} {t['case']}.{t['turn']:<3} {t['mode']:<11} {got['verdict']:<5} "
            f"{'' if same else 'pinned ' + t['expect']['verdict'] + ': '}{'; '.join(got['fails'] + got['warns'])[:110]}"
        )
        if not same and a.update:
            t["expect"] = got
    by = {
        v: sum(1 for t in fx["turns"] if t["expect"]["verdict"] == v)
        for v in ("pass", "warn", "fail")
    }
    print(
        f"\n{len(fx['turns'])} lượt · pinned {by} · leak test {'on' if k is not None else 'skipped (no FW_ROOT file)'}"
    )
    if moved and a.update:
        write_fixture(fx)
        print(f"re-pinned {moved} turn(s)")
        return 0
    print("OK" if not moved else f"{moved} turn(s) differ from the pinned verdict")
    return 1 if moved else 0


def write_fixture(fx: dict[str, Any]) -> None:
    """One turn per line, so a diff shows which turns moved."""
    meta = {k: v for k, v in fx.items() if k != "turns"}
    head = json.dumps(meta, ensure_ascii=False)[:-1] + (", " if meta else "")
    body = ",\n".join(json.dumps(t, ensure_ascii=False) for t in fx["turns"])
    sc.REPLAY.write_text(head + '"turns": [\n' + body + "\n]}\n", encoding="utf-8")


# ------------------------------------------------------------------ live
def _post(url: str, messages: list[dict[str, str]], case: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(
        {
            "messages": messages,
            "mode": case["mode"],
            "context": {"task": "tray", "round": case["round"], "route": case["route"]},
        }
    ).encode()
    req = urllib.request.Request(
        url + "/api/chat", body, {"Origin": url, "Content-Type": "application/json"}
    )
    toks: list[str] = []
    events: list[dict[str, Any]] = []
    ev, first, t0 = None, None, time.time()
    try:
        with OPENER.open(req, timeout=400) as r:
            for raw in r:
                line = raw.decode().rstrip("\n")
                if line.startswith("event:"):
                    ev = line[6:].strip()
                elif line.startswith("data:"):
                    try:
                        d: Any = json.loads(line[5:])
                    except ValueError:
                        d = line[5:]
                    if ev == "token":
                        first = first if first is not None else time.time() - t0
                        toks.append(d.get("text", "") if isinstance(d, dict) else str(d))
                    else:
                        events.append({"event": ev, "data": d})
    except Exception as e:  # noqa: BLE001  (the turn fails with the error recorded)
        events.append({"event": "client_error", "data": repr(e)})
    return {
        "answer_stream": "".join(toks),
        "events": events,
        "wall_s": round(time.time() - t0, 2),
        "first_token_s": round(first, 2) if first is not None else None,
    }


def _record(url: str, turn_id: str | None, chat_log: Path | None) -> dict[str, Any] | None:
    """The server's turn record: /api/chat/traces/<id>, which leaves out a turn naming a held or
    hidden run; then the chat log on disk when --chat-log is given."""
    if not turn_id:
        return None
    try:
        with OPENER.open(f"{url}/api/chat/traces/{turn_id}", timeout=30) as r:
            return json.loads(r.read())  # type: ignore[no-any-return]
    except (urllib.error.URLError, ValueError):
        pass
    if chat_log is not None:
        for f in sorted(chat_log.glob("2*.jsonl"), reverse=True):
            for ln in f.read_text(encoding="utf-8").splitlines():
                if turn_id in ln:
                    d = json.loads(ln)
                    if d.get("turn_id") == turn_id:
                        return d  # type: ignore[no-any-return]
    return None


def run_case(url: str, case: dict[str, Any], chat_log: Path | None) -> dict[str, Any]:
    msgs: list[dict[str, str]] = []
    turns = []
    for q in case["turns"]:
        msgs.append({"role": "user", "content": q})
        got = _post(url, list(msgs), case)
        start: Any = next((e["data"] for e in got["events"] if e["event"] == "trace_start"), {})
        rec = None
        for _ in range(10):  # the server writes the record just after the stream ends
            if rec := _record(
                url, start.get("turn_id") if isinstance(start, dict) else None, chat_log
            ):
                break
            time.sleep(0.5)
        turns.append({"question": q, **got, "record": rec})
        msgs.append(
            {"role": "assistant", "content": (rec or {}).get("answer") or got["answer_stream"]}
        )
    return {**case, "results": turns}


def tools_of(rec: dict[str, Any] | None) -> list[dict[str, str]]:
    return [{"name": str(n.get("name")), "model_text": str(n.get("model_text") or "")}
            for n in (rec or {}).get("nodes") or [] if n.get("type") == "tool"]  # fmt: skip


def check_live(res: dict[str, Any], k: int | None) -> dict[str, Any]:
    turns = []
    for i, t in enumerate(res["results"]):
        rec = t.get("record") or {}
        ans = rec.get("answer") or t.get("answer_stream") or ""
        tools = [x["model_text"] for x in tools_of(rec)]
        c = sc.check_turn(res, i, t["question"], ans, tools, rec.get("unverified") or [], k)
        errs = [e for e in t["events"] if e["event"] in ("error", "client_error")]
        if errs:
            c["fails"].insert(0, "lỗi: " + json.dumps(errs[0]["data"], ensure_ascii=False)[:160])
        if t["wall_s"] > SLOW_S.get(res["mode"], 60.0):
            c["warns"].append(f"chậm: {t['wall_s']} s")
        if any(sc.leaks_withheld(x, k) for x in tools):
            c["infos"] = ["dữ liệu công cụ gửi cho model có kết quả thi lại C70_R1"]
        c["verdict"] = "fail" if c["fails"] else ("warn" if c["warns"] else "pass")
        turns.append(c)
    return {
        "id": res["id"],
        "mode": res["mode"],
        "verdict": sc.worst(x["verdict"] for x in turns),
        "turns": turns,
    }


def _pct(xs: list[float], p: float) -> str:
    if not xs:
        return "-"
    xs = sorted(xs)
    return f"{xs[min(len(xs) - 1, round(p * (len(xs) - 1)))]:.1f}"


def print_table(results: list[dict[str, Any]], checks: list[dict[str, Any]]) -> None:
    for r, c in zip(results, checks):
        why = "; ".join(x for t in c["turns"] for x in t["fails"] + t["warns"])
        secs = ",".join(f"{t['wall_s']:.0f}" for t in r["results"])
        print(f"{c['id']:<5} {c['mode']:<11} {c['verdict']:<5} {secs:>9}s  {why[:120]}")
    print()
    print(
        f"{'mode':<11} {'n':>3} {'pass':>5} {'warn':>5} {'fail':>5}   wall p50/p90 (s)   first token p50/p90 (s)"
    )
    for mode in sorted({c["mode"] for c in checks}):
        cs = [c for c in checks if c["mode"] == mode]
        rs = [r for r in results if r["mode"] == mode]
        walls = [t["wall_s"] for r in rs for t in r["results"]]
        firsts = [
            t["first_token_s"] for r in rs for t in r["results"] if t["first_token_s"] is not None
        ]
        n = {v: sum(1 for c in cs if c["verdict"] == v) for v in ("pass", "warn", "fail")}
        print(
            f"{mode:<11} {len(cs):>3} {n['pass']:>5} {n['warn']:>5} {n['fail']:>5}   "
            f"{_pct(walls, 0.5):>6} / {_pct(walls, 0.9):<8}   {_pct(firsts, 0.5):>6} / {_pct(firsts, 0.9)}"
        )
    if walls := [t["wall_s"] for r in results for t in r["results"]]:
        print(f"{'all':<11} {len(checks):>3}   wall median {statistics.median(walls):.1f} s")


def cmd_live(a: argparse.Namespace) -> int:
    url = a.url.rstrip("/")
    if urlparse(url).port == 4178:
        print(
            "refused: port 4178 is the filming server; start a test server on another port",
            file=sys.stderr,
        )
        return 2
    cases = [c for c in sc.load_cases().values() if a.set == "all" or c["set"] == a.set]
    if a.only:
        keep = set(a.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    chat_log = Path(a.chat_log) if a.chat_log else None
    with cf.ThreadPoolExecutor(a.workers) as ex:
        results = list(ex.map(lambda c: run_case(url, c, chat_log), cases))
    k = sc.withheld_count()
    checks = [check_live(r, k) for r in results]
    (out / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "checks.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print_table(results, checks)
    print(
        f"\nleak test {'on' if k is not None else 'skipped (no FW_ROOT file)'} · results in {out}"
    )
    return 1 if any(c["verdict"] == "fail" for c in checks) else 0


# ------------------------------------------------------------------ pin
def fixture_turns(res: dict[str, Any], case: dict[str, Any], k: int | None) -> list[dict[str, Any]]:
    """The fixture turns of one live result: question, mode, answer, the tool rows without run N
    and C70_R1, unverified, and the verdict of today."""
    out = []
    for i, t in enumerate(res["results"]):
        rec = t.get("record") or {}
        answer = rec.get("answer") or t.get("answer_stream") or ""
        if sc.leaks_withheld(answer, k):
            raise SystemExit(f"{case['id']}.{i}: the answer gives the withheld count; not pinned")
        tools = [
            {"name": x["name"], "model_text": sc.strip_rows(x["model_text"])} for x in tools_of(rec)
        ]
        tools = [x for x in tools if x["model_text"].strip()]
        unv = [str(x) for x in rec.get("unverified") or []]
        turn = {"case": case["id"], "turn": i, "mode": case["mode"], "question": t["question"],
                "answer": answer, "tools": tools, "unverified": unv}  # fmt: skip
        turn["expect"] = replay_turn(turn, {case["id"]: case}, k)
        out.append(turn)
    return out


def cmd_pin(a: argparse.Namespace) -> int:
    cases, k = sc.load_cases(), sc.withheld_count()
    keep = set(a.cases.split(","))
    res = {
        r["id"]: r
        for r in json.loads(Path(a.results).read_text(encoding="utf-8"))
        if r["id"] in keep
    }
    missing = keep - set(res)
    if missing:
        print("not in the results: " + ",".join(sorted(missing)), file=sys.stderr)
        return 2
    fx = json.loads(sc.REPLAY.read_text(encoding="utf-8")) if sc.REPLAY.is_file() else {"turns": []}
    fx["turns"] = [t for t in fx["turns"] if t["case"] not in keep]
    for cid in sorted(keep, key=lambda x: list(cases).index(x)):
        new = fixture_turns(res[cid], cases[cid], k)
        fx["turns"] += new
        print(cid, [t["expect"]["verdict"] for t in new])
    order = list(cases)
    fx["turns"].sort(key=lambda t: (order.index(t["case"]), t["turn"]))
    write_fixture(fx)
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser(
        "replay", help="offline: pinned turns through the checks (CI runs this via pytest)"
    )
    r.add_argument("--update", action="store_true", help="re-pin the turns whose verdict moved")
    lv = sub.add_parser("live", help="manual: run the cases against a console URL")
    lv.add_argument("--url", required=True)
    lv.add_argument("--out", required=True, help="output dir for results.json and checks.json")
    lv.add_argument("--set", choices=["59", "deep", "all"], default="all")
    lv.add_argument("--only", default="", help="comma-separated case ids")
    lv.add_argument(
        "--chat-log",
        default="",
        help="the server's console/chat dir, for turns /api/chat/traces hides",
    )
    lv.add_argument("--workers", type=int, default=3)
    pn = sub.add_parser("pin", help="add turns of a live run to replay.json")
    pn.add_argument("--results", required=True)
    pn.add_argument("--cases", required=True)
    a = p.parse_args()
    return {"replay": cmd_replay, "live": cmd_live, "pin": cmd_pin}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
