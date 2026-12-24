"""Say which copy of the same footage is closest to the original.

The size of a file says little: a small copy that was enlarged again has many
pixels and no detail. So the picture is split into coarse and fine detail with a
cosine transform. The fine part that could be thrown away without a visible change
was never really there. What is left is the number of useful lines.

Sharp letters or bars that somebody added must not count as detail. So this is done
for sixteen parts of the picture, and the middle value counts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import media
from .layout import INSET, Layout, read_layout
from .media import MediaInfo
from .picture import read_borders

FRAMES = 12  # looked at per file, spread over its length
LOSS = 2.5  # grey levels that may be lost on average before it counts as visible


GRID = 4  # parts along each side
STEPS = 100
MIN_CONTRAST = 6.0  # parts plainer than this are left out

COVERED = 8.0  # score lost for each share of the picture that is covered by overlays
MAX_COVERED = 0.5  # and the most that can be lost that way
SILENT = 0.15  # score lost for having no sound if another copy has it


@dataclass(frozen=True)
class Quality:
    path: Path
    media: MediaInfo
    useful_lines: int  # real detail along the shorter side
    layout: Layout

    def as_dict(self) -> dict:
        return asdict(self) | {"path": str(self.path)}


@lru_cache(maxsize=8)
def _cosine(size: int) -> np.ndarray:
    steps = np.arange(size)
    matrix = np.cos(np.pi * steps[:, None] * (2 * steps + 1) / (2 * size)) * np.sqrt(2 / size)
    matrix[0] /= np.sqrt(2)
    return matrix.astype(np.float32)


def _useful_share(part: np.ndarray) -> float:
    """Return the share of lines a picture can be shrunk to before it visibly changes."""
    height, width = part.shape
    detail = _cosine(height) @ part.astype(np.float32) @ _cosine(width).T
    fineness = np.maximum(
        np.arange(1, height + 1)[:, None] / height, np.arange(1, width + 1)[None, :] / width
    )
    energy = np.bincount(
        (fineness * STEPS).astype(int).ravel(), weights=(detail ** 2).ravel(), minlength=STEPS + 1
    ) / part.size
    lost = np.cumsum(energy[::-1])[::-1]  # what is lost by keeping only the coarser steps
    visible = np.flatnonzero(lost > LOSS ** 2)
    return float(visible[-1] / STEPS) if len(visible) else 0.0


def useful_lines(picture: np.ndarray) -> float | None:
    """Return the lines of real detail along the shorter side, None for a plain picture."""
    height, width = picture.shape[0] // GRID, picture.shape[1] // GRID
    if min(height, width) < 8:
        return None
    parts = [
        picture[y * height:(y + 1) * height, x * width:(x + 1) * width]
        for y in range(GRID) for x in range(GRID)
    ]
    shares = [_useful_share(part) for part in parts if part.std() >= MIN_CONTRAST]
    return float(np.median(shares)) * min(picture.shape) if shares else None


def _inside(picture: np.ndarray, crop: tuple[float, float, float, float] | None) -> np.ndarray:
    if crop is None:
        return picture
    left, top, width, height = crop
    rows, columns = picture.shape
    return picture[
        round(top * rows):round((top + height) * rows),
        round(left * columns):round((left + width) * columns),
    ]


def measure(path: Path, info: MediaInfo | None = None) -> Quality:
    info = info or media.probe(path)
    stills = media.read_stills(path, info, every=max(info.duration / FRAMES, 0.04))
    crop = read_borders(path, info, inset=INSET)
    lines = [useful_lines(_inside(picture, crop)) for _, picture in stills]
    lines = [value for value in lines if value is not None]
    return Quality(
        path, info, round(float(np.median(lines))) if lines else 0, read_layout(path, info)
    )


def _covered(q: Quality) -> float:
    """Share of the picture that overlays take up, averaged over the length."""
    boxes = q.layout.overlays or []
    return sum(b.width * b.height * (b.end - b.start) for b in boxes) / max(q.media.duration, 0.1)


def rank(copies: list[Quality]) -> list[tuple[float, Quality]]:
    """Sort copies of the same footage, the best first, each with its score.

    A score is the number of useful lines, cut down for what is missing: part of
    the length, the sound, or a clean picture. It only means something next to the
    other copies.
    """
    longest = max((q.media.duration for q in copies), default=0) or 1
    any_sound = any(q.media.audio_codec for q in copies)
    # The scene itself may hold steady writing, and then every full copy shows it.
    cleanest = min((_covered(q) for q in copies if q.media.duration >= 0.9 * longest), default=0)
    scored = []
    for q in copies:
        score = q.useful_lines * q.media.duration / longest
        score *= 1 - min(max(_covered(q) - cleanest, 0) * COVERED, MAX_COVERED)
        if any_sound and not q.media.audio_codec:
            score *= 1 - SILENT
        scored.append((round(score, 1), q))
    return sorted(scored, key=lambda pair: -pair[0])
