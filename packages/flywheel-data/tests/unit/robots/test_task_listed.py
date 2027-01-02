"""The task sentence of an episode is one its source declares (DA-56 4.3, AC 7)."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from flywheel.contracts.artifacts import QAReport
from flywheel.data.cli import app
from flywheel.data.config import ConfigError, QAConfig, load_qa_config
from flywheel.data.ingest.sources import register_source, to_episode
from flywheel.data.inject.config import load_inject_config
from flywheel.data.qa.checks import run_qa
from toy_data import FPS, REPO, SPLITS, TASK, TOY_YAML, toy, toy_frames, write_toy
from typer.testing import CliRunner

QA_TOY = REPO / "configs" / "data" / "qa-toy_wheeled_hand.yaml"


def config(path: Path, change: Callable[[dict[str, Any]], object]) -> QAConfig:
    data = yaml.safe_load(QA_TOY.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data))
    return load_qa_config(path, toy().action, SPLITS, toy().state)


def judge(store: Path, task: str, cfg: QAConfig) -> QAReport:
    frames = dataclasses.replace(toy_frames(0), task=task)
    dataset = write_toy(store / "toy", [frames])
    source = register_source(dataset, "robot_teleop", "internal", "internal", robot=toy())
    return run_qa(frames, to_episode(frames, source, "train"), None, cfg, fps=FPS)


@pytest.fixture
def cfg() -> QAConfig:
    return load_qa_config(QA_TOY, toy().action, SPLITS, toy().state)


def failed(report: QAReport) -> set[str]:
    return {c.name for c in report.checks if not c.passed}


@pytest.mark.parametrize("task", [TASK, f"  {TASK}\n", TASK.replace(" ", "  ")])
def test_a_declared_sentence_passes_whatever_its_spaces(
    store: Path, cfg: QAConfig, task: str
) -> None:
    report = judge(store, task, cfg)
    assert "task_listed" in {c.name for c in report.checks}
    assert "task_listed" not in failed(report)


def test_any_other_sentence_is_quarantined_and_quoted(store: Path, cfg: QAConfig) -> None:
    wrong = load_inject_config().data.corrupted_prompt
    report = judge(store, wrong, cfg)
    assert "task_listed" in failed(report) and report.decision == "quarantine"
    assert any("(D6)" in r and wrong in r and "robot_teleop" in r for r in report.reasons)


def test_no_sentence_at_all_is_left_to_task_instruction(store: Path, cfg: QAConfig) -> None:
    report = judge(store, " ", cfg)
    assert "task_instruction" in failed(report)
    assert "task_listed" not in {c.name for c in report.checks}


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d["task_instructions"].pop("robot_teleop"), "missing"),
    (lambda d: d["task_instructions"].update(robot_teleop=[]), "at least one"),
    (lambda d: d["task_instructions"].update(robot_teleop=TASK), "at least one"),
    (lambda d: d["task_instructions"].update(robot_teleop=["  "]), "non-empty"),
])
def test_every_source_declares_its_sentences(  # type: ignore[no-untyped-def]
    tmp_path: Path, change, message: str
) -> None:
    with pytest.raises(ConfigError, match=f"task_instructions.*{message}"):
        config(tmp_path / "qa.yaml", change)


@pytest.mark.parametrize("more", [[], ["put the part back."]])
def test_the_page_says_what_a_list_of_several_sentences_cannot_see(
    store: Path, more: list[str]
) -> None:
    config(store / "qa.yaml", lambda d: d["task_instructions"]["robot_teleop"].extend(more))
    dataset = write_toy(store / "toy", [toy_frames(0)])

    def run(*args: object) -> str:
        result = CliRunner().invoke(app, [str(a) for a in args])
        assert result.exit_code == 0, result.output
        return result.output

    output = run("ingest", dataset, "--source-detail", "robot_teleop", "--license", "internal",
                 "--data-class", "internal", "--layout", TOY_YAML)
    work = Path(output.split("work: ")[1].split()[0])
    run("qa", work, "--config", store / "qa.yaml", "--layout", TOY_YAML, "--split-plan", SPLITS)
    run("report", work)
    notes = json.loads((work / "qa" / "summary.json").read_text())["notes"]
    swapped = [n for n in notes if "swapped" in n]
    assert len(swapped) == len(more)
    page = (work / "report" / "index.html").read_text()
    assert ("swapped" in page) == bool(more)
