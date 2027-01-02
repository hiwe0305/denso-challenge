from __future__ import annotations

import json
from pathlib import Path

from flywheel.console.index import egocentric
from flywheel.console.paths import ConsolePaths
from helpers_console import write_mp4


def test_ego_poster_only_from_deid(fw: ConsolePaths, work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    counts = egocentric.build(fw, out, [])
    assert counts == {"src_test": 2}
    d = out / "ds/src_test"
    assert (d / "posters/ep_deid.jpg").read_bytes()[:2] == b"\xff\xd8"
    assert not (d / "posters/ep_raw.jpg").exists()
    eps = {e["id"]: e for e in json.loads((d / "episodes.json").read_text())}
    assert (
        eps["ep_deid"]["poster"] == "/data/ds/src_test/posters/ep_deid.jpg"
        and eps["ep_deid"]["ego"] is True
    )
    assert eps["ep_raw"]["poster"] is None and eps["ep_raw"]["ego"] is False
    assert eps["ep_deid"]["n"] == 30.0 and eps["ep_deid"]["s"] == 1.0
    for name in ("qa", "quality", "method"):
        assert (d / f"{name}.json").is_file()
    assert json.loads((d / "method.json").read_text())["data_class"] == "public"


def test_ego_never_reads_outside_fw_root(fw: ConsolePaths, work: Path, tmp_path: Path) -> None:
    outside = write_mp4(tmp_path / "elsewhere" / "z.deid.mp4")
    b = work / "egocentric" / "ep_raw" / "bundle.json"
    b.write_text(json.dumps({"mp4": str(outside)}))
    egocentric.build(fw, tmp_path / "out", [])
    assert not (tmp_path / "out/ds/src_test/posters/ep_raw.jpg").exists()


def _point(work: Path, ep: str, mp4: Path) -> None:
    (work / "egocentric" / ep / "bundle.json").write_text(json.dumps({"mp4": str(mp4)}))


def test_ego_poster_from_bundle_written_under_another_root(
    fw: ConsolePaths, work: Path, tmp_path: Path
) -> None:
    """Bundles keep the writer's absolute path; under another mount of fwdata (the container's
    /fwdata) the same file must still be found, and a raw video still refused."""
    host = tmp_path / "host" / "home" / "u" / "fwdata"  # never created: the writer's machine
    _point(work, "ep_deid", host / "vid" / "a.deid.mp4")
    _point(work, "ep_raw", host / "vid" / "b.mp4")
    egocentric.build(fw, tmp_path / "out", [])
    d = tmp_path / "out/ds/src_test"
    assert (d / "posters/ep_deid.jpg").read_bytes()[:2] == b"\xff\xd8"
    assert not (d / "posters/ep_raw.jpg").exists()
    eps = {e["id"]: e for e in json.loads((d / "episodes.json").read_text())}
    assert eps["ep_deid"]["poster"] == "/data/ds/src_test/posters/ep_deid.jpg"
    assert eps["ep_raw"]["poster"] is None


def test_ego_foreign_path_never_lands_in_vault(
    fw: ConsolePaths, work: Path, tmp_path: Path
) -> None:
    write_mp4(fw.fw_root / "vault" / "h.deid.mp4")
    _point(work, "ep_deid", tmp_path / "host" / "fwdata" / "vault" / "h.deid.mp4")
    egocentric.build(fw, tmp_path / "out", [])
    assert not (tmp_path / "out/ds/src_test/posters/ep_deid.jpg").exists()


def test_ego_viewer_row(fw: ConsolePaths, tmp_path: Path) -> None:
    viewer = fw.fw_root / "human1m" / "v" / "viewer"
    (viewer / "data").mkdir(parents=True)
    (viewer / "posters").mkdir()
    (viewer / "posters" / "ep_a.jpg").write_bytes(b"\xff\xd8jpg")
    eps = [
        {"id": "ep_a", "title": "A", "seconds": 3.0, "qa": "pass", "hands": 0.9, "pose": "E-A",
         "n_subtasks": 2, "source": "Team", "poster": "posters/ep_a.jpg"},
        {"id": "ep_b", "title": "B", "seconds": 4.0, "qa": "flag", "hands": 0.5, "pose": "E-A",
         "n_subtasks": 1, "source": "Other", "poster": "posters/ep_b.jpg"},
    ]  # fmt: skip
    (viewer / "data" / "index.json").write_text(json.dumps({"episodes": eps}))
    out = tmp_path / "out"
    rows = [{"id": "h1m-team", "ego_viewer": "human1m/v/viewer", "ego_source": "Team"}]
    assert egocentric.build(fw, out, rows) == {"h1m-team": 1}
    got = json.loads((out / "ds/h1m-team/episodes.json").read_text())
    assert [e["id"] for e in got] == ["ep_a"] and got[0][
        "poster"
    ] == "/data/ds/h1m-team/posters/ep_a.jpg"
    assert (out / "ds/h1m-team/posters/ep_a.jpg").is_file()
    q = json.loads((out / "ds/h1m-team/quality.json").read_text())
    assert q["qa"] == {"pass": 1}


def test_rows_none_reads_seed_catalog(fw: ConsolePaths, tmp_path: Path) -> None:
    assert egocentric.build(fw, tmp_path / "out") == {}


def test_seed_rows_sharing_a_viewer_split_by_source(fw: ConsolePaths) -> None:
    """Rows that read one viewer export must each pick a distinct source label.

    Without ``ego_source`` every such row shows the whole viewer (DA-40 Ruling O).
    """
    import collections

    from flywheel.console.index.egocentric import load_rows

    rows = [r for r in load_rows(fw) if r.get("ego_viewer")]
    assert len(rows) >= 2
    by_viewer: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
    for r in rows:
        by_viewer[r["ego_viewer"]].append(r)
    for group in by_viewer.values():
        if len(group) < 2:
            continue
        labels = [r.get("ego_source") for r in group]
        assert None not in labels and len(set(labels)) == len(labels), labels
        for r in group:
            assert r.get("qa_work", "").startswith("src_") and r.get("ego_dir")


def test_ego_deid_symlink_to_raw_clip_gets_no_poster(
    fw: ConsolePaths, work: Path, tmp_path: Path
) -> None:
    raw = write_mp4(fw.fw_root / "vid" / "c.mp4")
    link = fw.fw_root / "vid" / "link.deid.mp4"
    link.symlink_to(raw)
    b = work / "egocentric" / "ep_raw" / "bundle.json"
    b.write_text(json.dumps({"mp4": str(link)}))
    egocentric.build(fw, tmp_path / "out", [])
    assert not (tmp_path / "out/ds/src_test/posters/ep_raw.jpg").exists()


def test_ego_viewer_poster_outside_fw_root_or_vault_is_skipped(
    fw: ConsolePaths, tmp_path: Path
) -> None:
    viewer = fw.fw_root / "human1m" / "v" / "viewer"
    (viewer / "data").mkdir(parents=True)
    (fw.fw_root / "vault").mkdir()
    (fw.fw_root / "vault" / "x.jpg").write_bytes(b"\xff\xd8secret")
    (tmp_path / "leak.jpg").write_bytes(b"\xff\xd8leak")
    eps = [
        {"id": "e1", "title": "A", "seconds": 3.0, "qa": "pass", "hands": 0.9, "pose": "E-A",
         "n_subtasks": 1, "source": "Team", "poster": "../../../vault/x.jpg"},
        {"id": "e2", "title": "B", "seconds": 3.0, "qa": "pass", "hands": 0.9, "pose": "E-A",
         "n_subtasks": 1, "source": "Team", "poster": "../../../../leak.jpg"},
    ]  # fmt: skip
    (viewer / "data" / "index.json").write_text(json.dumps({"episodes": eps}))
    out = tmp_path / "out"
    rows = [{"id": "h1m-team", "ego_viewer": "human1m/v/viewer", "ego_source": "Team"}]
    egocentric.build(fw, out, rows)
    assert not list((out / "ds/h1m-team").glob("posters/*"))
    got = json.loads((out / "ds/h1m-team/episodes.json").read_text())
    assert all(e["poster"] is None for e in got)
