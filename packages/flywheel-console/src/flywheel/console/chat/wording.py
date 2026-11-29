"""W1 wording in chat answers (docs/he/tray-jig.md §2): "đạt" / "met" is the verdict of a CI
lower bound reaching a mark, never a count.

The prompt says so, yet a live replay on 28/11/2026 still wrote "M đạt 136/180 lượt thành
công" in two answers of three, so the stream rewrites "<x> đạt <k>/<n>" to "<x>: <k>/<n>"
(", <k>/<n>" after a comma). "đạt mốc 80 %" is left as it is, and so are "chưa đạt <k>/<n>"
and a table cell that starts with "đạt", which a rewrite would only make harder to read.

Ids are written as the rows give them, digits only (Website, 29/11/2026): a model that writes
"seed 1.000.103" has it sent as "seed 1000103", but only when 1000103 is an id (seed, episode
index i, step id) in the turn's tool rows; a count such as "1.037 episode" stays as written.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

# " đạt 136/180", ", đạt được 47/60", " met **10/60": the word and its spaces, before a count
_FIX = re.compile(
    r"(?<!chưa)(?<!not)(?<!\|)(,?)[ \t]+(?:đạt(?:[ \t]+được)?|met)[ \t]+"
    r"(?=\**[ \t]*\d+[ \t]*/[ \t]*\d)",
    re.I,
)
# what the stream keeps back: trailing spaces (a "đạt" may follow), the last, unfinished word,
# and a "đạt" still waiting for its count
_TAIL = re.compile(
    r",?[ \t]*(?:(?:đạt(?:[ \t]+được)?|met)\b[ \t]*\**[ \t]*(?:\d+[ \t]*/?[ \t]*)?)?[^\s]*$", re.I
)
_CTX = 4  # released characters kept for the look-behinds ("chưa", "not", "|")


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
    return ", " if m.group(1) else ": "


def fix(text: str, ids: frozenset[str] = frozenset()) -> str:
    """A whole answer with each count written as a count, and each id of ``ids`` ungrouped."""
    return _ungroup(_FIX.sub(_sub, text), ids)


class Stream:
    """The same rewrite on a token stream: ``feed`` returns the text that is safe to send."""

    def __init__(self, ids: frozenset[str] = frozenset()) -> None:
        self.held = ""
        self.ctx = ""
        self.ids = ids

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
        return text[:cut]

    def flush(self) -> str:
        text, self.held = self._fix(self.held), ""
        self.ctx = (self.ctx + text)[-_CTX:]
        return text
