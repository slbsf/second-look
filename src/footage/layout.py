"""Find what stays put in the picture: a fixed camera, or a logo laid on top.

Outlines in the scene move when the camera moves. Outlines of a logo or caption do
not. So the outlines that keep their place and direction for several seconds are
collected. If that is most of them, the camera itself is fixed. If it is only a
few, tightly packed ones, somebody has put them there.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from .media import MediaInfo, read_frames
from .picture import read_borders

RATE = 4  # frames per second
SIZE = 256
PIECE = 40  # frames looked at together, ten seconds
MIN_PIECE = 8

OUTLINE = 12.0  # grey levels per pixel
STEADY = 0.9  # 1 means that an outline never changed

CELL = 8  # overlays are searched for on a grid of 32 x 32 cells
CELL_SHARE = 0.15  # share of a cell that steady outlines have to fill
MIN_CELLS = 4
MIN_DRAWN = 20  # cells with outlines in them, fewer say nothing about the camera
FIXED = 0.4  # share of these cells that stay as they are if the camera is fixed
FIXED_CELLS = 120  # and their number, which is more than a caption covers

INSET = 0.015  # share of the picture left out next to a border

DARK = 24  # grey level
DARK_SHARE = 0.85  # share of dark pixels on an end card
END_CARD = (0.5, 7.0)  # shortest and longest, in seconds


@dataclass(frozen=True)
class Overlay:
    """A box that keeps its place while the picture behind it moves.

    left, top, width and height are shares of the picture, start and end are seconds.
    """

    left: float
    top: float
    width: float
    height: float
    start: float
    end: float


@dataclass(frozen=True)
class Layout:
    camera: str  # "fixed", "moving" or "unclear"
    steady: float | None  # share of the picture that keeps its outlines
    overlays: list[Overlay] | None  # None if the camera is fixed, then they cannot be told apart
    end_card: float | None  # second at which a dark closing card starts

    def as_dict(self) -> dict:
        return asdict(self)


def _outlines(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (strong, steady) masks for one piece of video."""
    across = np.zeros(frames.shape, np.float32)
    down = np.zeros(frames.shape, np.float32)
    across[:, :, 1:-1] = (frames[:, :, 2:] - frames[:, :, :-2]) / 2
    down[:, 1:-1, :] = (frames[:, 2:, :] - frames[:, :-2, :]) / 2
    strength = np.hypot(across, down).mean(axis=0)
    kept = np.hypot(across.mean(axis=0), down.mean(axis=0))
    strong = strength >= OUTLINE
    return strong, strong & (kept >= STEADY * strength)


def _filled(outlines: np.ndarray) -> np.ndarray:
    count = SIZE // CELL
    return outlines.reshape(count, CELL, count, CELL).mean(axis=(1, 3)) >= CELL_SHARE


def _boxes(filled: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Return the (left, top, right, bottom) of each group of filled cells."""
    left_over = {(int(row), int(column)) for row, column in np.argwhere(filled)}
    boxes = []
    while left_over:
        group, queue = [], [left_over.pop()]
        while queue:
            row, column = queue.pop()
            group.append((row, column))
            near = {  # one empty cell between two letters is allowed
                (r, c) for r in range(row - 1, row + 2) for c in range(column - 2, column + 3)
            } & left_over
            left_over -= near
            queue.extend(near)
        rows, columns = zip(*group)
        box = min(columns), min(rows), max(columns) + 1, max(rows) + 1
        if len(group) >= MIN_CELLS and box[2] - box[0] >= 2:
            boxes.append(box)
    return sorted(boxes)


def _overlap(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _find_end_card(frames: np.ndarray) -> float | None:
    dark = (frames < DARK).mean(axis=(1, 2)) >= DARK_SHARE
    bright = np.flatnonzero(~dark)
    if len(bright) == 0:
        return None
    start = int(bright[-1]) + 1
    if not END_CARD[0] <= (len(frames) - start) / RATE <= END_CARD[1]:
        return None
    # A plain fade to black is not a card: something has to be written on it.
    return start / RATE if frames[start:].max() >= 128 else None


def _pieces(length: int) -> list[tuple[int, int]]:
    starts = list(range(0, length, PIECE))
    if len(starts) > 1 and length - starts[-1] < PIECE // 2:
        starts.pop()
    return list(zip(starts, starts[1:] + [length]))


def find_layout(frames: np.ndarray) -> Layout:
    end_card = _find_end_card(frames)
    scene = frames[:int(end_card * RATE)] if end_card else frames
    shares: list[float] = []
    cameras: list[str] = []
    merged: list[list] = []  # box, start, end
    for start, end in _pieces(len(scene)):
        if end - start < MIN_PIECE:
            break
        strong, steady = _outlines(scene[start:end].astype(np.float32))
        drawn, still = _filled(strong), _filled(steady)
        if np.count_nonzero(drawn) < MIN_DRAWN:  # too dark or too plain to say anything
            continue
        shares.append(np.count_nonzero(still) / np.count_nonzero(drawn))
        if shares[-1] < FIXED:
            cameras.append("moving")
        elif np.count_nonzero(still) >= FIXED_CELLS:
            cameras.append("fixed")
            continue
        else:  # a large caption over a plain scene, or a fixed camera on a plain scene
            cameras.append("unclear")
        for box in _boxes(still):
            known = next((m for m in merged if m[2] == start and _overlap(m[0], box)), None)
            if known:
                old = known[0]
                known[0] = (
                    min(old[0], box[0]), min(old[1], box[1]), max(old[2], box[2]), max(old[3], box[3])
                )
                known[2] = end
            else:
                merged.append([box, start, end])
    if not shares:
        return Layout("unclear", None, None, end_card)

    commonest = max(("fixed", "moving"), key=cameras.count)
    camera = commonest if cameras.count(commonest) > 0.75 * len(cameras) else "unclear"
    cells = SIZE // CELL
    return Layout(
        camera=camera,
        steady=round(float(np.median(shares)), 3),
        overlays=None if camera == "fixed" else [
            Overlay(
                left=left / cells, top=top / cells,
                width=(right - left) / cells, height=(bottom - top) / cells,
                start=start / RATE, end=end / RATE,
            )
            for (left, top, right, bottom), start, end in merged
        ],
        end_card=end_card,
    )


def read_layout(path: Path, info: MediaInfo) -> Layout:
    """Look at the picture without plain borders, whose edges never move either."""
    crop = read_borders(path, info, inset=INSET)
    layout = find_layout(read_frames(path, info, rate=RATE, size=SIZE, crop=crop))
    if not crop or not layout.overlays:
        return layout
    left, top, width, height = crop
    return replace(layout, overlays=[
        replace(
            box,
            left=left + box.left * width, top=top + box.top * height,
            width=box.width * width, height=box.height * height,
        )
        for box in layout.overlays
    ])
