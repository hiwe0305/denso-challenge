"""DA-59: the commands end to end on a small blurred source, with a fake endpoint."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from flywheel.data.egocentric_cli import app
from flywheel.data.ingest.egocentric.steps import cli
from flywheel.data.ingest.egocentric.steps.clips import WorkClips
from flywheel.data.ingest.egocentric.steps.sheet import COLUMNS
from typer.testing import CliRunner

runner = CliRunner()
FILL = [{"start_frame": "0", "verb": "reach", "source": "table A"},
        {"start_frame": "38", "verb": "carry", "source": "table A", "target": "table B"},
        {"start_frame": "112", "verb": "place", "target": "table B"}]


def call(*args: str, code: int = 0) -> str:
    result = runner.invoke(app, ["steps", *args])
    assert result.exit_code == code, result.output
    return str(result.output)


def fill(path: Path) -> None:
    rows = list(csv.DictReader(path.open()))
    for i, row in enumerate(rows):
        row.update({"object": "tray", "hand": "both", **FILL[i % 3]})
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


class Knows:
    """Reads the time of the step's first image off the prompt and answers for the tray."""

    name = "knows"

    def complete(self, prompt: str, images: Sequence[bytes]) -> str:
        if "does this step begin" in prompt:  # images are 10 frames apart
            return "5" if "Carry" in prompt else "12"
        texts = {t: letter for letter, t in re.findall(r"^([A-Z])\. (.+)$", prompt, flags=re.M)}
        if "taken at" not in prompt:
            return texts["every part of the sentence is right"]
        first = int(prompt.split("Images ")[1].split()[0]) - 1
        start = float(prompt.split("taken at ")[1].split(" seconds")[0].split(", ")[first])
        verb = "still rests" if start < 1 else "off its support" if start < 3 else "goes down"
        place = "table B" if "ends up" in prompt else "table A"
        return next(letter for text, letter in texts.items()
                    if text in ("tray", "both hands together") or text.startswith(place)
                    or verb in text)


@pytest.fixture
def configs(tmp_path: Path, config_path: Path) -> list[str]:
    steps = yaml.safe_load(Path("configs/data/egocentric-steps.yaml").read_text())
    steps["cut"]["evidence"] = "model"  # one tuning clip is no reference for itself
    path = tmp_path / "steps.yaml"
    path.write_text(yaml.safe_dump(steps))
    return ["--steps-config", str(path)]


def contents(folder: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_the_commands_in_order(
    tray_work: Path, tmp_path: Path, store: Path, config_path: Path, configs: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_model", lambda *_: Knows())
    out = tmp_path / "gold"
    call("gold", str(tray_work), "--out", str(out), "--tune", "1", "--score", "0")
    eid, = json.loads((out / "split.json").read_text())
    assert (out / "videos" / f"{eid}.mp4").is_file()
    howto = (out / "HOWTO.md").read_text()
    assert "`carry`" in howto and "`table A`: the table the tray rests on" in howto
    assert "drawn once" in call("gold", str(tray_work), "--out", str(out), code=2)
    for name in ("sheet-a.csv", "sheet-b.csv"):
        fill(out / name)
    told = call("compare", str(out / "sheet-a.csv"), str(out / "sheet-b.csv"), "--out",
                str(out / "differences.csv"))
    assert "verb: same in 100%, kappa 1.00" in told and "0 differences" in told

    given = ["--answers", str(out / "sheet-a.csv"), "--split", str(out / "split.json"), *configs,
             "--config", str(config_path)]
    models = ["--labeler", "http://localhost:1/v1", "--checker", "http://localhost:1/v1"]
    told = call("run", str(tray_work), *given, *models)
    assert "1 clips, 3 steps; 3 hold every condition but the mode" in told
    assert "'two_table': 'shadow'" in told
    assert "no score clip" in call("score", str(tray_work), *given, "--checker", "x", code=2)

    steps = Path(configs[1])
    data: dict[str, Any] = yaml.safe_load(steps.read_text())
    data["modes"] = {"two_table": "auto"}
    steps.write_text(yaml.safe_dump(data))
    refused = call("run", str(tray_work), *given, *models, code=2)
    assert "no gate report exists" in refused


def test_scoring_writes_one_report_per_attempt_and_opens_nothing_on_a_nodding_checker(
    tray_work: Path, tmp_path: Path, store: Path, config_path: Path, configs: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_model", lambda *_: Knows())
    out = tmp_path / "gold"
    call("gold", str(tray_work), "--out", str(out), "--tune", "0", "--score", "1")
    fill(out / "sheet-a.csv")
    given = ["--answers", str(out / "sheet-a.csv"), "--split", str(out / "split.json"), *configs,
             "--config", str(config_path)]
    models = ["--labeler", "x", "--checker", "x"]
    call("run", str(tray_work), *given, *models)
    before = contents(tray_work)
    told = call("score", str(tray_work), *given, "--checker", "x")
    assert contents(tray_work) == before  # no planted label reaches steps.parquet
    assert "score number 1" in told and "assisted closed, auto closed" in told
    told = call("score", str(tray_work), *given, "--checker", "x", code=2)
    assert "same settings" in told
    names = sorted(p.name for p in (store / "labels" / "gate").iterdir())
    assert names == ["two_table-1.json"]
    data = yaml.safe_load(Path(configs[1]).read_text())
    data["ask"]["passes"] = 2
    Path(configs[1]).write_text(yaml.safe_dump(data))
    assert "other settings" in call("score", str(tray_work), *given, "--checker", "x", code=2)


def test_tuning_clips_can_be_scored_without_using_an_attempt(
    tray_work: Path, tmp_path: Path, store: Path, config_path: Path, configs: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_model", lambda *_: Knows())
    out = tmp_path / "gold"
    call("gold", str(tray_work), "--out", str(out), "--tune", "1", "--score", "0")
    fill(out / "sheet-a.csv")
    given = ["--answers", str(out / "sheet-a.csv"), "--split", str(out / "split.json"), *configs,
             "--config", str(config_path)]
    call("run", str(tray_work), *given, "--labeler", "x", "--checker", "x")
    told = call("score", str(tray_work), *given, "--checker", "x", "--part", "tune")
    assert "tuning clips: opens nothing" in told and "second source, found in 100% of clips" in told
    assert not (store / "labels" / "gate").exists()


def test_a_work_directory_without_the_tuning_clips_uses_what_they_gave_before(
    tray_work: Path, tmp_path: Path, store: Path, config_path: Path, configs: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_model", lambda *_: Knows())
    out = tmp_path / "gold"
    call("gold", str(tray_work), "--out", str(out), "--tune", "1", "--score", "0")
    fill(out / "sheet-a.csv")
    given = ["--answers", str(out / "sheet-a.csv"), "--split", str(out / "split.json"), *configs,
             "--config", str(config_path), "--labeler", "x", "--checker", "x"]
    steps = yaml.safe_load(Path(configs[1]).read_text())
    steps["cut"]["evidence"] = "dtw"
    Path(configs[1]).write_text(yaml.safe_dump(steps))
    real = cli.open_work

    def renamed(work: Path, root: Path | None = None) -> WorkClips:
        """The same clip under another id: a work directory of new videos."""
        clips = real(work, root)
        return replace(clips, bundles={"ep_new": b for b in clips.bundles.values()})

    monkeypatch.setattr(cli, "open_work", renamed)
    assert "tuning clips" in call("run", str(tray_work), *given, code=2)
    monkeypatch.setattr(cli, "open_work", real)
    call("run", str(tray_work), *given)
    kept, = (store / "labels" / "tuning").iterdir()
    assert kept.name.startswith("two_table-")
