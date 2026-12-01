"""W5 on the answer itself: no line of an answer gives a test result to a held run.

``asks_held`` keeps the model away from a question about a run whose result is not presented
(C70_R1, and the train set only it uses). An answer to another question can still put a figure
next to that run: on 29/11/2026 a deep answer about round 1 wrote "C70_R1 sau vòng | 7/60 lượt
thành công", the 7/60 of B_70 read as the run train_progress lists as the round's next version.
The number check let it pass, since 7/60 is in the tool rows.

So the answer is checked line by line, after the count wording (W1) and before it is stored:

- a line or a list item that names a held run with a result (k/n, %, success or failure words, a
  CI or a rate) becomes the W5 sentence;
- in a table, a cell with a result in the row or the column of a held run becomes "—", and the
  W5 sentence follows the table;
- in a ```chart block, the series and the categories of a held run are dropped (the whole block
  when nothing is left), and the W5 sentence follows it.

Training progress (steps, loss, hours, GPU, CU) is not a result: the checklist lets the console
show it for C70_R1, so a progress line stays as it is.

On the stream, a line is sent only up to its first digit or the first letters of a held name;
the rest waits for the end of the line, so a held figure is never on screen. When a line that was
partly sent is rewritten, the stream takes the answer back (``retract``) and sends it again,
rewritten, so the answer on screen is the stored one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

RESULT_RX = re.compile(
    r"\d+\s*/\s*\d+|\d+(?:[.,]\d+)?\s*%|thành công|thất bại|khoảng tin cậy|tỉ lệ|tỷ lệ|"
    r"\bsuccess(?:es|ful)?\b|\bfail(?:s|ed|ures?)?\b|\bCI\b|confidence interval|\brates?\b",
    re.I,
)
# training progress, which a held run may show: steps, loss, hours, size, cost
_NUM = r"\d[\d.,   ]*"
PROGRESS_RX = re.compile(
    rf"{_NUM}(?:/\s*{_NUM})?\s*(?:bước|steps?)\b(?:\s*/\s*(?:giây|s)\b)?"
    rf"|\bloss\b\s*(?:cuối|final|=|:)?\s*{_NUM}"
    rf"|{_NUM}\s*(?:h|giờ|hours?|CU|USD|GB|GiB)(?![\w])",
    re.I,
)
_MARK_RX = re.compile(r"\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)?")
_SEP_RX = re.compile(r"^:?-{2,}:?$")
# a table column or row label about training progress: its cells are progress, not results
_PROGRESS_HEAD_RX = re.compile(
    r"bước(?!\s*(?:đặt|buông|nhấc|tiếp cận|bê|cầm|mang|đứng|đi|nâng))|"
    r"(?<!place )(?<!lift )(?<!approach )(?<!carry )(?<!release )\bsteps?\b|"
    r"\bloss\b|giờ|\bhours?\b|\bGPU\b|\bVM\b|\bCU\b|\bUSD\b|chi phí|\bcost\b|"
    r"thời gian|\btime\b|tốc độ|\bspeed\b|throughput|checkpoint",
    re.I,
)
# what is a result even in a progress column: a share, success or failure words, a CI
_HARD_RX = re.compile(
    r"\d+(?:[.,]\d+)?\s*%|thành công|thất bại|khoảng tin cậy|\bsuccess|\bfail|\bCI\b|confidence",
    re.I,
)
_BLANK = ("", "—", "–", "-")
Event = tuple[str, str]


def names() -> list[str]:
    """The held runs and the train sets only they use, each also without its underscores."""
    from .tools_round import _held_names

    out: list[str] = []
    for n in _held_names():
        for v in (n, n.replace("_", "")):
            if v and v not in out:
                out.append(v)
    return out


def _rx(names: Sequence[str]) -> re.Pattern[str] | None:
    if not names:
        return None
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![\w])(?:{alt})(?![\w])", re.I)


def named(text: str, held: Sequence[str]) -> bool:
    """True when ``text`` names a held run or a train set only it uses (``names``)."""
    rx = _rx(held)
    return bool(rx and rx.search(text))


def has_result(text: str) -> bool:
    """A test result in ``text`` once its training progress is set aside."""
    return bool(RESULT_RX.search(PROGRESS_RX.sub(" ", text)))


class _Lines:
    """The line rewrite, with the table and code-block state it needs."""

    def __init__(self, names: Sequence[str], sentence: str) -> None:
        self.names, self.w5, self.rx = list(names), sentence, _rx(names)
        self.changed = 0
        self._reset_block()
        self.last = ""

    def _reset_block(self) -> None:
        self.table, self.cols, self.table_hit = False, set[int](), False
        self.progress_cols = set[int]()
        self.fence: str | None = None
        self.fence_line = ""
        self.block: list[str] = []

    def named(self, text: str) -> bool:
        return bool(self.rx and self.rx.search(text))

    def _emit(self, text: str) -> str:
        self.last = text
        return text

    def _w5_line(self, line: str) -> str | None:
        self.changed += 1
        if self.last.strip().endswith(self.w5):
            return None  # the sentence once, not once per line
        mark = _MARK_RX.match(line)
        return self._emit((mark.group(0) if mark else "") + self.w5)

    def _after(self) -> str:
        """The W5 sentence after a table or a chart that lost a held figure."""
        return "" if self.last.strip().endswith(self.w5) else "\n" + self.w5

    def _cells(self, s: str) -> list[str]:
        inner = s.strip()
        inner = inner[1:] if inner.startswith("|") else inner
        inner = inner[:-1] if inner.endswith("|") else inner
        return inner.split("|")

    def _row(self, line: str) -> str:
        cells = self._cells(line)
        if not self.table:  # the header: which columns are a held run
            self.table, self.cols = True, {j for j, c in enumerate(cells) if self.named(c)}
            self.progress_cols = {j for j, c in enumerate(cells) if _PROGRESS_HEAD_RX.search(c)}
            out = []
            for c in cells:
                if self.named(c) and has_result(c) and self.rx:
                    m = self.rx.search(c)
                    c, self.table_hit = f" {m.group(0) if m else ''} ", True
                    self.changed += 1
                out.append(c)
            return self._emit("|" + "|".join(out) + "|") if self.table_hit else self._emit(line)
        if all(_SEP_RX.match(c.strip()) for c in cells if c.strip()):
            return self._emit(line)
        row_held = any(self.named(c) for c in cells)
        label = next((c for c in cells if c.strip()), "")
        progress_row = bool(_PROGRESS_HEAD_RX.search(label))  # "Bước train", "Giờ VM", "GPU"
        out, hit = [], False
        for j, c in enumerate(cells):
            progress = progress_row or j in self.progress_cols
            res = _HARD_RX.search(c) if progress else has_result(c)
            if c.strip() not in _BLANK and res and (j in self.cols or row_held):
                if self.named(c) and self.rx:
                    m = self.rx.search(c)
                    c = f" {m.group(0) if m else ''} "
                else:
                    c = " — "
                hit = True
            out.append(c)
        if not hit:
            return self._emit(line)
        self.changed += 1
        self.table_hit = True
        return self._emit("|" + "|".join(out) + "|")

    def _chart(self, body: str) -> str | None:
        """A chart block without the held run: None when nothing is left of it."""
        try:
            obj: Any = json.loads(body)
        except ValueError:
            return None if self.named(body) else body
        if not isinstance(obj, dict):
            return body
        hit = False
        xs = obj.get("x")
        drop = set()
        if isinstance(xs, list):
            drop = {i for i, x in enumerate(xs) if self.named(str(x))}
        series = []
        for s in obj.get("series") or []:
            if isinstance(s, dict) and self.named(str(s.get("name") or "")):
                hit = True
                continue
            if drop and isinstance(s, dict):
                for k in ("data", "values"):
                    if isinstance(s.get(k), list):
                        s = {**s, k: [v for i, v in enumerate(s[k]) if i not in drop]}
            series.append(s)
        if drop and isinstance(xs, list):
            obj["x"] = [x for i, x in enumerate(xs) if i not in drop]
            hit = True
        if not hit:
            return body
        obj["series"] = series
        if not series or (isinstance(obj.get("x"), list) and not obj["x"]):
            return None
        return json.dumps(obj, ensure_ascii=False)

    def _close_fence(self, line: str) -> str | None:
        lang, body, head = self.fence or "code", self.block, self.fence_line
        self.fence, self.block = None, []
        text = "\n".join(body)
        if lang == "chart":
            fixed = self._chart(text)
        elif self.named(text) and has_result(text):
            fixed = "\n".join(x for x in body if not (self.named(x) and has_result(x)))
        else:
            fixed = text
        if fixed == text:
            return self._emit("\n".join([head, *body, line]))
        self.changed += 1
        if fixed is None or not fixed.strip():
            return self._emit(self.w5) if not self.last.strip().endswith(self.w5) else None
        tail = self._after()
        return self._emit("\n".join([head, fixed, line]) + tail)

    def line(self, line: str) -> str | None:
        """One complete line, rewritten; None writes nothing (a dropped line, or one in a block)."""
        s = line.strip()
        if self.fence is not None:
            if s.startswith("```"):
                return self._close_fence(line)
            self.block.append(line)
            return None  # the whole block is written at its closing fence
        if s.startswith("|"):
            return self._row(line)
        pre = self._end_table(bool(s))
        if s.startswith("```"):
            self.fence, self.fence_line = s[3:].strip().lower() or "code", line
            return pre[:-1] if pre else None  # the fence itself is written with its block
        if self.named(line) and has_result(line):
            w = self._w5_line(line)
            return (pre or "") + w if w is not None else (pre[:-1] if pre else None)
        return (pre or "") + self._emit(line)

    def _end_table(self, non_blank: bool) -> str | None:
        """What a table that lost a held figure needs after it (the W5 sentence), at its end."""
        if not self.table:
            return None
        hit = self.table_hit
        self.table, self.cols, self.table_hit = False, set(), False
        self.progress_cols = set()
        if not hit or self.last.strip().endswith(self.w5):
            return None
        self.last = self.w5
        return "\n" + self.w5 + "\n" + ("\n" if non_blank else "")

    def end(self) -> str:
        """What the end of the answer still owes: an open block, the sentence after a table."""
        out = ""
        if self.fence is not None:
            body, lang, head = self.block, self.fence, self.fence_line
            self.fence, self.block = None, []
            text = "\n".join(body)
            fixed = self._chart(text) if lang == "chart" else text
            if fixed is None:
                self.changed += 1
                out = self.w5
            else:
                out = "\n".join([head, fixed])
        elif self.table and self.table_hit:
            out = "\n" + self.w5
        self._reset_block()
        return out


def fix(text: str, held: Sequence[str], sentence: str) -> str:
    """The whole answer with no held result in it (the text stored and checked)."""
    if not held or not text:
        return text
    lines = _Lines(held, sentence)
    out = [w for w in (lines.line(x) for x in text.split("\n")) if w is not None]
    tail = lines.end()
    return "\n".join([*out, tail] if tail else out)


class Stream:
    """The same rewrite on a token stream. ``feed`` and ``flush`` return events to send:
    ``("token", text)``, or ``("retract", "")`` then the whole answer so far, rewritten."""

    def __init__(self, held: Sequence[str], sentence: str) -> None:
        self.held, self.sentence = list(held), sentence
        self.rx = _rx(held)
        self.reset()

    def reset(self) -> None:
        """After the answer on screen was taken back (A9): nothing is shown."""
        self.lines = _Lines(self.held, self.sentence)
        self.shown = ""  # the answer on screen, every line before the current one included
        self.cur = ""  # the current line: its first ``sent`` characters are on screen
        self.sent = 0

    @property
    def changed(self) -> int:
        return self.lines.changed

    def _safe(self) -> int:
        """How much of the current line can go out before its end: up to its first digit or
        the first letters of a held name; nothing of a table row, a code block or a fence."""
        s = self.cur.lstrip()
        if self.lines.fence is not None or not s or s[0] in "|`":
            return self.sent
        cut = len(self.cur)
        if m := re.search(r"\d", self.cur):
            cut = min(cut, m.start())
        if self.rx and (m := self.rx.search(self.cur)):
            cut = min(cut, m.start())
        low = self.cur.lower()
        for n in self.held:  # a held name still being written ("C70_" of "C70_R1")
            for k in range(min(len(n), len(low)), 0, -1):
                if low.endswith(n[:k].lower()):
                    cut = min(cut, len(low) - k)
                    break
        return max(cut, self.sent)

    def _out(self, text: str) -> list[Event]:
        self.shown += text
        return [("token", text)] if text else []

    def _line_done(self, rewritten: str | None, newline: bool) -> list[Event]:
        head = self.cur[: self.sent]
        new = "" if rewritten is None else rewritten + ("\n" if newline else "")
        self.cur, self.sent = "", 0
        if new.startswith(head):
            return self._out(new[len(head) :])
        # a line partly on screen was rewritten: take the answer back and send it again
        self.shown = self.shown[: len(self.shown) - len(head)] + new
        return [("retract", ""), ("token", self.shown)] if self.shown else [("retract", "")]

    def feed(self, token: str) -> list[Event]:
        if not self.held:
            return self._out(token)
        self.cur += token
        events: list[Event] = []
        while "\n" in self.cur:
            ln, rest = self.cur.split("\n", 1)
            self.cur = ln
            events += self._line_done(self.lines.line(ln), True)
            self.cur = rest
        safe = self._safe()
        if safe > self.sent:
            events += self._out(self.cur[self.sent : safe])
            self.sent = safe
        return events

    def flush(self) -> list[Event]:
        """The end of a generation: its last line is complete, an open block is closed."""
        if not self.held:
            return []
        events: list[Event] = []
        if self.cur:
            events += self._line_done(self.lines.line(self.cur), False)
        tail = self.lines.end()
        if tail:
            sep = "" if not self.shown or self.shown.endswith("\n") else "\n"
            events += self._out(sep + tail)
        return events
