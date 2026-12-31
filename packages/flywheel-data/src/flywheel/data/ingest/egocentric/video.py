"""Frames of an egocentric mp4, through OpenCV (egocentric extra, loaded only here)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray


def frame_count(mp4: Path) -> int:
    """Frames the mp4 header declares; 0 when it cannot be opened."""
    cv2 = _cv2()
    capture = cv2.VideoCapture(str(mp4))
    try:
        return int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) if capture.isOpened() else 0
    finally:
        capture.release()


def read_frames(
    mp4: Path, indices: Sequence[int], max_side: int | None = None
) -> list[NDArray[np.uint8]]:
    """The frames at `indices` (BGR), downscaled so the longer side is at most `max_side`."""
    cv2 = _cv2()
    capture = cv2.VideoCapture(str(mp4))
    if not capture.isOpened():
        raise ValueError(f"{mp4}: cannot open")
    frames = []
    try:
        for index in indices:
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
            ok, image = capture.read()
            if not ok:
                raise ValueError(f"{mp4}: no frame {index}")
            frames.append(_fit(image, max_side))
    finally:
        capture.release()
    return frames


def jpeg(image: NDArray[np.uint8], quality: int = 85) -> bytes:
    cv2 = _cv2()
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return bytes(data.tobytes())


def motion_features(mp4: Path) -> NDArray[np.float64]:
    """(frames, 3): shift of the whole image right and down (phase correlation, in tenths of a
    pixel of a 160 x 120 copy) and mean change of brightness, each against the frame before."""
    cv2 = _cv2()
    capture = cv2.VideoCapture(str(mp4))
    if not capture.isOpened():
        raise ValueError(f"{mp4}: cannot open")
    before, rows = None, []
    try:
        while True:
            ok, image = capture.read()
            if not ok:
                break
            grey = cv2.cvtColor(cv2.resize(image, (160, 120)), cv2.COLOR_BGR2GRAY)
            now = np.asarray(grey, dtype=np.float32)
            if before is None:
                rows.append([0.0, 0.0, 0.0])
            else:
                (dx, dy), _ = cv2.phaseCorrelate(before, now)
                rows.append([float(np.clip(dx, -30, 30)) / 10, float(np.clip(dy, -30, 30)) / 10,
                             float(np.abs(now - before).mean()) / 20])
            before = now
    finally:
        capture.release()
    return np.array(rows, dtype=np.float64).reshape(-1, 3)


def numbered_copy(mp4: Path, out: Path, fps: float) -> int:
    """A copy played at `fps` with the frame number written on every frame (0-based), for a
    person who marks frames. Returns the frames written."""
    cv2 = _cv2()
    capture = cv2.VideoCapture(str(mp4))
    if not capture.isOpened():
        raise ValueError(f"{mp4}: cannot open")
    out.parent.mkdir(parents=True, exist_ok=True)
    size = (int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    scale = size[1] / 360
    count = 0
    try:
        if not writer.isOpened():
            raise ValueError(f"{out}: cannot write")
        while True:
            ok, image = capture.read()
            if not ok:
                return count
            at = (round(10 * scale), round(38 * scale))
            for colour, width in (((0, 0, 0), 6), ((255, 255, 255), 2)):
                cv2.putText(image, str(count), at, cv2.FONT_HERSHEY_SIMPLEX, 1.2 * scale, colour,
                            max(1, round(width * scale)), cv2.LINE_AA)
            writer.write(image)
            count += 1
    finally:
        capture.release()
        writer.release()


def _fit(image: NDArray[np.uint8], max_side: int | None) -> NDArray[np.uint8]:
    if max_side is None or max(image.shape[:2]) <= max_side:
        return image
    cv2 = _cv2()
    scale = max_side / max(image.shape[:2])
    size = (round(image.shape[1] * scale), round(image.shape[0] * scale))
    return np.asarray(cv2.resize(image, size, interpolation=cv2.INTER_AREA), dtype=np.uint8)


def _cv2() -> Any:
    import cv2  # egocentric extra

    return cv2
