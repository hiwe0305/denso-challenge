"""Number grounding for chat answers: which numerals of an answer appear in the turn's evidence.

Same rules as the Agent QA number check (identifiers are not numbers; ``12k`` is twelve
thousand; a percentage may match a fraction), kept here because the console imports no lane.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

_UNITS = "ms|s|sec|min|h|hz|khz|kb|mb|gb|px|cm|mm|m|x|k|fps"
_NUMBER = re.compile(
    r"(?<![\w.\-/])[-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:e[-+]?\d+)?"
    rf"(?:%|(?:{_UNITS})\b)?(?![\w\-/])",
    re.IGNORECASE,
)
_FRACTION = re.compile(r"(?<![\w.\-/])(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)(?![\w\-/])")
_TOKEN = re.compile(r"([-+]?[\d.,]+(?:e[-+]?\d+)?)(%|[a-z]+)?", re.IGNORECASE)


def numbers_in(text: str) -> list[str]:
    """The bare numbers of ``text`` in the order they appear."""
    stripped = _FRACTION.sub(lambda m: f" {m.group(1)} {m.group(2)} ", text)
    return [m.group(0) for m in _NUMBER.finditer(stripped)]


def _parse(token: str) -> tuple[float, bool, int] | None:
    """(value, is_percent, decimals written); a unit is dropped, ``k`` multiplies by 1000."""
    match = _TOKEN.fullmatch(token)
    if match is None:
        return None
    body, suffix = match.group(1).replace(",", ""), (match.group(2) or "").lower()
    try:
        value = float(body)
    except ValueError:
        return None
    mantissa = body.lower().split("e")[0]
    decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
    if suffix == "k":
        value, decimals = value * 1000.0, decimals - 3
    return value, suffix == "%", decimals


def _matches(written: float, decimals: int, fact: float) -> bool:
    if not math.isfinite(fact):
        return False
    if math.isclose(written, fact, rel_tol=1e-9, abs_tol=1e-12):
        return True
    if round(fact, decimals) == round(written, decimals):
        return True
    if fact != 0 and written != 0:
        digits = max(1, len(re.sub(r"[^0-9]", "", f"{written:g}").lstrip("0")))
        return f"{fact:.{digits}g}" == f"{written:.{digits}g}"
    return False


def unsupported_numbers(text: str, evidence: Iterable[str]) -> list[str]:
    """Numbers in ``text`` that no evidence text backs; empty when the text is clean."""
    values: list[float] = []
    for ev in evidence:
        values += [p[0] for t in numbers_in(ev) if (p := _parse(t)) is not None]
    bad: list[str] = []
    for token in numbers_in(text):
        parsed = _parse(token)
        if parsed is None:
            bad.append(token)
            continue
        written, percent, decimals = parsed
        cands = [written / 100.0, written] if percent else [written]
        prec = [decimals + 2, decimals] if percent else [decimals]
        if not any(_matches(w, d, v) for v in values for w, d in zip(cands, prec)):
            bad.append(token)
    return bad


# ------------------------------------------------------------------ Vietnamese and English forms
# The chat answers in Vietnamese as often as in English, and its tool rows write numbers the
# Vietnamese way ("75,6 %", "100 000", "1 037"). Grounding reads both forms, one token per
# number: "60.000" = 60000, "49,23" = 49.23, "0,842" = 0.842, "100 000" = 100000. A token with
# one separator followed by three digits ("90.906", "1,037") is ambiguous and matches either
# reading. ``numbers_in`` above keeps the Agent QA rules unchanged (English only).
_NUMBER_ANY = re.compile(
    r"(?<![\w.,\-/])[-+]?"
    r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*|[.,]\d+)(?:e[-+]?\d+)?"
    rf"(?:\s?%|(?:{_UNITS})\b)?(?![\w\-/])",
    re.IGNORECASE,
)
# a side of a fraction: "100 000" (thousands grouped by a space) or "136", "1,5"
_FRACTION_SIDE = r"(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+(?:[.,]\d+)*)"
_FRACTION_ANY = re.compile(rf"(?<![\w.,\-/]){_FRACTION_SIDE}/{_FRACTION_SIDE}(?![\w\-/])")
_TOKEN_ANY = re.compile(r"([-+]?)([\d.,]+)(?:e([-+]?\d+))?\s?(%|[a-z]+)?", re.IGNORECASE)


def numbers_any(text: str) -> list[str]:
    """The numbers of ``text`` in Vietnamese or English form, one token per number."""
    stripped = _FRACTION_ANY.sub(r" \1 | \2 ", text)  # never read "136/180" as "136 180"
    return [m.group(0) for m in _NUMBER_ANY.finditer(stripped)]


def readings(token: str) -> list[tuple[float, bool, int]]:
    """Every (value, is_percent, decimals written) a token can mean; empty when it is no number."""
    m = _TOKEN_ANY.fullmatch(re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d)", "", token.strip()))
    if m is None:
        return []
    sign, body, exp, suffix = m.group(1), m.group(2), m.group(3), (m.group(4) or "").lower()
    seps = [c for c in body if c in ".,"]
    bodies: list[tuple[str, int]] = []
    if not seps:
        bodies = [(body, 0)]
    elif "." in body and "," in body:  # the last separator is the decimal mark
        dec = body[max(body.rfind("."), body.rfind(","))]
        whole, frac = body.rsplit(dec, 1)
        bodies = [(whole.replace("," if dec == "." else ".", "") + "." + frac, len(frac))]
    else:
        groups = body.split(seps[0])
        head = groups[0]
        grouped = head not in ("", "0") and len(head) <= 3 and all(len(g) == 3 for g in groups[1:])
        if len(groups) > 2:
            bodies = [("".join(groups), 0)] if grouped else []
        else:
            bodies = [((groups[0] or "0") + "." + groups[1], len(groups[1]))]
            if grouped:
                bodies.append(("".join(groups), 0))
    out: list[tuple[float, bool, int]] = []
    for b, decimals in bodies:
        try:
            value = float(sign + b) * (10.0 ** int(exp) if exp else 1.0)
        except ValueError:
            continue
        if suffix == "k":
            value, decimals = value * 1000.0, decimals - 3
        out.append((value, suffix == "%", decimals))
    return out


def unsupported_any(text: str, evidence: Iterable[str]) -> list[str]:
    """Like ``unsupported_numbers``, for numbers in Vietnamese or English form."""
    values = [r[0] for ev in evidence for t in numbers_any(ev) for r in readings(t)]

    def backed(token: str) -> bool:
        for written, percent, decimals in readings(token):
            cands = [(written, decimals)]
            if percent:
                cands.insert(0, (written / 100.0, decimals + 2))
            if any(_matches(w, d, v) for v in values for w, d in cands):
                return True
        return False

    bad: list[str] = []
    for token in numbers_any(text):
        parts = re.split(r"[ \u00a0\u202f]+", token.strip())
        # "100 000" is one number; "mức 2 165 episode" is two, each backed on its own
        split_ok = len(parts) > 1 and all(p.isdigit() and backed(p) for p in parts)
        if not backed(token) and not split_ok:
            bad.append(token)
    return bad


# ------------------------------------------------------------------ label numbers
# A number that names a thing instead of measuring it is no unverified number when the rows do
# not write it as a value (chat logs 20/11-1/12/2026): the level of a confidence interval ("CI
# 95 %", "khoảng tin cậy 95 %"), the number of a level, step, round or repeat ("mức 2", "bước
# 4"), or a number of the user's question. Counts and percents of results are never labels.
_CI_WORDS = r"(?:CI|Wilson|khoảng\s+tin\s+cậy|độ\s+tin\s+cậy|confidence(?:\s+(?:interval|level))?)"
_CI_LEVEL = r"((?:80|90|95|99)(?:[.,]0)?\s?%)"
_CI_RX = re.compile(
    rf"(?<!\w){_CI_WORDS}\s*\(?\s*(?:[:=]\s*)?{_CI_LEVEL}"
    rf"|(?<![\w.,]){_CI_LEVEL}\s*\)?\s*{_CI_WORDS}(?!\w)",
    re.I,
)
_LABEL_WORD = r"(?:mức|levels?|bước|steps?|vòng|rounds?|lượt\s+lặp|repeats?)"
_LABEL_NO = r"(\d{1,3})(?![.,]?\d|\s?[%/])"
# "mức 2", "levels 1 and 2", "bước 3–4"; a comma ends the list ("mức 1, 3 lượt" counts 3 rollouts)
_LABEL_RX = re.compile(
    rf"(?<!\w){_LABEL_WORD}\s+{_LABEL_NO}"
    r"((?:\s*(?:và|and|or|hoặc|–|-|đến|to)\s*\d{1,3}(?![.,]?\d|\s?[%/]))*)",
    re.I,
)
_LABEL_MORE = re.compile(r"(\d{1,3})(?![.,]?\d|\s?[%/])")
# a level or step number up to this needs no row: the task's levels and steps are few
LABEL_MAX = 12
# the marker of a numbered list item at the start of a line: "6. **Bước …**", "1) …"
_ORDINAL_RX = re.compile(r"^[ \t]*(\d{1,3})[.)](?=[ \t])", re.M)


def _row_label(n: int, rows: list[str]) -> bool:
    """True when a row names level, step, round or repeat ``n`` ("level=2", "mức 2", "step 4")."""
    words = r"(?:level|mức|step|bước|round|vòng|repeat|lượt lặp)s?"
    rx = re.compile(rf"(?<!\w){words}[\s=_:]*0*{n}(?!\d)", re.I)
    return any(rx.search(r) for r in rows)


def label_numbers(text: str, question: str = "", rows: Iterable[str] = ()) -> list[str]:
    """The numbers of ``text`` that are labels, as ``numbers_any`` writes them, once per place:

    - a confidence level (80, 90, 95 or 99 %) next to CI, Wilson, khoảng / độ tin cậy or confidence;
    - a number right after mức, level, bước, step, vòng, round, lượt lặp or repeat (or a list of
      them joined by và / and / – / đến), when it is at most ``LABEL_MAX`` or a row names it so;
    - the marker of a numbered list item at the start of a line ("6. **Bước …**", "1) …");
    - a number whose value the question has.

    Narrow on purpose: a fraction, a percent or a number with a unit after a label word is never
    one."""
    rows = [str(r) for r in rows if r]
    out: list[str] = []
    for m in _CI_RX.finditer(text):
        out.append(m.group(1) or m.group(2))
    for m in _LABEL_RX.finditer(text):
        for tok in [m.group(1), *_LABEL_MORE.findall(m.group(2) or "")]:
            if int(tok) <= LABEL_MAX or _row_label(int(tok), rows):
                out.append(tok)
    out += _ORDINAL_RX.findall(text)
    asked = {(v, p) for t in numbers_any(question) for v, p, _ in readings(t)}
    if asked:
        out += [t for t in numbers_any(text) if any((v, p) in asked for v, p, _ in readings(t))]
    return out


# ------------------------------------------------------------------ derived numbers
# Two derivations only, never a free sum or difference (live 1/12/2026): the percent of a
# fraction written beside it, and the other part of a count the rows give with the same total.
_PIECE = re.compile(r"(?<=[.!?;])\s+|\n")


def _ints(token: str) -> set[float]:
    return {v for v, pct, dec in readings(token) if not pct and dec <= 0}


def _pair_in_rows(m: float, n: float, rows: list[str]) -> bool:
    """One line of the rows gives both ``m`` and ``n`` as whole numbers ("successes=10 | n=60",
    "10/60")."""
    for row in rows:
        for line in row.splitlines():
            vals = {v for t in numbers_any(line) for v in _ints(t)}
            if m in vals and n in vals:
                return True
    return False


def derived_numbers(text: str, rows: Iterable[str] = ()) -> list[str]:
    """The numbers of ``text`` that the rows give once derived, as ``numbers_any`` writes them,
    once per place:

    - k of a fraction k/n when n is in the rows and one row gives n - k with n ("hỏng 50/60"
      when a row says "successes=10 | n=60");
    - a percent in the same sentence (or table cell) as a fraction k/n whose parts are in the
      rows (or k is derived as above), equal to 100·k/n at the decimals written ("31/90 lượt
      hỏng (34,4 %)").

    Nothing else: a number obtained by any other sum or difference stays unverified."""
    rows = [str(r) for r in rows if r]
    out: list[str] = []
    for line in text.split("\n"):
        pieces = line.split("|") if line.lstrip().startswith("|") else _PIECE.split(line)
        for piece in pieces:
            fractions: list[tuple[float, float]] = []
            for m in _FRACTION_ANY.finditer(piece):
                k_tok, n_tok = m.group(1), m.group(2)
                ks, ns = _ints(k_tok), _ints(n_tok)
                if not ks or not ns or unsupported_any(n_tok, rows):
                    continue
                k, n = min(ks), min(ns)
                if unsupported_any(k_tok, rows):
                    if not (0 <= n - k and _pair_in_rows(n - k, n, rows)):
                        continue
                    out.append(k_tok)
                fractions.append((k, n))
            if not fractions:
                continue
            for tok in numbers_any(_FRACTION_ANY.sub(" ", piece)):
                if not unsupported_any(tok, rows):
                    continue
                for value, pct, dec in readings(tok):
                    half = 0.5 * 10.0 ** -max(dec, 0) + 1e-9  # "34,4 %" is 34,35 to 34,45
                    near = (n > 0 and abs(100.0 * k / n - value) <= half for k, n in fractions)
                    if pct and any(near):
                        out.append(tok)
                        break
    return out
