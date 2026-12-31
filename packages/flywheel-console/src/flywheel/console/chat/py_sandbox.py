# ruff: noqa: E501
"""Isolated read-only Python analytics sandbox ("Terminal Python Realtime") for the Console agent.

Runs short, AST-whitelisted Python snippets in an isolated subprocess (``python -I`` with empty
environment, CPU/RAM/file-size rlimits, no filesystem or network access) against a sanitized,
in-memory snapshot of the presented Console index (``HOSTED`` public filter, ``withhold_runs`` and
``withhold_eval`` already stripped). Every emitted value is returned both as ``PY_CALC`` / ``PY_ROW``
pipe-DSL lines (so ``numbers.py`` and ``critique.py`` verify and entity-bind every computed number)
and as a structured ``ui`` table carrying ``terminal`` metadata for live UI rendering.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import time
from typing import Any

from .common import Result, catalog, cols, fail, fmtv, hidden_runs, result, story, table
from .tools_round import NOT_PRESENTED, Say, held_runs, manifest, row

MAX_CODE_CHARS = 4000
MAX_AST_NODES = 600
TIMEOUT_S = 4.5
CPU_LIMIT_S = 3
MEM_LIMIT_BYTES = 256 * 1024 * 1024  # 256 MiB
MAX_EMIT_ROWS = 40
MAX_STDOUT_CHARS = 3000
SANDBOX_ROOM = 12000

SAFE_MODULES = frozenset(
    {"math", "statistics", "collections", "itertools", "functools", "json", "re"}
)

FORBIDDEN_CALLS = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "__import__",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "memoryview",
        "help",
        "exit",
        "quit",
    }
)

FORBIDDEN_NODES = (
    ast.Global,
    ast.Nonlocal,
    ast.AsyncFunctionDef,
    ast.AsyncFor,
    ast.AsyncWith,
    ast.Await,
    ast.Yield,
    ast.YieldFrom,
    ast.ClassDef,
)


def validate_code(code: str) -> str | None:
    """Return an error string if ``code`` violates the read-only AST whitelist, else None."""
    if not isinstance(code, str) or not code.strip():
        return "Empty Python snippet."
    if len(code) > MAX_CODE_CHARS:
        return f"Code exceeds {MAX_CODE_CHARS} characters."
    try:
        tree = ast.parse(code, filename="<sandbox>", mode="exec")
    except SyntaxError as exc:
        return f"SyntaxError at line {exc.lineno}: {exc.msg}"

    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        return f"Code is too complex ({len(nodes)} AST nodes; limit is {MAX_AST_NODES})."

    for node in nodes:
        if isinstance(node, FORBIDDEN_NODES):
            return f"Disallowed syntax construct: {type(node).__name__}."
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top not in SAFE_MODULES:
                    return f"Import of '{alias.name}' is not allowed. Allowed: {sorted(SAFE_MODULES)}."
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".", 1)[0]
            if node.level != 0 or top not in SAFE_MODULES:
                return f"Import from '{node.module}' is not allowed. Allowed: {sorted(SAFE_MODULES)}."
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                return f"Access to private/dunder attribute '{node.attr}' is forbidden."
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in FORBIDDEN_CALLS:
                return f"Identifier '{node.id}' is forbidden in the read-only sandbox."
    return None


def _first_failed_step(steps_map: Any, order: list[str]) -> str | None:
    if not isinstance(steps_map, dict):
        return None
    for st in order:
        if steps_map.get(st) is False:
            return st
    return None


def build_snapshot() -> dict[str, Any]:
    """Build a clean, read-only data dictionary stripped of all hidden/withheld/non-public records."""
    hide = hidden_runs()
    held = set(held_runs())
    banned = set(hide.ids) | held
    s = story()
    cat = catalog()
    man = manifest()

    j = s.get("jig") if isinstance(s.get("jig"), dict) else {}
    step_order = [str(x) for x in (j.get("steps") or [])]

    rollouts: list[dict[str, Any]] = []
    for r in j.get("rollouts") or []:
        if not isinstance(r, dict) or str(r.get("run") or "") in banned:
            continue
        rollouts.append(
            {
                "ep": r.get("ep"),
                "run": r.get("run"),
                "level": r.get("level"),
                "seed": r.get("seed"),
                "repeat": r.get("repeat"),
                "success": bool(r.get("success")),
                "failure": r.get("failure"),
                "dist_cm": r.get("dist_cm"),
                "yaw_deg": r.get("yaw_deg"),
                "tray_z": r.get("tray_z"),
                "sim_s": r.get("sim_s"),
                "steps": dict(r.get("steps") or {}) if isinstance(r.get("steps"), dict) else {},
                "latch_t": dict(r.get("latch_t") or {}) if isinstance(r.get("latch_t"), dict) else {},
                "first_failed_step": _first_failed_step(r.get("steps"), step_order),
            }
        )

    conditions: list[dict[str, Any]] = []
    for c in j.get("conditions") or []:
        if not isinstance(c, dict) or str(c.get("run") or "") in banned:
            continue
        conditions.append(
            {
                "run": c.get("run"),
                "level": c.get("level"),
                "seed": c.get("seed"),
                "passed": c.get("passed"),
                "n": c.get("n", 3),
                "main_failure": c.get("main_failure"),
                "mean_dist_cm": c.get("mean_dist_cm"),
                "mean_yaw_deg": c.get("mean_yaw_deg"),
            }
        )

    runs: list[dict[str, Any]] = []
    for src_round, entries in (("tray-r1", s.get("runs") or []), ("tray-jig-r1", j.get("runs") or [])):
        for e in entries:
            if not isinstance(e, dict):
                continue
            rid = str(e.get("branch") or e.get("run") or "")
            if not rid or rid in banned or hide.mentions(rid):
                continue
            pts = e.get("loss") if isinstance(e.get("loss"), list) else []
            vals = [float(p[1]) for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2 and isinstance(p[1], (int, float))]
            runs.append(
                {
                    "run": rid,
                    "round": src_round,
                    "scene": e.get("scene") or ("jig2" if src_round == "tray-jig-r1" else "tray"),
                    "step": e.get("step"),
                    "ckpt_step": e.get("ckpt_step"),
                    "max_steps": e.get("max_steps"),
                    "steps_per_s": e.get("steps_per_s"),
                    "loss_first": vals[0] if vals else None,
                    "loss_last": vals[-1] if vals else None,
                    "loss_min": min(vals) if vals else None,
                    "groups_first": dict(e.get("groups_first") or {}),
                    "groups_last": dict(e.get("groups_last") or {}),
                }
            )

    evals: dict[str, dict[str, Any]] = {}
    pair = s.get("pair") if isinstance(s.get("pair"), dict) else {}
    for pr in pair.get("runs") or []:
        if isinstance(pr, dict) and str(pr.get("run") or "") not in banned:
            evals[str(pr["run"])] = {
                "run": pr["run"],
                "round": "tray-r1",
                "n": pr.get("n"),
                "successes": pr.get("successes"),
                "rate": pr.get("p"),
                "ci": pr.get("wilson"),
                "failures": dict(pr.get("failures") or {}),
                "levels": dict(pr.get("levels") or {}),
                "step_pass": dict(pr.get("step_pass") or {}),
            }
    for ev in j.get("evals") or []:
        if isinstance(ev, dict) and str(ev.get("run") or "") not in banned and ev.get("status") != "withheld":
            h = ev.get("headline") if isinstance(ev.get("headline"), dict) else {}
            evals[str(ev["run"])] = {
                "run": ev["run"],
                "round": "tray-jig-r1",
                "n": h.get("n"),
                "conditions": h.get("conditions"),
                "successes": h.get("successes"),
                "rate": h.get("p"),
                "ci": h.get("ci"),
                "failures": dict(h.get("failures") or {}),
                "levels": dict(ev.get("levels") or {}),
                "step_pass": dict(h.get("step_pass") or {}),
            }

    datasets: list[dict[str, Any]] = []
    for d in cat.get("rows") or []:
        if not isinstance(d, dict):
            continue
        did = str(d.get("id") or "")
        if not did or did in banned or hide.mentions(json.dumps(d, ensure_ascii=False, default=str)):
            continue
        datasets.append(
            {
                "id": did,
                "title": d.get("title"),
                "kind": d.get("kind"),
                "data_type": d.get("data_type"),
                "task": d.get("task"),
                "episodes": d.get("episodes"),
                "frames": d.get("frames"),
                "hours": d.get("hours"),
                "fps": d.get("fps"),
                "qa": d.get("qa"),
                "story": d.get("story"),
                "parents": list(d.get("parents") or []),
            }
        )

    comparisons = [
        dict(c)
        for c in (pair.get("comparisons") or [])
        if isinstance(c, dict)
        and str(c.get("variant") or "") not in banned
        and str(c.get("baseline") or "") not in banned
    ]

    rounds_meta = [
        {"id": r.get("id"), "scene": r.get("scene"), "scorer_version": r.get("scorer_version"), "max_steps": r.get("max_steps")}
        for r in (man.get("rounds") or [])
        if isinstance(r, dict)
    ]

    return {
        "rollouts": rollouts,
        "conditions": conditions,
        "runs": runs,
        "evals": evals,
        "datasets": datasets,
        "comparisons": comparisons,
        "failure_table": s.get("failure_table") or {},
        "ledger": s.get("ledger") or [],
        "rounds": rounds_meta,
    }


_RUNNER_SCRIPT = r"""
import builtins
import collections
import functools
import io
import itertools
import json
import math
import re
import resource
import statistics
import sys

def _set_limits():
    mem = int(sys.argv[1])
    cpu = int(sys.argv[2])
    for lim, val in (
        (resource.RLIMIT_CPU, (cpu, cpu)),
        (resource.RLIMIT_FSIZE, (0, 0)),
    ):
        try:
            resource.setrlimit(lim, val)
        except Exception:
            pass
    try:
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    except Exception:
        pass

_set_limits()
payload = json.loads(sys.stdin.read())
code = payload["code"]
data = payload["data"]

emitted = []
out_buf = io.StringIO()

def _clean_val(v):
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return str(v)
        return round(v, 6)
    if isinstance(v, (list, tuple)):
        return [_clean_val(x) for x in v[:20]]
    if isinstance(v, dict):
        return {str(k): _clean_val(val) for k, val in list(v.items())[:20]}
    return str(v)

def emit(metric, value, **scope):
    if len(emitted) < 40:
        row = {str(k): _clean_val(v) for k, v in scope.items() if v is not None}
        row["metric"] = str(metric)
        row["value"] = _clean_val(value)
        emitted.append(row)

def emit_row(**fields):
    if len(emitted) < 40:
        emitted.append({str(k): _clean_val(v) for k, v in fields.items() if v is not None})

def _safe_print(*args, sep=" ", end="\n"):
    txt = sep.join(str(a) for a in args) + end
    if out_buf.tell() + len(txt) <= 3000:
        out_buf.write(txt)

def quantile(xs, q):
    vals = sorted(float(x) for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool))
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = max(0.0, min(1.0, float(q))) * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)

def pearson(xs, ys):
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if isinstance(x, (int, float)) and isinstance(y, (int, float))]
    if len(pairs) < 2:
        return None
    mx = sum(p[0] for p in pairs) / len(pairs)
    my = sum(p[1] for p in pairs) / len(pairs)
    num = sum((x - mx) * (y - my) for x, y in pairs)
    denx = math.sqrt(sum((x - mx) ** 2 for x, _ in pairs))
    deny = math.sqrt(sum((y - my) ** 2 for _, y in pairs))
    return num / (denx * deny) if denx > 0 and deny > 0 else 0.0

def _ranks(vals):
    indexed = sorted(enumerate(vals), key=lambda iv: iv[1])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks

def spearman(xs, ys):
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if isinstance(x, (int, float)) and isinstance(y, (int, float))]
    if len(pairs) < 2:
        return None
    return pearson(_ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs]))

SAFE_MODULES = {
    "math": math,
    "statistics": statistics,
    "collections": collections,
    "itertools": itertools,
    "functools": functools,
    "json": json,
    "re": re,
}

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    top = name.split(".", 1)[0]
    if level != 0 or top not in SAFE_MODULES:
        raise ImportError(f"Module '{name}' is blocked in sandbox")
    return SAFE_MODULES[top]

SAFE_BUILTINS = {
    "__import__": _safe_import,
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "divmod": divmod,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "frozenset": frozenset,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "pow": pow,
    "print": _safe_print,
    "range": range,
    "reversed": reversed,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "True": True,
    "False": False,
    "None": None,
    "ValueError": ValueError,
    "KeyError": KeyError,
    "IndexError": IndexError,
    "ZeroDivisionError": ZeroDivisionError,
    "TypeError": TypeError,
}

env = {
    "__builtins__": SAFE_BUILTINS,
    "DATA": data,
    "rollouts": data["rollouts"],
    "conditions": data["conditions"],
    "runs": data["runs"],
    "evals": data["evals"],
    "datasets": data["datasets"],
    "comparisons": data["comparisons"],
    "failure_table": data["failure_table"],
    "ledger": data["ledger"],
    "rounds": data["rounds"],
    "emit": emit,
    "emit_row": emit_row,
    "quantile": quantile,
    "pearson": pearson,
    "spearman": spearman,
    "mean": statistics.fmean,
    "median": statistics.median,
    "math": math,
    "statistics": statistics,
    "collections": collections,
    "itertools": itertools,
}

try:
    exec(compile(code, "<sandbox>", "exec"), env, env)
    if not emitted and "result" in env and env["result"] is not None:
        res_val = env["result"]
        if isinstance(res_val, list) and res_val and all(isinstance(x, dict) for x in res_val):
            for item in res_val[:40]:
                emit_row(**item)
        elif isinstance(res_val, dict):
            for k, v in list(res_val.items())[:40]:
                emit(k, v)
        else:
            emit("result", res_val)
    sys.stdout.write(json.dumps({"ok": True, "rows": emitted, "stdout": out_buf.getvalue()}, ensure_ascii=False))
except Exception as exc:
    sys.stdout.write(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}", "stdout": out_buf.getvalue()}, ensure_ascii=False))
"""


def run_sandbox(code: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate and execute ``code`` in an isolated read-only Python subprocess."""
    err = validate_code(code)
    if err is not None:
        return {"ok": False, "error": err, "rows": [], "stdout": "", "ms": 0}

    snap = data if data is not None else build_snapshot()
    payload = json.dumps({"code": code, "data": snap}, ensure_ascii=False, default=str)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _RUNNER_SCRIPT, str(MEM_LIMIT_BYTES), str(CPU_LIMIT_S)],
            input=payload,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            env={"PYTHONIOENCODING": "utf-8"},
            stdin=subprocess.PIPE,
        )
    except subprocess.TimeoutExpired:
        ms = int((time.monotonic() - t0) * 1000)
        return {
            "ok": False,
            "error": f"Execution timed out after {TIMEOUT_S}s.",
            "rows": [],
            "stdout": "",
            "ms": ms,
        }
    ms = int((time.monotonic() - t0) * 1000)
    if proc.returncode != 0 and not proc.stdout.strip():
        stderr = (proc.stderr or "").strip().splitlines()[-1:] or ["process terminated by resource limit"]
        return {"ok": False, "error": f"Sandbox process failed: {stderr[0]}", "rows": [], "stdout": "", "ms": ms}
    try:
        parsed = json.loads(proc.stdout)
    except ValueError:
        return {"ok": False, "error": "Invalid JSON returned from sandbox worker.", "rows": [], "stdout": "", "ms": ms}
    parsed["ms"] = ms
    parsed.setdefault("rows", [])
    parsed.setdefault("stdout", "")
    return parsed


def _fmt_cell(say: Say, v: Any) -> Any:
    if isinstance(v, float):
        if v == int(v):
            return int(v)
        return say.num(v, 4 if abs(v) < 1 else 2)
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return v


def python_analyze(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """Tool entrypoint: run realtime read-only Python analysis over sanitized Console data."""
    say = Say(ctx.get("lang"))
    code = str(args.get("code") or "").strip()
    purpose = str(args.get("purpose") or say("Phân tích Python realtime", "Realtime Python analysis")).strip()
    hide = hidden_runs()
    if hide.mentions(code) or hide.mentions(purpose):
        text = say(*NOT_PRESENTED)
        out = result({"type": "text", "text": text}, row("HELD", [("result", text)]))
        out["answer"] = text
        return out

    res = run_sandbox(code)
    if not res.get("ok"):
        err_msg = str(res.get("error") or "Sandbox execution error")
        ui_err = {
            "type": "text",
            "text": f"Python error: {err_msg}",
            "terminal": {"purpose": purpose, "code": code, "ms": res.get("ms", 0), "stdout": res.get("stdout", ""), "ok": False, "error": err_msg},
        }
        out = fail(f"Python sandbox error: {err_msg}")
        out["ui"] = ui_err
        return out

    raw_rows: list[dict[str, Any]] = [r for r in res.get("rows") or [] if isinstance(r, dict)][:MAX_EMIT_ROWS]
    stdout = str(res.get("stdout") or "").strip()[:MAX_STDOUT_CHARS]

    if not raw_rows and stdout:
        for idx, ln in enumerate(stdout.splitlines()[:MAX_EMIT_ROWS], 1):
            if ln.strip():
                raw_rows.append({"line": idx, "output": ln.strip()})

    lines = [row("PY_TERMINAL", [("purpose", purpose), ("ms", res.get("ms", 0)), ("rows", len(raw_rows))])]
    col_keys: list[str] = []
    ui_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        pairs: list[tuple[str, Any]] = []
        u_row: dict[str, Any] = {}
        for k, v in r.items():
            if hide.mentions(str(k)) or hide.mentions(str(v)):
                continue
            if k not in col_keys:
                col_keys.append(k)
            fv = _fmt_cell(say, v)
            pairs.append((k, fv if fv is not None else fmtv(v)))
            u_row[k] = fv
        if pairs:
            lines.append(row("PY_CALC", pairs))
            ui_rows.append(u_row)

    if stdout and not hide.mentions(stdout):
        for ln in stdout.splitlines()[:15]:
            if ln.strip():
                lines.append(row("PY_STDOUT", [("text", ln.strip())]))

    columns = cols(*(col_keys or ["result"]))
    ui = table(purpose, columns, ui_rows, total=len(ui_rows))
    ui["terminal"] = {
        "purpose": purpose,
        "code": code,
        "ms": res.get("ms", 0),
        "stdout": stdout,
        "ok": True,
    }
    model_txt = "\n".join(lines)
    out = result(ui, model_txt)
    out["model"] = model_txt[:SANDBOX_ROOM]
    return out
