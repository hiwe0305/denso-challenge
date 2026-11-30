"""W1 wording in chat answers (docs/he/tray-jig.md §2): "đạt" / "met" is the verdict of a CI
lower bound reaching a mark, never a count.

The prompt says so, yet a live replay on 28/11/2026 still wrote "M đạt 136/180 lượt thành
công" in two answers of three, so the stream rewrites "<x> đạt <k>/<n>" to "<x>: <k>/<n>"
(", <k>/<n>" after a comma). "đạt mốc 80 %" and "đạt 70 %" are left as they are, and so are
"chưa đạt <k>/<n>" and "không đạt <k>/<n>". A live answer on 30/11/2026 still shipped "bước đặt
khay **đạt 161/180 lượt (89,4 %)**": the rewrite then wanted a space right before the verb, so
the bold marks opened on it hid it; now it is sent as "bước đặt khay: **161/180 lượt (89,4 %)**".
Where no word stands before the verb (a line, a "(" or a table cell that starts with it) only the
verb goes: "| đạt 161/180 |" is sent as "| 161/180 |".

Ids are written as the rows give them, digits only (Website, 29/11/2026): a model that writes
"seed 1.000.103" has it sent as "seed 1000103", but only when 1000103 is an id (seed, episode
index i, step id) in the turn's tool rows; a count such as "1.037 episode" stays as written.

Next steps only when the question asks for them (answer shape §5, Website 29/11/2026): the
prompt says so, yet answers to V1, S1, P1, N2 and R2 still ended with "**Việc nên làm:** train
run đối chứng K…". For a question that does not ask what to do, a line that starts with such a
heading is dropped, with the bullets under it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

# " đạt 136/180", ", đạt được 47/60", " met **10/60", " **đạt 161/180" (bold opened on the verb),
# "**M** đạt 5/10", "(đạt 5/10)": the word, the spaces and bold marks before it, before a count.
# A match starts at the last mark of the text before it (never after a space or inside "**"), so
# the look-behinds see the word before the gap.
_FIX = re.compile(
    r"(?<![ \t])(?<!chưa)(?<!không)(?<!not)(,?)([ \t]*)(?<!\*)(\**)(?<!\w)"
    r"(?:đạt(?:\s+được)?|met)(?![^\W\d])(\**)(\s*)(?=\**\s*\d+\s*/\s*\d)",
    re.I,
)
# what the stream keeps back: trailing spaces and bold marks (a "đạt" may follow), the last,
# unfinished word, and a "đạt" still waiting for its count
_TAIL = re.compile(
    r",?[ \t]*\**(?:(?:đạt(?:\s+được)?|met)(?![^\W\d])\**\s*\**\s*(?:\d+\s*/?\s*)?)?[^\s]*$", re.I
)
_CTX = 8  # released characters kept for the look-behinds ("không", "chưa", "not") and the mark
# a mark after which the count goes on after a colon ("M: 136/180", "khay: **161/180")
_SUBJECT = re.compile(r"[\w)\]*\"'”%]")


# the keys whose values are ids, and a number grouped by dots or commas ("1.000.103", "1,000,103")
ID_KEYS = ("seed", "i", "ep", "episode", "episode_index", "episode_id", "step_id", "idx", "index")
_ID_VAL = re.compile(r"(?:^|\|[ \t]*)(?:" + "|".join(ID_KEYS) + r")=([^|\n]+)", re.M)
_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}([.,])\d{3}(?:\1\d{3})*(?![\d]|[.,]\d)")


def ids_in(texts: Iterable[Any]) -> frozenset[str]:
    """The ids of four digits or more in tool rows ("seed=1000103", "ep=M/l2-s1000103-r1")."""
    out: set[str] = set()
    for t in texts:
        for m in _ID_VAL.finditer(str(t)):
            out.update(re.findall(r"\d{4,}", m.group(1)))
    return frozenset(out)


def _ungroup(text: str, ids: frozenset[str]) -> str:
    if not ids:
        return text

    def one(m: re.Match[str]) -> str:
        digits = re.sub(r"[.,]", "", m.group(0))
        return digits if digits in ids else m.group(0)

    return _GROUPED.sub(one, text)


def _sub(m: re.Match[str]) -> str:
    comma, gap, lead, trail, after = m.groups()
    before = m.string[m.start() - 1] if m.start() else ""
    if comma:
        sep = ", "
    elif _SUBJECT.fullmatch(before):
        sep = ": "  # "M đạt 136/180" -> "M: 136/180"
    else:
        sep = gap  # "(đạt 5/10)", "- đạt 5/10", a line or a table cell that starts with it
    if "\n" in after:
        sep = sep.rstrip(" \t") + after  # the count goes on on the next line
    if lead and trail == lead:
        return sep  # "**đạt** 161/180": the bold was the verb's only
    if trail and not lead and after:
        return trail + sep  # "**M đạt** 5/10" -> "**M**: 5/10": the bold closes on the verb
    return sep + lead + trail  # "khay **đạt 161/180" -> "khay: **161/180", "đạt**5/10" -> "**5/10"


def fix(text: str, ids: frozenset[str] = frozenset()) -> str:
    """A whole answer with each count written as a count, and each id of ``ids`` ungrouped."""
    return _ungroup(_FIX.sub(_sub, text), ids)


# the heading of a next-step line ("**Việc nên làm:**", "Next step:"), after a bullet or bold mark
NEXT_HEADS = ("việc nên làm", "việc cần làm", "bước tiếp theo", "hướng tiếp theo",
              "next steps", "next step", "what to do next")
_LEAD = re.compile(r"^[ \t]*(?:#{1,6}[ \t]+)?(?:[-*•][ \t]+)?[*_]*[ \t]*")
_HEAD_END = re.compile(r"^[ \t]*[*_]*[ \t]*:")
_BULLET = re.compile(r"^[ \t]*(?:[-*•]|\d+[.)])[ \t]+\S")


def _head_state(line: str) -> str:
    """"yes" for a next-step heading line, "no" for any other, "wait" while the start is unclear."""
    if re.fullmatch(r"[ \t#*_•-]*", line):
        return "wait"  # only lead marks so far ("#", "- ", "**")
    body = _LEAD.sub("", line, count=1).lower()
    if not body:
        return "wait"
    for h in NEXT_HEADS:
        if body.startswith(h):
            rest = body[len(h) :]
            if _HEAD_END.match(rest):
                return "yes"
            if re.fullmatch(r"[ \t]*[*_]*[ \t]*", rest):
                return "wait"  # the colon may still come
        elif h.startswith(body):
            return "wait"
    return "no"


class NextStepDrop:
    """Drops next-step heading lines, and the bullets right under them, from a token stream."""

    def __init__(self) -> None:
        self.line = ""  # the start of the current line, held while it may be a heading
        self.mode = "start"  # start: line start undecided; pass: line sent; drop: line dropped
        self.under = False  # the lines after a dropped heading: its bullets go too

    def _decide(self, line: str, done: bool) -> str:
        """"yes" to drop the line, "no" to send it, "wait" for more of it."""
        if self.under:
            stripped = line.strip()
            if _BULLET.match(line):
                return "yes"  # a bullet under the dropped heading
            if not done and (not stripped or re.fullmatch(r"[-*•]|\d+[.)]?", stripped)):
                return "wait"  # it may still be a bullet
            self.under = False  # a blank line or any other line ends the list
        st = _head_state(line)
        if st == "wait" and done:
            # a heading alone on its line ("**Hướng tiếp theo**"), its bullets below
            alone = _LEAD.sub("", line, count=1).lower().rstrip(" \t*_:")
            st = "yes" if alone in NEXT_HEADS else "no"
        if st == "yes":
            self.under = True
        return st

    def feed(self, text: str) -> str:
        out: list[str] = []
        for part in re.split(r"(\n)", text):
            if part == "\n":
                if self.mode == "start":
                    self.mode = "drop" if self._decide(self.line, True) == "yes" else "pass"
                    if self.mode == "pass":
                        out.append(self.line)
                if self.mode == "pass":
                    out.append("\n")
                self.line, self.mode = "", "start"
                continue
            if self.mode == "pass":
                out.append(part)
            elif self.mode == "start":
                self.line += part
                st = self._decide(self.line, False)
                if st == "no":
                    out.append(self.line)
                    self.mode = "pass"
                elif st == "yes":
                    self.mode = "drop"
        return "".join(out)

    def flush(self) -> str:
        if self.mode == "start" and self.line and self._decide(self.line, True) != "yes":
            out = self.line
        else:
            out = ""
        self.line, self.mode = "", "start"
        return out


def drop_next_steps(text: str) -> str:
    """A whole answer without its next-step heading lines (see ``NextStepDrop``)."""
    d = NextStepDrop()
    return (d.feed(text) + d.flush()).rstrip() if text else text


class Stream:
    """The same rewrite on a token stream: ``feed`` returns the text that is safe to send.
    With ``drop_next``, a next-step heading line and its bullets are left out too."""

    def __init__(self, ids: frozenset[str] = frozenset(), drop_next: bool = False) -> None:
        self.held = ""
        self.ctx = ""
        self.ids = ids
        self.drop = NextStepDrop() if drop_next else None

    def _fix(self, text: str) -> str:
        # a match starts after the context: the context never ends in a space or a comma
        fixed = fix(self.ctx + text, self.ids)
        return fixed[len(self.ctx) :] if fixed.startswith(self.ctx) else fix(text, self.ids)

    def feed(self, token: str) -> str:
        text = self._fix(self.held + token)
        m = _TAIL.search(text)
        cut = m.start() if m else len(text)
        self.held = text[cut:]
        self.ctx = (self.ctx + text[:cut])[-_CTX:]
        return self.drop.feed(text[:cut]) if self.drop else text[:cut]

    def flush(self) -> str:
        text, self.held = self._fix(self.held), ""
        self.ctx = (self.ctx + text)[-_CTX:]
        return self.drop.feed(text) + self.drop.flush() if self.drop else text
