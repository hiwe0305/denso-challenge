"""`fw egocentric steps gold | compare | run | review | score` (DA-59).

    gold <work> --out <dir>            blank sheets for two people, numbered videos, the split
    compare <sheet-a> <sheet-b>        how far they agree, and every difference to settle
    run <work> --answers <sheet>       label the steps of the clips (two models)
    review <work> --export | --apply   a person settles open steps; audits of accepted ones
    score <work> --answers <sheet>     the scoring clips against the answers: a gate report

`--root` names the source's folder when the work directory came from another machine. Gate
reports and audits are kept under `<store>/labels/`. A run above `shadow` is refused without
a report that passed with the same settings. GPU jobs are run by Hiếu from a RunPlan.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections.abc import Mapping
from pathlib import Path
from statistics import median
from typing import Annotated, Any

import typer
from flywheel.data.api import job_ledger
from flywheel.data.config import store_root
from flywheel.data.ingest.egocentric.config import load_config
from flywheel.data.ingest.egocentric.console import refusals, say
from flywheel.data.ingest.egocentric.files import replacing, write_text
from flywheel.data.ingest.egocentric.steps import review as reviewing
from flywheel.data.ingest.egocentric.steps.agree import compare as compare_sheets
from flywheel.data.ingest.egocentric.steps.clips import open_work, write_numbered
from flywheel.data.ingest.egocentric.steps.config import Mode, StepsConfig, load_steps_config
from flywheel.data.ingest.egocentric.steps.cut import fit_fractions
from flywheel.data.ingest.egocentric.steps.gate import (
    allowed_mode,
    append_audits,
    fingerprint,
    next_attempt,
    read_audits,
    read_reports,
    report_for,
)
from flywheel.data.ingest.egocentric.steps.run import label_work, read_record, tuning_for
from flywheel.data.ingest.egocentric.steps.score import (
    gate_report,
    score_checker,
    score_labels,
    wrong_labels,
)
from flywheel.data.ingest.egocentric.steps.sheet import SheetClip, choose, read_sheet, write_sheet
from flywheel.data.ingest.egocentric.steps.vocab import Vocab, load_vocab
from flywheel.data.ingest.egocentric.vlm import OpenAIVision

app = typer.Typer(no_args_is_help=True, help="Step labels of egocentric clips and their gate.")
STORY = "DA-59"
# Assumptions for the estimated ledger rows, not measurements: seconds per unit.
ESTIMATE = {"gold": (1.0, "clip"), "run": (60.0, "clip"), "review": (0.1, "clip"),
            "score": (3.0, "wrong label")}
SPLIT = "split.json"

Work = Annotated[Path, typer.Argument(help="work directory of `fw egocentric ingest`")]
Answers = Annotated[Path, typer.Option(help="the agreed sheet of the annotators")]
Split = Annotated[Path, typer.Option(help="split.json that `steps gold` wrote")]
Root = Annotated[Path | None, typer.Option(help="the source's folder on this machine")]
Config = Annotated[Path, typer.Option(help="egocentric pipeline config")]
Steps = Annotated[Path, typer.Option(help="step label config")]
Words = Annotated[Path, typer.Option(help="closed vocabulary")]
RunPlan = Annotated[str | None, typer.Option(help="RunPlan id")]
Endpoint = Annotated[str, typer.Option(help="OpenAI-compatible base URL, .../v1")]
CONFIG, STEPS_CONFIG, VOCAB = (Path("configs/data") / name for name in (
    "egocentric.yaml", "egocentric-steps.yaml", "label-vocab.yaml"))


@app.command()
def gold(
    work: Work,
    out: Annotated[Path, typer.Option(help="folder for the sheets and videos")],
    tune: Annotated[int, typer.Option(help="clips to tune on")] = 10,
    score: Annotated[int, typer.Option(help="clips to score on")] = 50,
    task: Annotated[list[str] | None, typer.Option(help="only these tasks")] = None,
    root: Root = None,
    config: Steps = STEPS_CONFIG,
    vocab: Words = VOCAB,
    run_plan_id: RunPlan = None,
) -> None:
    """Blank sheets for two people, with the clips drawn once by the config's seed."""
    with refusals():
        cfg, words = load_steps_config(config), load_vocab(vocab)
        if (out / SPLIT).exists():
            raise ValueError(f"{out / SPLIT} exists: the clips are drawn once")
        with _job("gold", tune + score, run_plan_id):
            clips = open_work(work, root)
            wanted = set(task or words.tasks)
            ids = [e for e, b in clips.bundles.items() if b.task in wanted & words.tasks.keys()]
            split = choose(ids, tune, score, cfg.answers.seed)
            order = sorted(split)
            random.Random(cfg.answers.seed).shuffle(order)  # nobody sees which clips score
            chosen = [clips.clip(e) for e in order]
            write_numbered(clips, order, out / "videos", cfg.answers.slow_down)
            for name in ("sheet-a.csv", "sheet-b.csv"):
                write_sheet(out / name, chosen, words, cfg.answers.blank_steps)
            write_text(out / "HOWTO.md", _howto(words, {c.task for c in chosen}))
            write_text(out / SPLIT, json.dumps(split, indent=2, sort_keys=True) + "\n")
    say(f"{len(order)} clips ({tune} to tune, {score} to score): {out}")


@app.command()
def compare(
    first: Annotated[Path, typer.Argument(help="sheet of one person")],
    second: Annotated[Path, typer.Argument(help="sheet of the other")],
    out: Annotated[Path, typer.Option(help="CSV of every difference")],
    vocab: Words = VOCAB,
) -> None:
    """Agreement of two people, the ceiling for a model (design 6.1)."""
    with refusals():
        words = load_vocab(vocab)
        found = compare_sheets(read_sheet(first, words), read_sheet(second, words))
        with replacing(out) as temporary, temporary.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(("episode_id", "step", "field", first.name, second.name))
            writer.writerows((d.episode_id, d.step + 1, d.field, d.first, d.second)
                             for d in found.differences)
    say(f"{found.clips} clips, {found.pairs} paired steps, {found.unmatched} without a pair")
    for name, value in found.kappa.items():
        shown = "one word only" if value is None else f"kappa {value:.2f}"
        say(f"  {name}: same in {found.agreed[name]:.0%}, {shown}")
    if found.boundary_s:
        near = sum(b <= 0.3 for b in found.boundary_s) / len(found.boundary_s)
        say(f"  starts: median {median(found.boundary_s):.2f} s apart, {near:.0%} within 0.3 s")
    say(f"{len(found.differences)} differences to settle: {out}")


@app.command()
def run(
    work: Work,
    answers: Answers,
    split: Split,
    labeler: Endpoint,
    checker: Endpoint,
    only: Annotated[str, typer.Option(help="tune, score or all clips")] = "all",
    root: Root = None,
    config: Config = CONFIG,
    steps_config: Steps = STEPS_CONFIG,
    vocab: Words = VOCAB,
    run_plan_id: RunPlan = None,
) -> None:
    """Cut, label, check and route the steps; `step_labels.json` and `steps.parquet`."""
    with refusals():
        cfg, words, ego = load_steps_config(steps_config), load_vocab(vocab), load_config(config)
        parts = _parts(answers, split, words)
        if only not in ("tune", "score", "all"):
            raise ValueError(f"--only {only!r} is not tune, score or all")
        clips = open_work(work, root)
        ids = sorted(e for e, b in clips.bundles.items() if b.task in words.tasks) \
            if only == "all" else sorted(parts[only].keys() & clips.bundles.keys())
        if not ids:
            raise ValueError(f"{work}: no clip to label")
        mark = fingerprint(words, cfg, ego, _sha(parts["tune"]))
        modes = _modes({clips.bundles[e].task for e in ids}, cfg, mark)
        with _job("run", len(ids), run_plan_id) as job:
            tuning = tuning_for({clips.bundles[e].task for e in ids}, parts["tune"], clips,
                                words, cfg, _labels() / "tuning", mark)
            records = label_work(clips, ids, modes, tuning, words, cfg, ego,
                                 _model(cfg, "labeler", labeler), _model(cfg, "checker", checker),
                                 mark)
            every = [s for r in records.values() for s in r["steps"]]
            alone = sum(set(s["failed"]) <= {"mode"} for s in every)
            job.notes.append(f"{len(every)} steps, {alone} hold every condition; modes {modes}")
    if only == "all" and (left := len(clips.bundles) - len(ids)):
        say(f"{left} clips of tasks that are not in the vocabulary were left out")
    say(f"{len(records)} clips, {len(every)} steps; {alone} hold every condition but the mode")
    say(f"modes: {modes}; settings {mark[:12]}")


@app.command()
def review(
    work: Work,
    folder: Annotated[Path, typer.Option(help="folder of the sheet")],
    export: Annotated[bool, typer.Option("--export", help="write the sheet")] = False,
    apply: Annotated[bool, typer.Option("--apply", help="write a filled sheet back")] = False,
    root: Root = None,
    steps_config: Steps = STEPS_CONFIG,
    vocab: Words = VOCAB,
    run_plan_id: RunPlan = None,
) -> None:
    """A person settles the open steps and looks again at a share of the accepted ones."""
    with refusals():
        if export == apply:
            raise ValueError("give exactly one of --export and --apply")
        cfg, words = load_steps_config(steps_config), load_vocab(vocab)
        clips = open_work(work, root)
        records = {e: r for e in clips.bundles if (r := _record(work, e)) is not None
                   and r["mode"] != "shadow"}
        if not records:
            raise ValueError(f"{work}: no clip ran above shadow")
        with _job("review", len(records), run_plan_id):
            if export:
                if (folder / reviewing.SHEET).exists():
                    raise ValueError(f"{folder / reviewing.SHEET} exists; apply or move it first")
                done = reviewing.export(work, records, {e: clips.clip(e) for e in records}, words,
                                        cfg.audit.share, cfg.answers.seed,
                                        cfg.answers.blank_steps, folder)
                message = (f"{done.clips} clips to look at: {done.open_steps} open steps,"
                           f" {done.audited} accepted ones to audit: {folder / reviewing.SHEET};"
                           " write x in `seen` for every clip you looked at")
            else:
                audits = reviewing.apply(work, records, folder, words, cfg.gate.within_s)
                append_audits(_labels() / "audits.jsonl", audits)
                wrong = sum(not a.correct for a in audits)
                message = f"written back; {len(audits)} audits, {wrong} wrong"
    say(message)


@app.command()
def score(
    work: Work,
    answers: Answers,
    split: Split,
    checker: Endpoint,
    task: Annotated[str, typer.Option(help="the task to score")] = "two_table",
    part: Annotated[str, typer.Option(help="score, or tune: opens nothing")] = "score",
    root: Root = None,
    config: Config = CONFIG,
    steps_config: Steps = STEPS_CONFIG,
    vocab: Words = VOCAB,
    run_plan_id: RunPlan = None,
) -> None:
    """Score the run on the scoring clips. Each call uses up one attempt; `--part tune` prints
    the same numbers of the tuning clips, to choose settings by, and uses up none."""
    with refusals():
        cfg, words, ego = load_steps_config(steps_config), load_vocab(vocab), load_config(config)
        parts = _parts(answers, split, words)
        if part not in parts:
            raise ValueError(f"--part {part!r} is not tune or score")
        truth = {e: a for e, a in parts[part].items() if a.clip.task == task}
        if not truth:
            raise ValueError(f"no {part} clip of task {task!r}")
        clips = open_work(work, root)
        records = {e: read_record(work, e) for e in truth}
        mark = fingerprint(words, cfg, ego, _sha(parts["tune"]))
        if stale := [e for e, r in records.items() if r["fingerprint"] != mark]:
            raise ValueError(f"{len(stale)} clips were labelled with other settings; run again")
        earlier = read_reports(_labels() / "gate", task)
        attempt = 0 if part == "tune" else next_attempt(earlier, sorted(truth), mark)
        wrong = wrong_labels(truth, words, cfg.gate.wrong_per_kind, cfg.ask.seed)
        with _job("score", len(wrong), run_plan_id) as job:
            fractions = fit_fractions(parts["tune"].values(), words.fixed_order).get(task)
            labels = {**score_labels(truth, records, fractions, words, cfg),
                      "answers_sha": _sha(truth)}
            checked = score_checker(
                wrong, truth, {e: r["second_starts"] for e, r in records.items()},
                {e: clips.frames_of(e, cfg.max_image_side_px) for e in truth},
                _model(cfg, "checker", checker), words, cfg)
            report = gate_report(task, mark, attempt, labels, checked, cfg)
            if part == "score":
                path = report.write(_labels() / "gate")
                job.notes.append(f"{path.name}: assisted {report.assisted}, auto {report.auto}")
    fixed = labels["tiou_fixed"]
    title = "tuning clips: opens nothing" if part == "tune" else f"score number {attempt}"
    say(f"{task}, {title}, {labels['clips']} clips, {labels['steps']} steps")
    say(f"  cut: mean tIoU {labels['tiou']:.3f}, fixed fractions "
        + ("none" if fixed is None else f"{fixed:.3f}"))
    if labels["second_tiou"] is None:
        say("  second source: found in no clip, so no step can be accepted")
    else:
        say(f"  second source, found in {labels['second_found']:.0%} of clips: mean tIoU"
            f" {labels['second_tiou']:.3f},"
            f" {labels['second_within_share']:.0%} of its starts within {cfg.gate.within_s:g} s")
    say(f"  {labels['seconds_per_step']:.1f} s per step")
    say(f"  labels: {labels['accepted_right']}/{labels['accepted']} accepted steps right, 95 %"
        f" low {labels['correct_low']:.3f}, coverage {labels['coverage']:.0%}")
    if labels["order_right"] is not None:
        say(f"  the fixed order alone is right in {labels['order_right']:.0%} of the true steps")
    say(f"  wrong labels refused by the checker: {checked['caught_by_checker']}")
    if part == "tune":
        return
    say(f"gate: assisted {'open' if report.assisted else 'closed'},"
        f" auto {'open' if report.auto else 'closed'}: {path}")


def _parts(answers: Path, split: Path, vocab: Vocab) -> dict[str, dict[str, SheetClip]]:
    """The answers of the tuning and of the scoring clips."""
    given = read_sheet(answers, vocab)
    parts: dict[str, str] = json.loads(split.read_text())
    if strange := sorted(given.keys() ^ parts.keys()):
        raise ValueError(f"{answers.name} and {split.name} differ in {len(strange)} clips:"
                         f" {', '.join(strange[:5])}")
    return {part: {e: a for e, a in given.items() if parts[e] == part}
            for part in ("tune", "score")}


def _sha(answers: Mapping[str, SheetClip]) -> str:
    return hashlib.sha256(repr(sorted(answers.items())).encode()).hexdigest()


def _modes(tasks: set[str], cfg: StepsConfig, mark: str) -> dict[str, Mode]:
    audits = read_audits(_labels() / "audits.jsonl")
    out = {}
    for name in sorted(tasks):
        report = report_for(read_reports(_labels() / "gate", name), mark)
        out[name] = allowed_mode(name, cfg.modes.get(name, "shadow"),
                                 report, mark, audits, cfg.audit)
    return out


def _record(work: Path, eid: str) -> dict[str, Any] | None:
    try:
        return read_record(work, eid)
    except FileNotFoundError:
        return None


def _model(cfg: StepsConfig, role: str, endpoint: str) -> OpenAIVision:
    model = cfg.labeler if role == "labeler" else cfg.checker
    return OpenAIVision(endpoint, model.served, cfg.timeout_s, local_hosts=cfg.local_hosts)


def _labels() -> Path:
    return store_root() / "labels"


def _job(command: str, units: int, run_plan_id: str | None) -> Any:
    per, unit = ESTIMATE[command]
    return job_ledger("pipeline", f"ego_steps_{command}", per * units,
                      note=f"assumed {per:g} s per {unit} x {units} {unit}s",
                      run_plan_id=run_plan_id, story=STORY)


def _howto(vocab: Vocab, tasks: set[str]) -> str:
    """Instructions for the two annotators, in Vietnamese; the words stay as the sheet wants."""
    lines = [
        "# Cách gán bước", "",
        "Mỗi người làm một bảng (`sheet-a.csv` hoặc `sheet-b.csv`), **không xem bảng của nhau**"
        " và không hỏi model.", "",
        "1. Mở `videos/<episode_id>.mp4`. Số ở góc trên trái là số khung; video chạy chậm lại.",
        "2. Mỗi dòng là một bước. `start_frame` là khung đầu tiên của bước. Bước đầu luôn là 0.",
        "3. Bước kết thúc khi bước sau bắt đầu. Bước cuối kéo tới hết clip.",
        "4. Điền `verb`, `object`, `hand`. Điền `source`, `target` khi bảng dưới có ghi.",
        "5. `release_frame` (dòng nào cũng được): khung tay rời vật ở bước cuối, nếu thấy.",
        "6. Dòng thừa thì để trống. Không thêm cột, không sửa các cột đầu.", "",
        "`hand`: `left`, `right`, `both`, hoặc `unclear`. `object`: một từ ở cột `objects`, hoặc"
        " `other`. Nơi không thấy rõ: `not_visible`.", "",
        "| verb | Nghĩa | source | target |", "|---|---|---|---|"]
    used = sorted({v for t in tasks for v in vocab.tasks[t].verbs})
    for name in used:
        verb = vocab.verbs[name]
        asked = ["có" if word else "" for word in (verb.source_word, verb.target_word)]
        lines.append(f"| `{name}` | {verb.definition} | {asked[0]} | {asked[1]} |")
    lines += ["| `other` | không từ nào ở trên đúng | | |", "",
              "| Task | verb được dùng | Nơi (`source`, `target`) |", "|---|---|---|"]
    lines += [f"| {t} | {', '.join(vocab.tasks[t].verbs)} |"
              f" {', '.join(vocab.tasks[t].places) or 'để trống'} |" for t in sorted(tasks)]
    told = {p: how for t in sorted(tasks) for p, how in vocab.tasks[t].places.items()}
    if told:
        lines += ["", "Phân biệt nơi:", "", *(f"- `{p}`: {how}" for p, how in told.items())]
    return "\n".join(lines) + "\n"
