"""``/evalmedia/<run>/<i>/<side>``: run M's eval videos by the seed's whitelist, nothing else."""

from __future__ import annotations

import dataclasses
import http.client
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from flywheel.console.index import tasks
from flywheel.console.paths import ConsolePaths
from flywheel.console.server import app, evalmedia

VIDEOS = "tray/eval/jig-m-100000-r3/videos.json"
BODY = bytes(range(256)) * 40  # 10 240 bytes; the server never looks inside


def _rows(folder: Path) -> list[dict[str, object]]:
    rows = []
    for i, (lv, seed, rep, ok) in enumerate([(1, 1000100, 0, True), (2, 1000103, 0, False)]):
        tail = "success" if ok else "failed"
        base = f"l{lv}-000/attempt-0/dr-level-{lv}/episode_{i}"
        for side in ("left", "right"):
            p = folder / f"{base}/head_stereo_{side}_{tail}.mp4"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(BODY)
        rows.append({"i": i, "level": lv, "seed": seed, "repeat": rep, "success": ok,
                     "left": f"{base}/head_stereo_left_{tail}.mp4",
                     "right": f"{base}/head_stereo_right_{tail}.mp4"})  # fmt: skip
    return rows


@pytest.fixture
def vfw(fw: ConsolePaths) -> ConsolePaths:
    f = fw.fw_root / VIDEOS
    f.parent.mkdir(parents=True)
    rows = _rows(f.parent)
    secret = fw.fw_root / "tray/eval/secret.mp4"  # a real file outside the manifest's folder
    secret.write_bytes(BODY)
    rows.append({**rows[0], "i": 7, "left": "../secret.mp4", "right": "../secret.mp4"})
    rows.append({**rows[0], "i": 8, "left": "notes.txt", "right": "notes.txt"})
    (f.parent / "notes.txt").write_text("x")
    rows += [{**rows[0], "i": 9}, {**rows[1], "i": 9}]  # an i listed twice names either file
    f.write_text(json.dumps(rows))
    # run N and C70_R1 have files on disk too: only the seed's key opens a folder
    n = fw.fw_root / "tray/eval/jig-n-100000-r3"
    n.mkdir(parents=True)
    (n / "videos.json").write_text(json.dumps(_rows(n)))
    return fw


@pytest.fixture
def srv(vfw: ConsolePaths) -> Iterator[int]:
    httpd = app.make_server(vfw, 0, lock=True)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield httpd.port
    finally:
        httpd.shutdown()
        httpd.server_close()


def _get(
    port: int, path: str, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        c.close()


def test_a_listed_video_is_served_with_range(srv: int) -> None:
    st, h, b = _get(srv, "/evalmedia/M/0/left")
    assert st == 200 and b == BODY and h["content-type"] == "video/mp4"
    assert h["accept-ranges"] == "bytes"
    st, h, b = _get(srv, "/evalmedia/M/1/right", {"Range": "bytes=100-199"})
    assert st == 206 and b == BODY[100:200]
    assert h["content-range"] == f"bytes 100-199/{len(BODY)}"
    st, _, b = _get(srv, "/evalmedia/M/1/left", {"Range": "bytes=-16"})  # the moov at the end
    assert st == 206 and b == BODY[-16:]


@pytest.mark.parametrize(
    "path",
    [
        "/evalmedia/M/2/left",  # an i the manifest does not list
        "/evalmedia/M/0/middle",  # not a side
        "/evalmedia/M/-1/left",
        "/evalmedia/M/0/left/x",
        "/evalmedia/M/0",
        "/evalmedia/M/7/left",  # a row that leaves the folder
        "/evalmedia/M/8/left",  # a row that is not an mp4
        "/evalmedia/M/9/left",  # an i listed twice
        "/evalmedia/M/..%2F..%2Fsecret.mp4/left",
        "/evalmedia/../tray/eval/secret.mp4",
        "/evalmedia/N/0/left",  # withhold_runs: never, even with files on disk
        "/evalmedia/C70_R1/0/left",  # withhold_eval
        "/evalmedia/C_70/0/left",  # a shown run without a videos key
        "/evalmedia/Z/0/left",
    ],
)
def test_anything_unlisted_is_not_found(srv: int, path: str) -> None:
    st, _, b = _get(srv, path)
    assert st == 404 and BODY not in b


def test_a_seed_giving_a_withheld_run_videos_is_refused(
    srv: int, vfw: ConsolePaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = tmp_path / "seed"
    seed.mkdir()
    text = (ConsolePaths.seed.fget(vfw) / "tasks.yaml").read_text()  # type: ignore[attr-defined]
    text = text.replace(
        "        session: da50-n\n",
        "        session: da50-n\n        videos: tray/eval/jig-n-100000-r3/videos.json\n",
    )
    (seed / "tasks.yaml").write_text(text)
    monkeypatch.setattr(ConsolePaths, "seed", property(lambda self: seed))
    st, _, b = _get(srv, "/evalmedia/N/0/left")
    assert st == 500 and BODY not in b  # unreadable seed: nothing is served
    assert _get(srv, "/evalmedia/M/0/left")[0] == 500


def test_resolve_never_serves_a_hidden_run(vfw: ConsolePaths) -> None:
    """Even a manifest object that slipped past the seed check (N given ``videos``)."""
    man = tasks.load(vfw)
    rnd = man.round("tray-jig-r1")
    runs = tuple(
        dataclasses.replace(r, videos="tray/eval/jig-n-100000-r3/videos.json") if r.id == "N" else r
        for r in rnd.runs
    )
    rounds = tuple(dataclasses.replace(r, runs=runs) if r.id == rnd.id else r for r in man.rounds)
    forged = dataclasses.replace(man, rounds=rounds)
    assert evalmedia.resolve(vfw.fw_root, forged, "/evalmedia/N/0/left") is None
    open_rnd = dataclasses.replace(rnd, runs=runs, withhold_runs=())
    rounds = tuple(open_rnd if r.id == rnd.id else r for r in man.rounds)
    shown = dataclasses.replace(man, rounds=rounds)  # N shown and declared: served
    assert evalmedia.resolve(vfw.fw_root, shown, "/evalmedia/N/0/left") is not None
    assert evalmedia.resolve(vfw.fw_root, man, "/evalmedia/M/0/left") is not None
