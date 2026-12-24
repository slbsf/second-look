"""Turn the picture of a video into a short row of 63-bit hashes.

Four frames a second are shrunk to 32 x 32 grey pixels. A cosine transform
keeps only the coarse light and dark pattern, and each bit says whether one part
of that pattern is stronger than usual. Two copies of a frame give nearly the
same bits after resizing or recompressing. Unrelated frames differ in about half.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .media import MediaInfo, read_frames

RATE = 4  # hashes per second of video
SIZE = 32
BITS = 63
MIN_CONTRAST = 8.0  # flatter frames (black, fades) say nothing about the footage

_BORDER_SIZE = 128
_BORDER_SPREAD = 10  # grey levels a plain border may vary by
_BORDER_SHARE = 0.98  # share of a row that has to be plain
_BORDER_MAX = 0.45  # never cut more than this from one side


def _cosine_matrix(size: int, keep: int) -> np.ndarray:
    steps = np.arange(size)
    return np.cos(np.pi * np.arange(keep)[:, None] * (2 * steps + 1) / (2 * size)).astype(np.float32)


_COSINE = _cosine_matrix(SIZE, 8)
_WEIGHTS = np.left_shift(np.uint64(1), np.arange(BITS, dtype=np.uint64))


def hash_frames(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (hashes, useful). useful is False for frames that are nearly flat."""
    hashes = np.zeros(len(frames), np.uint64)
    useful = np.zeros(len(frames), bool)
    for start in range(0, len(frames), 2048):
        part = frames[start:start + 2048].astype(np.float32)
        pattern = (_COSINE @ part @ _COSINE.T).reshape(len(part), 64)[:, 1:]
        bits = pattern > np.median(pattern, axis=1, keepdims=True)
        hashes[start:start + 2048] = (bits * _WEIGHTS).sum(axis=1, dtype=np.uint64)
        useful[start:start + 2048] = part.std(axis=(1, 2)) >= MIN_CONTRAST
    return hashes, useful


def _plain_edge(lines: np.ndarray) -> int:
    """Count the plain lines from the first one inwards. lines: (line, pixels)."""
    level = np.median(lines[0])
    share = (np.abs(lines.astype(np.int16) - level) <= _BORDER_SPREAD).mean(axis=1)
    broken = np.flatnonzero(share < _BORDER_SHARE)
    return int(broken[0]) if len(broken) else len(lines)


def find_borders(frames: np.ndarray) -> tuple[float, float, float, float] | None:
    """Find plain bars around the picture, such as letterboxing.

    Returns the inner area as (left, top, width, height) shares, or None.
    """
    size = frames.shape[1]
    rows = frames.transpose(1, 0, 2).reshape(size, -1)
    columns = frames.transpose(2, 0, 1).reshape(size, -1)
    edges = [_plain_edge(rows), _plain_edge(rows[::-1]), _plain_edge(columns), _plain_edge(columns[::-1])]
    limit = int(size * _BORDER_MAX)
    top, bottom, left, right = (edge if edge <= limit else 0 for edge in edges)
    if not (top or bottom or left or right):
        return None
    return left / size, top / size, (size - left - right) / size, (size - top - bottom) / size


def read_borders(
    path: Path, info: MediaInfo, inset: float = 0.0
) -> tuple[float, float, float, float] | None:
    """Look for plain borders in one frame a second.

    inset moves the result inwards, so that not even a sliver of the edge is left.
    """
    crop = find_borders(read_frames(path, info, rate=1, size=_BORDER_SIZE))
    if crop is None:
        return None
    left, top, width, height = crop
    return left + inset, top + inset, width - 2 * inset, height - 2 * inset


def read_picture(path: Path, info: MediaInfo) -> np.ndarray:
    """Read the frames to hash, without plain borders."""
    return read_frames(path, info, rate=RATE, size=SIZE, crop=read_borders(path, info))
