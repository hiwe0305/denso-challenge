"""Method notes (``seed/methods.yaml``): short facts about how the work is done, each with a
verbatim quote from a doc in the repo. The chat's ``method_notes`` tool reads ``methods.json``.

``build`` checks every note before it writes one: each quote must occur in its source (whitespace
normalised), every number of a line must be in its quotes, the source must be a doc the console
image ships (``docs/`` or ``CLAUDE.md``), and no note may name a hidden run (``withhold_runs``,
``index/hidden.py``) or a run whose test result is held (``withhold_eval``). A bad note fails the
build with this file and the entry id; nothing unchecked is written.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from flywheel.console.index import hidden, tasks, timeline
from flywheel.console.paths import ConsolePaths

FILE = "methods.yaml"
OUT = "methods.json"
SOURCES = ("docs/", "CLAUDE.md")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# names no presented text carries, whatever the seed says (story DA-53; suite RUN_N_RX)
_EXCLUDED = re.compile(r"(?i:DA-50|da50|jig-n(?![\w])|s1yaw)|\b[Rr]un N\b")
# "đạt" before a count reads as a verdict (W1): a note gives the count, not the verdict
_DAT = re.compile(r"\bđạt\s+(?:mốc\s+)?\d", re.I)


class MethodsError(ValueError):
    """A method note breaks a rule; the message names the file, the entry and the rule."""


@dataclass(frozen=True)
class Line:
    text: str
    source: str
    quotes: tuple[str, ...]
    scope: tuple[str, ...] = ()


@dataclass(frozen=True)
class Note:
    id: str
    title: dict[str, str]
    keywords: dict[str, tuple[str, ...]]
    lines: tuple[Line, ...]
    needs_po_review: bool = False
    sources: tuple[str, ...] = field(default=())


def _norm(s: str) -> str:
    return " ".join(s.split())


def _strs(v: Any) -> tuple[str, ...]:
    if isinstance(v, str):
        return (v,)
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        return tuple(v)
    raise TypeError("expected a string or a list of strings")


def load(paths: ConsolePaths) -> list[Note]:
    """The notes of the seed, shape-checked; raises ``MethodsError`` naming the entry."""
    f = paths.seed / FILE
    data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    out: list[Note] = []
    seen: set[str] = set()
    for i, e in enumerate(data.get("methods") or []):
        nid = str((e or {}).get("id") or f"#{i}")
        where = f"seed/{FILE}: {nid}"
        try:
            if not _ID.match(nid):
                raise ValueError("id must be lower-case letters, digits and dashes")
            if nid in seen:
                raise ValueError("duplicate id")
            seen.add(nid)
            title = {k: str(e["title"][k]) for k in ("vi", "en")}
            kw = {k: tuple(s.lower() for s in _strs(e["keywords"][k])) for k in ("vi", "en")}
            lines = tuple(
                Line(
                    str(ln["text"]), str(ln["source"]), _strs(ln["quote"]),
                    _strs(ln.get("scope", [])),
                )
                for ln in e["lines"]
            )
            if not lines:
                raise ValueError("a note needs at least one line")
        except (KeyError, TypeError, ValueError) as err:
            raise MethodsError(f"{where}: {err}") from None
        srcs = tuple(dict.fromkeys(ln.source for ln in lines))
        out.append(Note(nid, title, kw, lines, bool(e.get("needs_po_review")), srcs))
    return out


def _excluded(paths: ConsolePaths) -> tuple[hidden.Hidden, re.Pattern[str] | None]:
    """The hidden runs and a pattern of the held runs' ids, both from the seed manifest."""
    m = tasks.load(paths)
    held = sorted({r for rnd in m.rounds for r in rnd.withhold_eval})
    alts = [re.escape(v) for n in held for v in dict.fromkeys((n, n.replace("_", "")))]
    rx = re.compile(rf"(?<![\w])(?:{'|'.join(alts)})(?![\w])", re.I) if alts else None
    return hidden.from_manifest(m), rx


def check(paths: ConsolePaths, notes: list[Note]) -> list[str]:
    """Every rule a note breaks, as ``seed/methods.yaml: <id>: <problem>``; empty when clean."""
    hid, held = _excluded(paths)
    texts: dict[str, str | None] = {}
    bad: list[str] = []
    for n in notes:
        where = f"seed/{FILE}: {n.id}"
        words = [n.title["vi"], n.title["en"], *n.keywords["vi"], *n.keywords["en"]]
        for k, ln in enumerate(n.lines, 1):
            words += [ln.text, *ln.quotes]
            if not (ln.source.startswith(SOURCES[0]) or ln.source == SOURCES[1]):
                bad.append(f"{where}: line {k}: source {ln.source} is not under docs/ or CLAUDE.md")
                continue
            if ln.source not in texts:
                f = paths.repo / ln.source
                texts[ln.source] = _norm(f.read_text(encoding="utf-8")) if f.is_file() else None
            doc = texts[ln.source]
            if doc is None:
                bad.append(f"{where}: line {k}: source {ln.source} not found")
                continue
            for q in ln.quotes:
                if not _norm(q) or _norm(q) not in doc:
                    bad.append(f"{where}: line {k}: quote not in {ln.source}: {q[:80]!r}")
            extra = timeline.numbers(ln.text) - timeline.numbers(" ".join(ln.quotes))
            if extra:
                bad.append(f"{where}: line {k}: number not in its quotes: {sorted(extra)}")
            if _DAT.search(ln.text):
                bad.append(f"{where}: line {k}: 'đạt' before a count")
        for w in words:
            if _EXCLUDED.search(w) or hid.mentions(w) or hid.story(w.strip()):
                bad.append(f"{where}: names a hidden run or story: {w[:80]!r}")
            elif held is not None and held.search(w):
                bad.append(f"{where}: names a run whose test result is held: {w[:80]!r}")
    return bad


def verify(paths: ConsolePaths) -> list[str]:
    """The problems of the seed (shape errors included); empty when every note is clean."""
    try:
        return check(paths, load(paths))
    except MethodsError as err:
        return [str(err)]


def _row(n: Note) -> dict[str, Any]:
    return {
        "id": n.id,
        "title": n.title,
        "keywords": {k: list(v) for k, v in n.keywords.items()},
        "needs_po_review": n.needs_po_review,
        "lines": [
            {
                "text": ln.text, "source": ln.source,
                **({"scope": list(ln.scope)} if ln.scope else {}),
            }
            for ln in n.lines
        ],
        "sources": list(n.sources),
    }


def build(paths: ConsolePaths, out_dir: Path) -> dict[str, int]:
    """Check the notes and write ``methods.json``; raise ``MethodsError`` on any bad note.

    A repo without ``docs/`` (a bare test tree) cannot prove any quote: the file is written with
    no notes and ``skipped`` set, so nothing unchecked reaches the chat.
    """
    notes = load(paths)
    doc: dict[str, Any] = {"version": 1, "source": f"seed/{FILE}"}
    if not (paths.repo / "docs").is_dir():
        doc.update(notes=[], skipped="no docs/ in the repo; quotes cannot be checked")
        (out_dir / OUT).write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        return {"notes": 0, "lines": 0}
    bad = check(paths, notes)
    if bad:
        raise MethodsError(
            "; ".join(bad[:5]) + (f" (+{len(bad) - 5} more)" if len(bad) > 5 else "")
        )
    doc["notes"] = [_row(n) for n in notes]
    (out_dir / OUT).write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"notes": len(notes), "lines": sum(len(n.lines) for n in notes)}
