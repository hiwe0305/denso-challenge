"""Tool calls a model writes as text in DeepSeek's DSML markup (seen 30/11/2026 with
``deepseek-v4.1-flash`` behind the OpenAI-compatible gateway): some turns return the calls as
plain content instead of ``tool_calls``, and the console showed the markup as the answer::

    <｜DSML｜ calls>
    <｜DSML｜ invoke name="rollouts">
    <｜DSML｜ parameter name="run" string="true">M</｜DSML｜ parameter>
    </｜DSML｜ invoke>
    </｜DSML｜ calls>

``Filter`` holds the streamed text back from the first ``<｜DSML｜`` (or a prefix of it at the end
of a chunk), so nothing of the markup reaches the user; ``split`` turns the markup into ordinary
calls (``{"name", "arguments"}``, as parsed ``tool_calls``). ``string="true"`` gives the value as
a string, any other value is read as JSON, falling back to the string. The ASCII ``|``, missing
spaces and any wrapper name (``calls``, ``function_calls``) are read too. Markup that cannot be
read gives no call at all, and is never shown.
"""

from __future__ import annotations

import json
import re
from typing import Any

_BAR = r"[｜|]"
# the start of a DSML tag, opening or closing
START = re.compile(rf"<\s*/?\s*{_BAR}\s*DSML\s*{_BAR}", re.I)
# a prefix of START at the end of a chunk ("<", "<｜DS", "</ ｜DSML")
_PARTIAL = re.compile(rf"<\s*/?\s*(?:{_BAR}\s*(?:D(?:S(?:M(?:L\s*)?)?)?)?)?$", re.I)
_TAG = re.compile(
    rf"<\s*(/?)\s*{_BAR}\s*DSML\s*{_BAR}\s*([A-Za-z_][\w-]*)"  # "</", the bars, the tag's name
    r"((?:\s+[\w-]+\s*=\s*\"[^\"]*\")*)\s*/?\s*>",  # its attributes
    re.I,
)
_ATTR = re.compile(r"([\w-]+)\s*=\s*\"([^\"]*)\"")


class Filter:
    """The text of a token stream that is safe to send: everything before the first DSML tag."""

    def __init__(self) -> None:
        self.buf = ""  # a tail that may be the start of a tag
        self.on = False  # a DSML tag was seen: the rest of the stream is held

    def feed(self, token: str) -> str:
        if self.on:
            return ""
        text = self.buf + token
        if m := START.search(text):
            self.on, self.buf = True, ""
            return text[: m.start()]
        p = _PARTIAL.search(text[-16:])
        cut = len(text) - (len(p.group(0)) if p else 0)
        self.buf = text[cut:]
        return text[:cut]

    def flush(self) -> str:
        """The held tail when no tag came after all ("a < b" at the end of an answer)."""
        out, self.buf = ("" if self.on else self.buf), ""
        return out


def _value(raw: str, attrs: dict[str, str]) -> Any:
    text = raw.strip()
    if attrs.get("string", "").lower() == "true":
        return text
    try:
        return json.loads(text)
    except ValueError:
        return text


def split(content: str) -> tuple[str, list[dict[str, Any]], str, bool]:
    """``content`` as (text before the markup, the calls, text after it, read). With ``read``
    False the markup could not be read: no call, and the text after it is dropped too."""
    first = START.search(content)
    if not first:
        return content, [], "", True
    pre, rest = content[: first.start()], content[first.start() :]
    calls: list[dict[str, Any]] = []
    after: list[str] = []
    stack: list[str] = []
    call: dict[str, Any] | None = None
    param: tuple[str, dict[str, str], int] | None = None  # name, attributes, where the value starts
    at = 0
    tags = list(_TAG.finditer(rest))
    if len(tags) != len(START.findall(rest)):
        return pre, [], "", False  # a "<｜DSML｜" that is not a whole tag
    for m in tags:
        between = rest[at : m.start()]
        if param is None and between.strip():
            if stack:
                return pre, [], "", False  # text inside an invoke or a wrapper
            after.append(between)  # text between two blocks
        at = m.end()
        closing, name = bool(m.group(1)), m.group(2).lower()
        attrs = {k.lower(): v for k, v in _ATTR.findall(m.group(3) or "")}
        if param is not None and not (closing and name == "parameter"):
            return pre, [], "", False  # a tag inside a value
        if closing:
            if not stack or stack[-1] != name:
                return pre, [], "", False
            stack.pop()
            if name == "parameter" and call is not None and param is not None:
                pname, pattrs, start = param
                call["arguments"][pname] = _value(rest[start : m.start()], pattrs)
                param = None
            elif name == "invoke" and call is not None:
                calls.append(call)
                call = None
            continue
        if name == "invoke":
            if call is not None or not attrs.get("name"):
                return pre, [], "", False
            call = {"name": attrs["name"], "arguments": {}}
        elif name == "parameter":
            if call is None or not attrs.get("name"):
                return pre, [], "", False
            param = (attrs["name"], attrs, m.end())
        elif call is not None:
            return pre, [], "", False  # a wrapper inside an invoke
        stack.append(name)
    if stack or not calls:
        return pre, [], "", False  # an unclosed tag, or markup with no call in it
    after.append(rest[at:])
    return pre, calls, "".join(after).strip(), True
