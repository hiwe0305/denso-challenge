"""A catalog row stored as a sim cut gets that cut's sampled videos (``row.sim_samples``) from the
built ``sim.json``, one entry per round: run M's cut ``da48/cuts/M.tar`` has no episode index, so
the Data page shows these samples instead of an empty list. Tmp index only, never real fwdata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from flywheel.console.index import catalog


def _ep(i: int, video: bool) -> dict[str, Any]:
    sha = "204ff448"
    return {
        "i": i,
        "label": "coverage",
        "video": f"{sha}/ep_{i:06d}.mp4" if video else None,
        "poster": f"{sha}/ep_{i:06d}.p03.jpg" if video else None,
        "steps": [True, True],
    }


def _row(rid: str, *paths: str, where: str = "laptop") -> dict[str, Any]:
    return {
        "id": rid,
        "locations": [{"where": where, "path": p, "raw": f"{where}:{p}"} for p in paths],
        "thumbs": [],
    }


def _index(tmp_path: Path, rows: list[dict[str, Any]], sim: dict[str, Any] | None) -> Path:
    idx = tmp_path / "index"
    idx.mkdir()
    (idx / "catalog.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    if sim is not None:
        (idx / "sim.json").write_text(json.dumps(sim), encoding="utf-8")
    return idx


def _sim() -> dict[str, Any]:
    m_eps = [_ep(i, video=i % 64 == 0) for i in range(1037)]
    return {
        "source": "tray/pair-cuts/X.tar",
        "rounds": {
            "tray-r1": {"source": "tray/pair-cuts/X.tar", "sha8": "aaaaaaaa", "episodes": []},
            "tray-jig-r1": {"source": "da48/cuts/M.tar", "sha8": "204ff448", "episodes": m_eps},
        },
    }


def _rows(idx: Path) -> dict[str, dict[str, Any]]:
    doc = json.loads((idx / "catalog.json").read_text(encoding="utf-8"))
    return {r["id"]: r for r in doc["rows"]}


def test_a_row_stored_as_a_round_cut_gets_its_sampled_videos(tmp_path: Path) -> None:
    idx = _index(tmp_path, [_row("M", "fwdata/da48/cuts/M.tar")], _sim())
    catalog.enrich(idx)
    (link,) = _rows(idx)["M"]["sim_samples"]
    assert link["round"] == "tray-jig-r1" and link["sha8"] == "204ff448"
    assert link["total"] == 1037 and len(link["samples"]) == 17  # i = 0, 64, ..., 1024
    assert link["samples"][1] == {
        "i": 64,
        "label": "coverage",
        "video": "204ff448/ep_000064.mp4",
        "poster": "204ff448/ep_000064.p03.jpg",
    }
    assert _rows(idx)["M"]["thumbs"] == []  # the list card is picked per round on the page


def test_the_match_is_on_the_path_not_the_id_and_any_row_gets_it(tmp_path: Path) -> None:
    rows = [
        _row("other-name", "da48/cuts/M.tar"),  # no fwdata/ prefix
        _row("M", "fwdata/da48/cuts/M_old.tar"),  # same id, other path
        _row("remote-copy", "da48/cuts/M.tar", where="rtx3060"),  # not the laptop copy
        _row("no-videos", "fwdata/tray/pair-cuts/X.tar"),  # its round sampled no video
    ]
    idx = _index(tmp_path, rows, _sim())
    catalog.enrich(idx)
    got = {k: [s["round"] for s in r["sim_samples"]] for k, r in _rows(idx).items()}
    assert got == {"other-name": ["tray-jig-r1"], "M": [], "remote-copy": [], "no-videos": []}


def test_one_cut_in_two_rounds_gives_one_entry_per_round(tmp_path: Path) -> None:
    sim = _sim()
    sim["rounds"]["tray-r2"] = {**sim["rounds"]["tray-jig-r1"], "sha8": "204ff448"}
    idx = _index(tmp_path, [_row("M", "fwdata/da48/cuts/M.tar")], sim)
    catalog.enrich(idx)
    assert sorted(s["round"] for s in _rows(idx)["M"]["sim_samples"]) == ["tray-jig-r1", "tray-r2"]


def test_enrich_is_idempotent_and_clears_a_stale_link(tmp_path: Path) -> None:
    idx = _index(tmp_path, [_row("M", "fwdata/da48/cuts/M.tar")], _sim())
    catalog.enrich(idx)
    first = (idx / "catalog.json").read_text(encoding="utf-8")
    catalog.enrich(idx)
    assert (idx / "catalog.json").read_text(encoding="utf-8") == first
    (idx / "sim.json").unlink()  # a sim.json that is gone leaves no link behind
    catalog.enrich(idx)
    assert _rows(idx)["M"]["sim_samples"] == []


def test_a_broken_sim_json_gives_no_link_and_no_error(tmp_path: Path) -> None:
    idx = _index(tmp_path, [_row("M", "fwdata/da48/cuts/M.tar")], None)
    (idx / "sim.json").write_text("{not json", encoding="utf-8")
    catalog.enrich(idx)
    assert _rows(idx)["M"]["sim_samples"] == []
