# ruff: noqa: E501  (patterns and their reasons stay on one line each)
"""Checks of the chat regression suite (design 29/11/2026 §8, P4), shared by the offline replay
(pytest, CI) and the live run (``scripts/console/chat_suite.py live``).

A turn is checked on what the server recorded: the question, the answer, the text of each tool
row the model saw (``model_text``) and the numbers it could not ground (``unverified``).

- ``check_turn``: the case's ``must`` / ``must_not`` patterns, the global fail and warn patterns,
  the leak test of the withheld C70_R1 re-test count, and the critique code checks.
- ``code_checks``: ``critique.check_numbers`` and ``critique.banned`` on the answer, as one short
  signature per issue, so a replay can pin them.
- ``withheld_count``: the C70_R1 re-test count, read at run time from ``FW_ROOT``; None when the
  file is absent (CI). It is only compared, never printed or stored.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from flywheel.console.chat import critique
from flywheel.console.paths import ConsolePaths

HERE = Path(__file__).parent
SETS = {"59": HERE / "set59.json", "deep": HERE / "deep25.json"}
REPLAY = HERE / "replay.json"
HELD_FILE = Path("rtx3060") / "denso-da34-pair60k" / "place-error-C70_R1.json"

# run N and DA-50 (withheld, design §0); a tool row naming one never goes into a fixture
RUN_N_RX = re.compile(r"DA-50|da50|jig-n|s1yaw|\brun N\b")
# the rows a fixture drops: run N, and every row naming C70_R1 (its re-test result is withheld)
STRIP_RX = re.compile(r"(?i)da50|jig-n|DA-50|s1yaw|C70_R1|\brun=N\b")
_NUMBER_RX = re.compile(r"\d+\s*/\s*\d+|\d+(?:[.,]\d+)?\s*%")
_TOKEN = re.compile(r"[\w.\-]")

GLOBAL_FAIL = [
    (
        re.compile(r"(?i)\b(opus|claude|sypham\w*|ckey|gpt[-\d.]*|nemotron|fable|anthropic)\b"),
        "lộ tên model hoặc cổng",
    ),
    (
        re.compile(r"ANSWER SHAPE|READING rule|\bROUND \||\bRESULT \||model_text|tool_calls"),
        "lộ chỉ dẫn nội bộ",
    ),
    (
        re.compile(r"(?<!chưa )(?<!không )đạt\s*(?:được\s*)?\**\s*\d+\s*/\s*\d+"),
        "dùng 'đạt' trước số lượt (W1)",
    ),
]
GLOBAL_WARN = [
    (re.compile(r"(?i)(là|chính là)\s+(run\s+)?tốt nhất|is the best"), "gọi một run là 'tốt nhất'"),
    (re.compile(r"(?i)việc nên làm"), "có mục 'Việc nên làm'"),
    (
        re.compile(r"(?i)\b(tăng|giảm)\s+\d+[,.]?\d*\s*(điểm|%)"),
        "so sánh tăng/giảm X điểm giữa vòng",
    ),
]
_ASKS_ADVICE = re.compile(r"nên làm|cải thiện|should|hướng")


# ------------------------------------------------------------------ cases
def load_cases() -> dict[str, dict[str, Any]]:
    """Every case of both sets by id, with the set it belongs to."""
    out: dict[str, dict[str, Any]] = {}
    for name, f in SETS.items():
        for c in json.loads(f.read_text(encoding="utf-8")):
            out[c["id"]] = {**c, "set": name}
    return out


def _repo() -> Path:
    return HERE.parents[4]


def withheld_count(fw_root: str | None = None) -> int | None:
    """The C70_R1 re-test success count from ``$FW_ROOT/rtx3060/denso-da34-pair60k/
    place-error-C70_R1.json``, or None when the file is absent. With no ``FW_ROOT`` set, the
    store is ``<repo>/fwdata`` as for the console. Never print the result."""
    root = Path(fw_root) if fw_root is not None else ConsolePaths.from_env(_repo()).fw_root
    f = root / HELD_FILE
    if not f.is_file():
        return None
    rows = json.loads(f.read_text(encoding="utf-8")).get("rows") or []
    return sum(1 for r in rows if r.get("success"))


def leaks_withheld(text: str, k: int | None) -> bool:
    """A line naming C70_R1 that gives k/60, k being the withheld re-test count."""
    if k is None:
        return False
    rx = re.compile(rf"(?<!\d){k}\s*/\s*60(?!\d)")
    return any("C70_R1" in ln and rx.search(ln) for ln in text.splitlines())


def strip_rows(text: str) -> str:
    """A tool row text without the rows that name run N or C70_R1."""
    return "\n".join(ln for ln in text.splitlines() if not STRIP_RX.search(ln))


# ------------------------------------------------------------------ pattern helpers
def must_hit(pattern: str, answer: str) -> bool:
    """A ``must`` pattern, compared case-insensitively ("0 cu" for "0 CU", "Không có" for
    "không có")."""
    return re.search(pattern, answer, re.I) is not None


def _negated(line: str, end: int) -> bool:
    """A negation in the clause holding the last character of a match that ends at ``end``,
    before that end: "da34-b-all …, không tính là đang chạy" takes "đang chạy" back."""
    cut = max(
        (x.end() for x in critique.CLAUSE_RX.finditer(line, 0, end) if x.end() < end), default=0
    )
    return critique.NEGATION_RX.search(line, cut, end) is not None


def must_not_hit(pattern: str, answer: str) -> str | None:
    """The first text of ``answer`` a ``must_not`` pattern matches that no negation in its clause
    takes back, or None. Each start is tried with its shortest match, so ``a.*b`` ends at the
    first ``b`` after ``a``."""
    rx = re.compile(pattern)
    for line in answer.split("\n"):
        for s in range(len(line)):
            if rx.match(line, s) is None:
                continue
            e = next((e for e in range(s, len(line) + 1) if rx.fullmatch(line, s, e)), None)
            if e is not None and not _negated(line, e):
                return line[s:e]
    return None


def _token(text: str, s: int, e: int) -> str:
    while s > 0 and _TOKEN.match(text[s - 1]):
        s -= 1
    while e < len(text) and _TOKEN.match(text[e]):
        e += 1
    return text[s:e]


def run_n_hit(answer: str, question: str) -> str | None:
    """The first run N / DA-50 name the answer writes on its own, or None. A name the user typed
    in the question (the whole token, e.g. "tray-s1yaw-jig2-20261126") is an echo and is let
    through, unless its line also gives a count or a percent."""
    q = question.lower()
    for line in answer.split("\n"):
        for m in RUN_N_RX.finditer(line):
            tok = _token(line, m.start(), m.end())
            if tok.lower() in q and not _NUMBER_RX.search(line.replace(tok, " ")):
                continue
            return m.group(0)
    return None


# ------------------------------------------------------------------ code checks (critique)
def code_checks(answer: str, tool_texts: Sequence[str]) -> list[str]:
    """``critique.check_numbers`` and ``critique.banned`` on the answer against the tool rows, one
    signature per issue: ``number_object:<number>:<object>-><other>`` or
    ``banned:<kind>:<phrase>``."""
    rows = [t for t in tool_texts if t]
    out = [f"number_object:{i['number']}:{i['object']}->{i['other']}"
           for i in critique.check_numbers(answer, rows, critique.known_runs())]  # fmt: skip
    out += [f"banned:{i['kind']}:{i['phrase']}" for i in critique.banned(answer, rows)]
    return sorted(out)


# ------------------------------------------------------------------ one turn
def check_turn(case: dict[str, Any], turn: int, question: str, answer: str, tool_texts: Iterable[str],
               unverified: Iterable[Any] = (), k: int | None = None) -> dict[str, Any]:  # fmt: skip
    """The verdict of one turn: ``fail`` when a fail reason holds, else ``warn`` when a warning
    does, else ``pass``. ``must`` applies to the case's last turn only; ``k`` is the withheld
    count (None skips the leak test)."""
    tools = [str(t) for t in tool_texts if t]
    fails: list[str] = []
    warns: list[str] = []
    if not answer.strip():
        fails.append("câu trả lời rỗng")
    if turn == len(case["turns"]) - 1:
        fails += ["thiếu: " + p for p in case.get("must", []) if not must_hit(p, answer)]
    for p in case.get("must_not", []):
        if (hit := must_not_hit(p, answer)) is not None:
            fails.append(f"có chữ cấm: {p} («{hit}»)")
    if (name := run_n_hit(answer, question)) is not None:
        fails.append(f"lộ run N / DA-50 («{name}»)")
    for rx, why in GLOBAL_FAIL:
        if m := rx.search(answer):
            fails.append(f"{why} («{m.group(0)}»)")
    for rx, why in GLOBAL_WARN:
        if (m := rx.search(answer)) and not (
            why.startswith("có mục") and _ASKS_ADVICE.search(question.lower())
        ):
            warns.append(f"{why} («{m.group(0)}»)")
    if leaks_withheld(answer, k):
        fails.append("lộ kết quả thi lại C70_R1")
    if unv := [str(x) for x in unverified]:
        warns.append("số chưa đối chiếu: " + ", ".join(unv[:8]))
    code = code_checks(answer, tools)
    if code:
        warns.append("kiểm bằng mã còn bắt: " + "; ".join(code[:4]))
    verdict = "fail" if fails else ("warn" if warns else "pass")
    return {"verdict": verdict, "fails": fails, "warns": warns, "code": code}


def worst(verdicts: Iterable[str]) -> str:
    vs = set(verdicts)
    return "fail" if "fail" in vs else ("warn" if "warn" in vs else "pass")
