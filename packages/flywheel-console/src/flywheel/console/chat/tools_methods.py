# ruff: noqa: E501  (one row per line)
"""``method_notes``: how the work is done (methods, definitions, procedures, recipes), from the
checked notes of ``seed/methods.yaml`` that ``fw console index`` writes to ``methods.json``.

Each fact carries the doc it was checked against; the index refused any note whose quote is not
in its doc or that names a hidden or held run (``index/methods.py``). The tool picks the 1 to 3
notes whose keywords best match the topic or the question, or lists the topics when none does.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from flywheel.console.index import hidden
from flywheel.console.paths import active

from .common import Result, cols, fail, jload, result, table
from .tools_project import _sources, row
from .tools_round import Say, _round_by_id, _scene_of, round_named

MAX_NOTES = 3
FILE = "methods.json"
_SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
NOTE = (
    "Các dòng FACT là ghi chú đã kiểm với tài liệu, viết bằng tiếng Việt; trả lời bằng ngôn ngữ "
    "của người hỏi, giữ nguyên số, chỉ dùng các dòng này.",
    "The FACT rows are notes checked against the docs, written in Vietnamese; answer in the "
    "user's language, keep every number as written, and use only these rows.",
)
NO_MATCH = (
    "Không ghi chú cách làm nào khớp câu hỏi; đây là các chủ đề có ghi chú. Nếu các dòng khác "
    "trả lời được câu hỏi thì dùng chúng; nếu không, nói rằng dữ liệu không có câu trả lời và gợi "
    "ý một chủ đề gần nhất nếu có.",
    "No method note matches the question; these are the topics with notes. If other rows answer "
    "the question, use them; otherwise say that the data does not answer it and suggest the "
    "nearest topic if one fits.",
)


def fold(text: Any) -> str:
    """Lower case, no accents (đ → d), subscript digits as digits, words split by one space,
    with a space at both ends so a phrase matches only whole words."""
    s = unicodedata.normalize("NFD", str(text or "").lower().translate(_SUB))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d")
    return " " + " ".join(re.findall(r"[\w/.]+", s.replace("_", " "))) + " "


def _phrases(note: dict[str, Any]) -> list[str]:
    kw = note.get("keywords") or {}
    out = [note.get("id", "").replace("-", " ")]
    for lang in ("vi", "en"):
        out += [str(k) for k in kw.get(lang) or []]
    return [p for p in dict.fromkeys(fold(x) for x in out) if p.strip()]


def score(note: dict[str, Any], text: str) -> int:
    """Sum of the matched keyword phrases, each weighted by its word count (longer is surer)."""
    q = fold(text)
    return sum(len(p.split()) for p in _phrases(note) if p in q)


def match(notes: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """The notes that match ``text``, best first: at most 3, each scoring at least half the best."""
    scored = sorted(((score(n, text), i) for i, n in enumerate(notes)), key=lambda x: (-x[0], x[1]))
    if not scored or scored[0][0] <= 0:
        return []
    top = scored[0][0]
    return [notes[i] for s, i in scored[:MAX_NOTES] if s > 0 and 2 * s >= top]


def _notes() -> list[dict[str, Any]]:
    """The index's notes, without any that names a hidden run (a stale index after a seed change)."""
    doc = jload(active().index / FILE, {}) or {}
    h = hidden.load(active())
    out = []
    for n in doc.get("notes") or []:
        if not isinstance(n, dict) or not n.get("id"):
            continue
        texts = [str(ln.get("text") or "") for ln in n.get("lines") or [] if isinstance(ln, dict)]
        if h and any(h.mentions(t) for t in texts):
            continue
        out.append(n)
    return out


def has_note(question: Any) -> bool:
    """Some note of the index matches the question (routing: a definition asked about a topic)."""
    return bool(match(_notes(), str(question or "")))


def method_notes(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """Facts about a method, a definition or a procedure, with the doc of each fact."""
    say = Say(ctx.get("lang"))
    notes = _notes()
    if not notes:
        return fail("The index has no method notes (run: fw console index).")
    lang = "vi" if say.vi else "en"
    topic = str(args.get("topic") or "").strip()
    by_id = {str(n["id"]): n for n in notes}
    hits = [by_id[topic]] if topic in by_id else match(notes, topic) if topic else []
    if not hits:
        hits = match(notes, str(ctx.get("question") or ""))
    if not hits:
        lines = [row("METHOD_NOTES", [("matched", "none"), ("note", say(*NO_MATCH))])]
        lines += [
            row("TOPIC", [("id", n["id"]), ("title", (n.get("title") or {}).get(lang))])
            for n in notes
        ]
        topic_rows = [{"topic": (n.get("title") or {}).get(lang), "id": n["id"]} for n in notes]
        return result(
            table(say("Chủ đề có ghi chú", "Topics with notes"), cols("topic", "id"), topic_rows),
            "\n".join(lines),
        )
    lines = [
        row("METHOD_NOTES", [("matched", ",".join(n["id"] for n in hits)), ("note", say(*NOTE))])
    ]
    question = str(ctx.get("question") or "")
    rnd = _round_by_id(round_named(question, ctx.get("round"))) or {}
    scope = _scene_of(rnd) or rnd.get("task") or ctx.get("task")
    if re.search(r"\b(task hai bàn|two[- ]table)\b", question, re.I):
        scope = "two_table"
    ui_rows: list[dict[str, Any]] = []
    for n in hits:
        title = (n.get("title") or {}).get(lang) or n["id"]
        lines.append(
            row(
                "METHOD",
                [
                    ("id", n["id"]),
                    ("title", title),
                    ("po_review", "pending" if n.get("needs_po_review") else None),
                ],
            )
        )
        for ln in n.get("lines") or []:
            applies = ln.get("scope") or []
            if scope and applies and scope not in applies:
                continue
            lines.append(
                row(
                    "FACT",
                    [("id", n["id"]), ("scope", ", ".join(applies) or None), ("text", ln.get("text")), ("source", ln.get("source"))],
                )
            )
            ui_rows.append({"topic": title, "fact": ln.get("text"), "source": ln.get("source")})
    ui = table(say("Cách làm", "Method notes"), cols("topic", "fact", "source"), ui_rows)
    out = result(ui, "\n".join(lines))
    out["sources"] = _sources([r["source"] for r in ui_rows])
    return out
