"""`fw data qa` never leaves the kinematic replay out without a word (DA-56 4.4, AC 10)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from flywheel.contracts.artifacts import ReplayIssue, ReplayReport
from flywheel.data.cli import app
from toy_data import REPO, SPLITS, TOY_YAML, names, toy, toy_frames, write_toy
from typer.testing import CliRunner

QA_TOY = REPO / "configs" / "data" / "qa-toy_wheeled_hand.yaml"
REPLAY_TOY = REPO / "configs" / "data" / "replay-toy_wheeled_hand.yaml"
REPLAY_G1 = REPO / "configs" / "data" / "replay.yaml"
ELBOW = names(toy(), "action").index("arm_elbow")


def invoke(*args: object, code: int = 0) -> str:
    result = CliRunner().invoke(app, [str(a) for a in args])
    assert result.exit_code == code, result.output
    return result.output


@pytest.fixture
def work(store: Path) -> Path:
    """Episode 0 is clean; in episode 1 the elbow is commanded the wrong way round."""
    flipped = toy_frames(1)
    action = flipped.action.copy()
    action[:, ELBOW] *= -1
    episodes = [toy_frames(0), dataclasses.replace(flipped, action=action)]
    output = invoke("ingest", write_toy(store / "toy", episodes), "--source-detail",
                    "robot_teleop", "--license", "internal", "--data-class", "internal",
                    "--layout", TOY_YAML)
    return Path(output.split("work: ")[1].split()[0])


def qa(work: Path, *more: object, code: int = 0) -> tuple[str, dict[int, dict[str, Any]]]:
    output = invoke("qa", work, "--config", QA_TOY, "--layout", TOY_YAML,
                    "--split-plan", SPLITS, *more, code=code)
    path = work / "qa" / "reports.jsonl"
    if not path.is_file():
        return output, {}
    index = json.loads((work / "episode_index.json").read_text())
    return output, {index[r["episode_id"]]: r
                    for r in map(json.loads, path.read_text().splitlines())}


def check(
    report: dict[str, Any], name: str = "replay_kinematic.joint_mapping"
) -> dict[str, Any]:
    return next(c for c in report["checks"] if c["name"] == name)


def test_qa_runs_the_kinematic_replay_itself(work: Path) -> None:
    _, reports = qa(work, "--replay-config", REPLAY_TOY)
    assert check(reports[0])["passed"] and reports[0]["decision"] == "pass"
    assert reports[1]["decision"] == "reject"
    assert any(r.startswith("replay_kinematic.joint_mapping (D7)") for r in reports[1]["reasons"])
    kept = [ReplayReport.model_validate_json(p.read_text())
            for p in sorted((work / "qa" / "replay").glob("*.kinematic.json"))]
    assert len(kept) == 2 and any("arm_elbow" in i.detail for r in kept for i in r.issues)


def test_without_thresholds_of_the_robot_every_episode_is_flagged_with_the_reason(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(REPO)  # the default thresholds are there, and are G1's
    output, reports = qa(work)
    for report in reports.values():
        assert report["decision"] == "flag"
        assert not check(report, "replay_kinematic")["passed"]
        # No D-code: nothing is known to be wrong, and the benchmark counts codes as defects.
        reason = next(r for r in report["reasons"] if r.startswith("replay_kinematic: "))
        assert "g1_sonic_dwbc@1" in reason and "toy_wheeled_hand@1" in reason
    assert "replay_kinematic: not run" in output
    assert not (work / "qa" / "replay").exists()


def test_a_missing_default_file_flags_too(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(work)
    _, reports = qa(work)
    assert all("replay.yaml" in " ".join(r["reasons"]) for r in reports.values())


def test_thresholds_asked_for_by_name_must_work(work: Path) -> None:
    output, reports = qa(work, "--replay-config", REPLAY_G1, code=2)
    assert "toy_wheeled_hand@1" in output and not reports
    qa(work, "--replay-config", work / "none.yaml", code=2)


def test_reports_given_are_used_and_only_the_missing_ones_made(work: Path) -> None:
    ids = json.loads((work / "episode_index.json").read_text())
    given = work / "given"
    given.mkdir()
    first = next(e for e, i in ids.items() if i == 0)
    issue = ReplayIssue(code="joint_limit", frames=[3], detail="from the file")
    (given / f"{first}.kinematic.json").write_text(ReplayReport(
        episode_id=first, mode="kinematic", issues=[issue]).model_dump_json())
    _, reports = qa(work, "--replay", given, "--replay-config", REPLAY_TOY)
    assert "joint_limit" in " ".join(reports[0]["reasons"])
    assert "joint_mapping" in " ".join(reports[1]["reasons"])
    assert [p.name for p in (work / "qa" / "replay").iterdir()] == [
        f"{next(e for e, i in ids.items() if i == 1)}.kinematic.json"]


def test_a_second_run_leaves_no_report_of_the_first(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    qa(work, "--replay-config", REPLAY_TOY)
    monkeypatch.chdir(REPO)
    qa(work)  # not run this time
    assert not (work / "qa" / "replay").exists()


def test_its_own_reports_given_back_are_kept(work: Path) -> None:
    _, first = qa(work, "--replay-config", REPLAY_TOY)
    kept = work / "qa" / "replay"
    (kept / "notes.txt").write_text("of a person\n")
    _, again = qa(work, "--replay", kept)
    assert len(list(kept.glob("*.kinematic.json"))) == 2
    assert [r["decision"] for r in again.values()] == [r["decision"] for r in first.values()]
    qa(work, "--replay-config", REPLAY_TOY)
    assert (kept / "notes.txt").is_file()  # only the files of the command itself go


def test_joints_the_replay_passes_over_are_on_the_page(work: Path) -> None:
    data = yaml.safe_load(REPLAY_TOY.read_text())
    del data["kinematic"]["mapping_correlation"]["arm_elbow"]
    (work / "replay.yaml").write_text(yaml.safe_dump(data))
    _, reports = qa(work, "--replay-config", work / "replay.yaml")
    assert check(reports[1])["passed"]  # the flip goes unseen, so the page must say so
    notes = json.loads((work / "qa" / "summary.json").read_text())["notes"]
    assert any("arm_elbow" in n and "not checked" in n for n in notes)


def test_groups_without_a_lag_are_on_the_page(store: Path) -> None:
    still = toy_frames(1)
    hand = [i for i, d in enumerate(toy().action.dimensions) if d.group == "hand"]
    action = still.action.copy()
    action[:, hand] = action[0, hand]
    dataset = write_toy(store / "toy", [toy_frames(0), dataclasses.replace(still, action=action)])
    output = invoke("ingest", dataset, "--source-detail", "robot_teleop", "--license",
                    "internal", "--data-class", "internal", "--layout", TOY_YAML)
    work = Path(output.split("work: ")[1].split()[0])
    qa(work, "--replay-config", REPLAY_TOY)
    notes = json.loads((work / "qa" / "summary.json").read_text())["notes"]
    assert [n for n in notes if n.startswith("action_state_lag")] == [
        "action_state_lag: not judged for hand in 1 of 2 episodes (the group hardly moves, its"
        " state does not follow, or no clean lag is known)"]


def test_a_robot_whose_joints_declare_no_unit_is_refused(work: Path) -> None:
    """A distance in an unknown unit cannot be judged; the embodiment file has to say."""
    data = yaml.safe_load(TOY_YAML.read_text())
    for d in data["action_layout"]["dimensions"]:
        d.pop("unit", None)
    (work / "robot.yaml").write_text(yaml.safe_dump(data))
    output, reports = qa(work, "--layout", work / "robot.yaml", code=2)
    assert "unit" in output and "arm_elbow" in output and not reports


def test_an_episode_too_short_to_judge_is_still_reported(store: Path) -> None:
    dataset = write_toy(store / "short", [toy_frames(0), toy_frames(1, length=1)])
    output = invoke("ingest", dataset, "--source-detail", "robot_teleop", "--license",
                    "internal", "--data-class", "internal", "--layout", TOY_YAML)
    _, reports = qa(Path(output.split("work: ")[1].split()[0]), "--replay-config", REPLAY_TOY)
    assert reports[0]["decision"] == "pass" and reports[1]["decision"] == "reject"


def test_nan_in_a_state_does_not_stop_the_command(store: Path) -> None:
    frames = toy_frames(0)
    states = frames.states.copy()
    states[5, 4] = np.nan
    dataset = write_toy(store / "nan", [dataclasses.replace(frames, states=states)])
    output = invoke("ingest", dataset, "--source-detail", "robot_teleop", "--license",
                    "internal", "--data-class", "internal", "--layout", TOY_YAML)
    _, reports = qa(Path(output.split("work: ")[1].split()[0]), "--replay-config", REPLAY_TOY)
    assert reports[0]["decision"] == "reject"
    assert "finite_values" in " ".join(reports[0]["reasons"])
