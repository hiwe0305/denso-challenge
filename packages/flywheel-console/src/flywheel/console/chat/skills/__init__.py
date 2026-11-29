"""Analysis skills of the console chat (design 29/11/2026 §5).

A skill is one file ``<id>.md`` in this package: YAML front matter between two ``---`` lines,
then a working script in English that goes into the prompt of a turn the skill is routed to.

    ---
    id: rollout_drilldown
    focus: [rollouts, rollout, condition]
    triggers: ["lượt (nào|tệ|xa|lâu)", "rollout"]
    tools_required: [rollouts]
    tools_optional: [rollout_get, conditions]
    checks: [band_sums, entity_bound_numbers, no_video_claim]
    shape: deep            # deep | quick
    ---
    <body>

- ``load_all``: every skill of a directory (this package by default, cached), validated; raises
  ``SkillError`` naming each bad file.
- ``validate``: the problems of one skill (empty when it is valid).
- ``route``: at most ``MAX_SKILLS`` skills for a question, ranked by trigger hits.
- ``prompt_block``: the text a turn's prompt gets for the routed skills.

The turn (``llm.py``) routes a question that has a focus, loads the routed skills' required tools
that the turn offers after the forced and focus lookups, puts ``prompt_block`` into that turn's
prompt and records the skills and their checks; a question no skill matches runs as before.
Adding a skill needs one file and a routing test, no code.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .. import registry

DIR = Path(__file__).parent
MAX_SKILLS = 2
SHAPES = ("deep", "quick")
# the object kinds of the focus resolver (design §4, ``chat/focus.py``)
FOCUS_KINDS = frozenset({"run", "round", "rollouts", "rollout", "condition", "dataset", "train_log",
                         "benchmark", "cost", "project"})  # fmt: skip
# the checks a skill may hand to the critique step: name -> (function of ``critique.py``, the
# ``kind`` of its issues when the function reports several kinds). ``test_skills`` checks that
# each function and kind still exists there.
KNOWN_CHECKS: dict[str, tuple[str, str | None]] = {
    "entity_bound_numbers": ("check_numbers", None),  # a number put on the wrong run, level or seed
    "band_sums": ("band_sums", None),  # band parts add up; no "all N over X cm" against the bands
    "no_count_verb": ("banned", "count_verb"),  # "đạt 47/60"
    "no_video_claim": ("banned", "video"),  # "video cho thấy"
    "no_ranking_across_rounds": ("banned", "ranking"),  # "đứng đầu" in an answer naming two rounds
    "no_causation": ("banned", "causation"),  # a cause stated without a control run
    "no_internal_names": ("banned", "internal"),  # LOSS_SUMMARY, key=value, None
    "order_claims": ("order_claims", "order"),  # an order claim against the computed ORDER rows
}
# the chat's modes (``llm.answer``'s ``mode``) and the shape each prefers when two skills tie
MODE_SHAPE = {"investigate": "deep", "deep": "deep", "ask": "quick", "quick": "quick"}
KEYS = ("id", "focus", "triggers", "tools_required", "tools_optional", "checks", "shape")
_FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S)
# the design table's order: the last tie-break, so routing never depends on the file system
ORDER = ("run_deep_dive", "failure_analysis", "rollout_drilldown", "condition_seed", "training_log",
         "data_card", "data_to_result", "compare_side_by_side", "benchmark", "video_request",
         "cost", "project_next")  # fmt: skip


class SkillError(ValueError):
    """A skill file cannot be read or does not validate."""


@dataclass(frozen=True)
class Skill:
    id: str
    focus: tuple[str, ...]
    triggers: tuple[re.Pattern[str], ...]
    tools_required: tuple[str, ...]
    tools_optional: tuple[str, ...]
    checks: tuple[str, ...]
    shape: str
    body: str
    path: Path | None = None

    def hits(self, question: str) -> int:
        """How many of the skill's triggers the question matches (each trigger counts once)."""
        return sum(1 for rx in self.triggers if rx.search(question))


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _strs(meta: dict[str, Any], key: str, problems: list[str]) -> tuple[str, ...]:
    v = meta.get(key, [])
    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
        problems.append(f"{key}: must be a list of non-empty strings")
        return ()
    return tuple(_nfc(x.strip()) for x in v)


def parse(path: Path) -> tuple[Skill | None, list[str]]:
    """(the skill of ``path``, the problems met reading it). The skill is None when the file has
    no front matter, the front matter is not YAML, or a trigger does not compile."""
    try:
        text = _nfc(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        return None, [f"cannot read: {e}"]
    m = _FRONT.match(text)
    if not m:
        return None, ["no front matter between two '---' lines"]
    try:
        meta = yaml.safe_load(m.group(1))
    except yaml.YAMLError as e:
        return None, [f"front matter is not valid YAML: {e}"]
    if not isinstance(meta, dict):
        return None, ["front matter is not a mapping"]
    problems = [f"unknown key: {k}" for k in meta if k not in KEYS]
    triggers: list[re.Pattern[str]] = []
    for t in _strs(meta, "triggers", problems):
        try:
            triggers.append(re.compile(t, re.I))
        except re.error as e:
            problems.append(f"trigger {t!r} does not compile: {e}")
    if any(p.startswith("trigger ") for p in problems):
        return None, problems
    skill = Skill(
        id=str(meta.get("id") or ""),
        focus=_strs(meta, "focus", problems),
        triggers=tuple(triggers),
        tools_required=_strs(meta, "tools_required", problems),
        tools_optional=_strs(meta, "tools_optional", problems),
        checks=_strs(meta, "checks", problems),
        shape=str(meta.get("shape") or ""),
        body=m.group(2).strip(),
        path=path,
    )
    return skill, problems


def validate(skill: Skill) -> list[str]:
    """The problems of one skill; empty when it is valid: the id is the file name, every tool is
    one of ``registry.TOOLS``, every check is one of ``KNOWN_CHECKS``, every focus kind is one of
    ``FOCUS_KINDS``, the shape is deep or quick, and it has triggers, a required tool and a body."""
    out: list[str] = []
    if not re.fullmatch(r"[a-z][a-z0-9_]*", skill.id):
        out.append(f"id {skill.id!r} is not a lower-case identifier")
    if skill.path is not None and skill.path.stem != skill.id:
        out.append(f"id {skill.id!r} is not the file name {skill.path.name!r}")
    if not skill.triggers:
        out.append("no trigger")
    if not skill.tools_required:
        out.append("no required tool")
    for t in (*skill.tools_required, *skill.tools_optional):
        if t not in registry.TOOLS:
            out.append(f"unknown tool: {t}")
    if dup := set(skill.tools_required) & set(skill.tools_optional):
        out.append(f"tool both required and optional: {', '.join(sorted(dup))}")
    out += [f"unknown check: {c}" for c in skill.checks if c not in KNOWN_CHECKS]
    out += [f"unknown focus kind: {k}" for k in skill.focus if k not in FOCUS_KINDS]
    if not skill.focus:
        out.append("no focus kind")
    if skill.shape not in SHAPES:
        out.append(f"shape {skill.shape!r} is not one of {', '.join(SHAPES)}")
    if not skill.body:
        out.append("empty body")
    return out


def _rank(s: Skill) -> int:
    return ORDER.index(s.id) if s.id in ORDER else len(ORDER)


def _load(directory: Path) -> tuple[Skill, ...]:
    skills: list[Skill] = []
    bad: list[str] = []
    for f in sorted(directory.glob("*.md")):
        skill, problems = parse(f)
        if skill is not None:
            problems += validate(skill)
        if problems:
            bad.append(f"{f.name}: " + "; ".join(problems))
        elif skill is not None:
            skills.append(skill)
    if bad:
        raise SkillError("invalid skill files:\n" + "\n".join(bad))
    return tuple(sorted(skills, key=lambda s: (_rank(s), s.id)))


@functools.lru_cache(maxsize=4)
def _cached(directory: Path) -> tuple[Skill, ...]:
    return _load(directory)


def load_all(directory: Path | None = None) -> tuple[Skill, ...]:
    """Every skill of ``directory`` (this package by default), validated, in the design table's
    order. Cached per directory: a file edited at run time is read again only after a restart.
    Raises ``SkillError`` when any file is invalid, so a bad skill fails at start, not mid-turn."""
    return _cached((directory or DIR).resolve())


def get(skill_id: str) -> Skill | None:
    return next((s for s in load_all() if s.id == skill_id), None)


def route(
    question: str,
    focus_kind: str | None = None,
    mode: str | None = None,
    skills: Iterable[Skill] | None = None,
) -> list[Skill]:
    """At most ``MAX_SKILLS`` skills for ``question``, the most trigger hits first. A skill needs
    one hit at least: a focus kind alone never routes. Ties go to the skill whose focus holds
    ``focus_kind``, then to the one whose shape the chat ``mode`` prefers, then the design order."""
    q = _nfc(str(question or ""))
    prefer = MODE_SHAPE.get(str(mode or "").strip().lower())
    scored = []
    for s in load_all() if skills is None else skills:
        n = s.hits(q)
        if n:
            scored.append((-n, focus_kind not in s.focus, s.shape != prefer, _rank(s), s.id, s))
    scored.sort(key=lambda x: x[:5])
    return [x[-1] for x in scored[:MAX_SKILLS]]


def tools_to_load(skills: Sequence[Skill]) -> list[str]:
    """The required tools of the routed skills, in order, each once."""
    return list(dict.fromkeys(t for s in skills for t in s.tools_required))


def prompt_block(skills: Sequence[Skill]) -> str:
    """The text for a turn's prompt: one titled part per skill with its body. Empty without a
    skill, so a question no skill matches runs as before."""
    if not skills:
        return ""
    parts = ["ANALYSIS SKILL. Work through the script below for this question; the answer rules "
             "above still hold and win over the script when the two differ."]  # fmt: skip
    for s in skills:
        opt = f"; may also call {', '.join(s.tools_optional)}" if s.tools_optional else ""
        parts.append(f"SKILL {s.id} (tools: {', '.join(s.tools_required)}{opt})\n{s.body}")
    return "\n\n".join(parts)
