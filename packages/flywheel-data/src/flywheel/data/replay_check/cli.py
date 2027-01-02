"""`python -m flywheel.data.replay_check replay | calibrate | reports` (DA-17).

    replay     run the SIMPLE adapter's dynamic replay of a dataset as one job:
               `<python> -m flywheel_simple.replay.outcomes`, in the SIMPLE venv the
               caller names, writes <work>/replay_outcomes.jsonl. The lane starts the
               process and never imports the adapter (03 section 7.3); the caller's
               environment (PYTHONPATH, MUJOCO_GL) is passed on as is.
    calibrate  thresholds from a clean dataset and its replay outcomes: writes
               configs/data/replay.yaml (AC 3) and prints its version@hash.
    reports    one ReplayReport per episode and mode of a source `fw data ingest`
               registered: <out>/<episode_id>.kinematic.json, and .dynamic.json when
               --outcomes is given. `fw data qa <work> --replay <out>` reads them, and
               runs the kinematic ones it is not given
               (AC 4): a kinematic issue rejects, a dynamic one flags (qa.yaml).

Every command is one job with its estimated and measured LedgerEntry
(`job_ledger`, run plan `g0-DA-17-<yyyymmdd>` unless one is given). A refusal
exits 2 with the reason; the measured row is still written.
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Annotated, Any

import typer
from flywheel.data.config import default_embodiment, load_embodiment, store_root
from flywheel.data.ingest.lerobot import iter_episodes, read_info
from flywheel.data.ingest.sources import load_robot, load_source
from flywheel.data.ledger import job_ledger
from flywheel.data.replay_check.dynamic import read_outcomes, report_from_outcome
from flywheel.data.replay_check.run import kinematic_reports
from flywheel.data.replay_check.thresholds import (
    REPLAY_YAML,
    check_fits,
    dump_thresholds,
    keep_dynamic,
    load_thresholds,
)
from flywheel.data.replay_check.thresholds import (
    calibrate as calibrate_thresholds,
)

app = typer.Typer(no_args_is_help=True)
STORY = "DA-17"
ADAPTER = "flywheel_simple.replay.outcomes"
# Assumption for the estimated row, not a measurement: wall seconds per frame of one
# replay worker (one 581-frame psi-data episode took 26 s on rtx3060, 4/11/2026).
REPLAY_S_PER_FRAME = 0.05
CHECK_S_PER_FRAME = 5e-5  # as `fw data qa`
LAYOUT = Path("configs/embodiments/g1.yaml")
HEADER = """\
# Thresholds of the replay checks (DA-17 AC 3; design 6.3, 10). Written by
# `python -m flywheel.data.replay_check calibrate`; do not edit by hand, calibrate again.
#
# Every key is required (flywheel.data.replay_check.thresholds.load_thresholds); a
# ReplayThresholds carries version@<first 12 hex of the sha256 of this file>.
# kinematic: at `quantile` of the clean episodes (1.0 = their largest value), since a
#   kinematic issue rejects the episode (qa.yaml replay_kinematic). The timestamp
#   tolerance, min_move, max_lag and the 1e-5 rad floor of limit_tolerance are fixed in code.
# dynamic: at `quantile` (p99, design 6.3) of the episodes whose replay succeeded; a
#   dynamic issue flags the episode (qa.yaml replay_dynamic).
"""

RunPlan = Annotated[str | None, typer.Option(help="RunPlan id; default g0-DA-17-<yyyymmdd>")]


@app.callback()
def root() -> None:
    """Replay checks of the robot sources (DA-17)."""


@app.command()
def replay(
    dataset: Annotated[Path, typer.Argument(help="SIMPLE LeRobot v2.1 dataset")],
    work: Annotated[Path, typer.Option(help="directory for replay_outcomes.jsonl")],
    python: Annotated[str, typer.Option(help="python of the SIMPLE venv")],
    workers: Annotated[int, typer.Option(help="replay processes, one env each")] = 1,
    env_id: Annotated[str | None, typer.Option(help="default simple/<dataset dir name>")] = None,
    clock: Annotated[str | None, typer.Option(help="sim (adapter default) or wall")] = None,
    run_plan_id: RunPlan = None,
) -> None:
    """Dynamic replay of every episode through the decoupled WBC (AC 2)."""
    frames = sum(int(r["length"]) for r in _episode_rows(dataset))
    estimate = frames * REPLAY_S_PER_FRAME / max(workers, 1)
    note = f"{frames} frames x {REPLAY_S_PER_FRAME} s / {workers} workers (assumed)"
    cmd = [python, "-m", ADAPTER, str(dataset), "--work", str(work), "--workers", str(workers)]
    cmd += ["--env-id", env_id] if env_id else []
    cmd += ["--clock", clock] if clock else []
    with job_ledger("replay", "replay", estimate, note=note, story=STORY,
                    run_plan_id=run_plan_id) as job:
        code = subprocess.run(cmd).returncode
        summary = work / "replay_run.json"
        if summary.is_file():
            job.notes.append(summary.read_text().replace("\n", " "))
        if code:
            job.notes.append(f"adapter exit {code}")
    if code:
        _refuse(f"replay of {dataset} failed (exit {code}); see {work}/shard-*/replay.log")
    typer.echo(f"outcomes: {work / 'replay_outcomes.jsonl'}")
    typer.echo(f"ledger: {job.run_plan_id}/{job.job_id}")


@app.command()
def calibrate(
    datasets: Annotated[list[Path], typer.Argument(help="clean LeRobot v2.1 datasets")],
    calibration: Annotated[str, typer.Option(help="what was calibrated on, for the file")],
    outcomes: Annotated[
        Path | None,
        typer.Option(help="replay_outcomes.jsonl of the dataset; without it, kinematic only"),
    ] = None,
    dynamic_from: Annotated[
        Path | None,
        typer.Option(help="thresholds file whose dynamic part is kept, instead of --outcomes"),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option(help="thresholds file to write; only G1 with a dynamic part has a"
                          f" default, {REPLAY_YAML}"),
    ] = None,
    layout: Annotated[Path, typer.Option(help="embodiment file of the robot")] = LAYOUT,
    quantile: Annotated[float, typer.Option(help="dynamic quantile")] = 0.99,
    kinematic_quantile: Annotated[float, typer.Option(help="kinematic quantile")] = 1.0,
    run_plan_id: RunPlan = None,
) -> None:
    """Calibrate the replay thresholds on clean episodes (AC 3)."""
    robot = load_embodiment(layout)
    if outcomes and dynamic_from:
        _refuse("the dynamic part comes from --outcomes or from --dynamic-from, not both")
    if outcomes and len(datasets) > 1:
        _refuse("--outcomes names episodes by index, so it goes with one dataset")
    if out is None:
        whole = outcomes is not None or dynamic_from is not None
        if not whole or robot.embodiment_id != default_embodiment().embodiment_id:
            _refuse(f"{REPLAY_YAML} holds G1's thresholds, dynamic ones included; name another"
                    " file with --out")
        out = REPLAY_YAML
    frames_count = sum(int(r["length"]) for d in datasets for r in _episode_rows(d))
    with job_ledger("qa", "replay_calibrate", frames_count * CHECK_S_PER_FRAME,
                    note=f"{frames_count} frames x {CHECK_S_PER_FRAME} s (assumed)",
                    story=STORY, run_plan_id=run_plan_id) as job:
        by_index = read_outcomes(outcomes) if outcomes else {}
        frames = [f for dataset in datasets for f in iter_episodes(dataset, robot)]
        missing = [f.episode_index for f in frames if f.episode_index not in by_index]
        if outcomes and missing:
            job.notes.append(f"{len(missing)} episodes without an outcome")
            _refuse(f"{outcomes}: no outcome for episodes {missing[:5]}")
        th = calibrate_thresholds(
            [by_index[f.episode_index] for f in frames] if outcomes else None, quantile,
            frames=frames, layout=robot.action, state=robot.state,
            kinematic_quantile=kinematic_quantile, embodiment_id=robot.embodiment_id)
        if dynamic_from:
            try:
                th = keep_dynamic(th, dynamic_from)
            except ValueError as error:
                job.notes.append(f"refused: {error}")
                _refuse(str(error))
        out.write_text(HEADER + dump_thresholds(th, calibration))
        version = load_thresholds(out).version
        passed = sum(by_index[f.episode_index].success for f in frames if outcomes)
        told = (f"{passed}/{len(frames)} replays succeeded" if outcomes
                else f"{len(frames)} episodes of {len(datasets)} dataset"
                f"{'s' if len(datasets) > 1 else ''}, "
                + (f"dynamic part of {dynamic_from}" if dynamic_from else "no dynamic replay"))
        job.notes.append(f"{version}; {told}")
    typer.echo(f"{out}: {version}; {told}")
    typer.echo(f"ledger: {job.run_plan_id}/{job.job_id}")


@app.command()
def reports(
    work: Annotated[Path, typer.Argument(help="work directory that `fw data ingest` printed")],
    out: Annotated[Path, typer.Option(help="new directory for the ReplayReport .json files")],
    outcomes: Annotated[Path | None, typer.Option(help="replay_outcomes.jsonl")] = None,
    config: Annotated[Path, typer.Option(help="replay thresholds")] = REPLAY_YAML,
    layout: Annotated[Path, typer.Option(help="embodiment file of the robot")] = LAYOUT,
    run_plan_id: RunPlan = None,
) -> None:
    """Write the ReplayReports of every episode of an ingested source (AC 4)."""
    source = load_source((work / "source.json").read_text())
    indices: dict[str, int] = json.loads((work / "episode_index.json").read_text())
    dataset = store_root() / source.store_path
    frames_count = sum(int(r["length"]) for r in _episode_rows(dataset))
    if out.exists() and any(out.iterdir()):
        _refuse(f"{out} is not empty; give a new directory")
    with job_ledger("qa", "replay_check", frames_count * CHECK_S_PER_FRAME,
                    note=f"{frames_count} frames x {CHECK_S_PER_FRAME} s (assumed)",
                    story=STORY, run_plan_id=run_plan_id) as job:
        try:
            robot = load_robot(layout, source)
            th = load_thresholds(config)
            check_fits(th, robot)
            if outcomes and not th.state_error:
                raise ValueError(f"{config} has no dynamic threshold: it was calibrated without"
                                 " replays, so outcomes cannot be judged")
        except ValueError as error:
            job.notes.append(f"refused: {error}")
            _refuse(str(error))
        fps = float(read_info(dataset)["fps"])
        by_index = read_outcomes(outcomes) if outcomes else {}
        ids = {index: episode_id for episode_id, index in indices.items()}
        out.mkdir(parents=True, exist_ok=True)
        kinematic, passed_over = kinematic_reports(
            ((ids[f.episode_index], f) for f in iter_episodes(dataset, robot)), robot, th, fps=fps)
        codes: Counter[str] = Counter()
        flagged = {"kinematic": 0, "dynamic": 0}
        unreplayed = 0
        for episode_id, report in kinematic.items():
            built = [report]
            index = indices[episode_id]
            if index in by_index:
                built.append(report_from_outcome(episode_id, by_index[index], th))
            elif outcomes:
                unreplayed += 1
            for report in built:
                (out / f"{episode_id}.{report.mode}.json").write_text(report.model_dump_json())
                flagged[report.mode] += bool(report.issues)
                codes.update(f"{report.mode}:{i.code}" for i in report.issues)
        summary = (f"{len(ids)} episodes, thresholds {th.version}; with issues: kinematic"
                   f" {flagged['kinematic']}, dynamic {flagged['dynamic']}; {dict(codes)}")
        summary = "; ".join([summary, *passed_over])
        job.notes.append(summary + (f"; {unreplayed} without an outcome" if unreplayed else ""))
    typer.echo(summary)
    if unreplayed:
        typer.echo(f"{unreplayed} episodes have no replay outcome: no dynamic report")
    typer.echo(f"reports: {out}")
    typer.echo(f"ledger: {job.run_plan_id}/{job.job_id}")


def _episode_rows(dataset: Path) -> list[dict[str, Any]]:
    read_info(dataset)
    rows = (dataset / "meta" / "episodes.jsonl").read_text().splitlines()
    return [json.loads(r) for r in rows if r.strip()]


def _refuse(reason: str) -> None:
    typer.echo(f"refused: {reason}", err=True)
    raise typer.Exit(2)
