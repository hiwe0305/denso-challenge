# DA-59 Egocentric Step Labels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Hiếu asked on 31/12/2026 to go straight on to the work, so tasks 1–6 run natively in one session, with one fresh reviewer at the end. Tasks 7–9 wait for people or the GPU.

**Goal:** Give every step of an egocentric clip a structured label and a sentence, and measure on human answers whether a person can be left out.

**Architecture:** A new subpackage `flywheel.data.ingest.egocentric.steps` beside the current cutter. It reads the same gated work directory and writes two new files per episode, `steps.parquet` and `step_labels.json`; `segments.parquet`, QA and the stage 1 export are not touched. Models sit behind the existing `VisionModel` Protocol, so tests use fakes and need no GPU.

**Tech Stack:** Python 3.10, numpy, pyarrow, PyYAML, typer; OpenCV only through `video.py`.

**Spec:** [2026-12-31-data-labeling-design.md](../specs/2026-12-31-data-labeling-design.md), sections 5 and 6.

## Global Constraints

- Frames go only to endpoints `check_endpoint` allows; `require_gate` runs before a frame is read.
- No import of an adapter, `torch` or another lane.
- Every config key is required; an unknown key is an error.
- Injected wrong labels live only in the scorer; they never reach `steps.parquet`.
- Gate values, verbatim from design 6.2: `assisted` correct ≥ 0.90 (Wilson 95 % low), caught ≥ 0.80; `auto` boundaries within 0.3 s ≥ 0.90, correct ≥ 0.95, coverage ≥ 0.60, caught ≥ 0.90; tIoU not under the fixed fractions by more than 0.01.
- Commits: `DA-59/<n>: …`, Hiếu as the only author, a `Time-spent` line.

## Review Focus

1. A model that always gives the same letter: passes disagree after shuffling, so the step is never `auto` (task 4).
2. A clip shorter than the frames asked for: indices repeat or clamp, nothing raises (task 4).
3. A person's sheet with a blank row, a wrong word or starts out of order: refused with the row number (task 2).
4. The vocabulary or a prompt changes after the gate passed: `auto` is refused (task 6).
5. A run stops half way: old files stay, no mix of old and new (task 5).

## Files

| File under `steps/` | Responsibility |
|---|---|
| `vocab.py` | `label-vocab.yaml`; `StepLabel`; the sentence |
| `config.py` | `egocentric-steps.yaml` |
| `sheet.py` | CSV sheet of steps: write, read with checks; clip choice; numbered videos |
| `agree.py` | agreement of two annotators |
| `cut.py` | fixed fractions, DTW evidence, rule evidence, model evidence |
| `ask.py` | questions, passes, the checking model |
| `route.py` | conditions, `Step`, `steps.parquet` and `step_labels.json` |
| `score.py` | metrics, wrong labels, the gate report |
| `gate.py` | fingerprint, allowed mode, fallback |
| `run.py` | one work directory end to end |

CLI in `egocentric_cli.py`: `gold`, `gold-compare`, `steps`, `steps-review`, `steps-score`.

### Task 1: Vocabulary and sentence

**Produces:** `load_vocab(path) -> Vocab`; `Vocab.tasks: dict[str, TaskVocab]`, `Vocab.verbs: dict[str, Verb]`, `Vocab.sha256`; `StepLabel(verb, object, hand, source, target)`; `sentence(label, vocab) -> str`; `TaskVocab.sequence: tuple[StepLabel, ...] | None`.

- [ ] Tests: the tray sequence reads "Carry the tray from table A to table B with both hands."; the same label gives the same sentence; an unknown verb in a sequence, a missing key and an unknown key are each refused; a `not_visible` place is left out of the sentence.
- [ ] Write `configs/data/label-vocab.yaml`: about 20 verbs, the tray task and 20 EgoDex tasks. Commit `DA-59/1.1`.

### Task 2: Answer sheets

**Produces:** `SheetStep(start, label)`, `SheetClip(episode_id, task, frames, fps, steps, release)`; `choose(ids, tune, score, seed) -> dict[str, str]`; `write_sheet(path, rows, blanks)`, `read_sheet(path, vocab) -> dict[str, SheetClip]`; `compare(a, b) -> Agreement`.

- [ ] Tests: a blank sheet holds no model suggestion and no old mark; the split is fixed by the seed and disjoint; review focus 3; kappa is 1 for equal sheets and near 0 for independent ones; boundary differences come out in seconds.
- [ ] `gold` also writes a slowed copy of each video with the frame number on it, read only through `video_of`. `--root` points at the source's folder on another machine; hashes are still checked. Commit `DA-59/1.2`.

### Task 3: Cutting

**Produces:** `fit_fractions(clips) -> dict[str, tuple[float, ...]]`; `at_fractions(fractions, frames) -> list[int]`; `Evidence = Callable[[Clip], list[int] | None]`; `gap_s(a, b, fps) -> float`.

- [ ] Tests: fractions fitted on clips cut alike give the marks back; DTW moves a mark with a time-warped feature; evidence that finds nothing gives `None`, which counts as disagreement.
- [ ] Commit `DA-59/3`.

### Task 4: Asking and checking

**Produces:** `ask_label(model, images, task, objects, passes, seed) -> Asked`; `check_label(model, images, sentence, seed) -> Literal["correct", "wrong", "cannot_tell"]`; `PROMPTS_SHA`.

- [ ] Tests with fakes: a model that reads the options gives the label; review focus 1 and 2; an answer that is no letter counts as unsure; options are shuffled between passes; the checker is never shown the step name or order.
- [ ] Commit `DA-59/4`.

### Task 5: Routing and files

**Produces:** `failed_conditions(...) -> list[str]`; `Step(frame_start, frame_end, step_id, description, label_source, route)`; `write_steps`, `read_steps`; `run.label_steps(work, ...)`.

- [ ] Tests: each of the six conditions of design 5.4 alone sends a step to `pending`; `shadow` writes no `steps.parquet`; `segments.parquet` keeps its hash; a blocked episode stops the run before a model is asked; review focus 5.
- [ ] Commit `DA-59/4`.

### Task 6: Scoring and the gate

**Produces:** `wilson_low(k, n)`, `score(gold, runs, ...) -> Score`, `wrong_labels(...)`, `GateReport`; `fingerprint(...)`, `allowed_mode(configured, report, fingerprint, audits) -> Mode`.

- [ ] Tests: each metric on hand-made clips with a known answer; Wilson low is 0.95 at 73/73; a checker that always says "correct" catches 0 of the wrong labels even where the step order alone would have blocked them; review focus 4; the fallback at 35 audits and at two early errors.
- [ ] Commit `DA-59/5`.

### Task 7: People annotate (Hiếu and a second person)

- [ ] `fw egocentric gold` for the 60 tray clips and the 40 EgoDex episodes; two independent sheets; `gold-compare`; one agreed sheet.

### Task 8: Model trial on the 20 tuning clips (Hiếu runs the GPU)

- [ ] RunPlan, candidates of design 5.3, choice of model, frames per step and evidence, a `Decision`.

### Task 9: One scoring run on the 80 clips

- [ ] Freeze, score once, write `docs/g0/egocentric-labels.md`, decide the mode of the tray task.
